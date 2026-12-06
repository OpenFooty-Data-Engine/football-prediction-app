import unittest

from scripts.task_dedup.pr_registry import DeduplicationStatus
from scripts.task_dedup.publisher_registry import (
    PublisherRegistryError,
    resolve_task_pr,
    set_task_key_marker,
)
from scripts.task_dedup.task_identity import build_task_identity, compute_task_sha256


REPO = "OpenFooty-Data-Engine/football-prediction-app"
BASE = "main"


def identity(task="Implement stable task-level PR reuse"):
    return build_task_identity(REPO, BASE, task, ["scripts/task_dedup/publisher_registry.py"])


def pr(number, body, *, state="open", merged_at=None, repo=REPO, base=BASE, run_id=100):
    return {
        "number": number,
        "state": state,
        "merged_at": merged_at,
        "body": body,
        "base": {"ref": base, "repo": {"full_name": repo}},
        "head": {"ref": f"agent/cloud-{run_id}"},
    }


class TestPublisherRegistry(unittest.TestCase):

    def test_schema_version_v1_identity_matches_current_task_identity_contract(self):
        task = identity()
        self.assertEqual(task["schema_version"], 1)
        self.assertNotIn("version", task)
        result = resolve_task_pr(
            task, [], scan_complete=True, expected_repo=REPO, expected_base=BASE
        )
        self.assertEqual(result.status, DeduplicationStatus.NO_MATCH)

    def test_legacy_version_field_is_rejected(self):
        task = identity()
        task["version"] = task.pop("schema_version")
        with self.assertRaisesRegex(PublisherRegistryError, "canonical v1 schema"):
            resolve_task_pr(
                task, [], scan_complete=True, expected_repo=REPO, expected_base=BASE
            )

    def test_same_task_across_distinct_run_ids_reuses_one_open_pr(self):
        task = identity()
        body = set_task_key_marker("Original PR description", compute_task_sha256(task))
        existing = pr(17, body, run_id=100)

        first_run = resolve_task_pr(task, [existing], scan_complete=True,
                                    expected_repo=REPO, expected_base=BASE)
        second_run = resolve_task_pr(task, [existing], scan_complete=True,
                                     expected_repo=REPO, expected_base=BASE)

        self.assertEqual(first_run.status, DeduplicationStatus.MATCH)
        self.assertEqual(second_run.status, DeduplicationStatus.MATCH)
        self.assertEqual(first_run.matched_pr["number"], 17)
        self.assertEqual(second_run.matched_pr["number"], 17)
        self.assertEqual(first_run.task_key, compute_task_sha256(task))

    def test_different_task_is_a_definitive_no_match_after_complete_scan(self):
        existing_identity = identity("Task A")
        target_identity = identity("Task B")
        existing = pr(18, set_task_key_marker("Existing", compute_task_sha256(existing_identity)))

        result = resolve_task_pr(target_identity, [existing], scan_complete=True,
                                 expected_repo=REPO, expected_base=BASE)
        self.assertEqual(result.status, DeduplicationStatus.NO_MATCH)
        self.assertIsNone(result.matched_pr)

    def test_incomplete_scan_never_returns_no_match(self):
        with self.assertRaisesRegex(PublisherRegistryError, "incomplete"):
            resolve_task_pr(identity(), [], scan_complete=False,
                            expected_repo=REPO, expected_base=BASE)

    def test_duplicate_open_matches_fail_closed(self):
        marker = set_task_key_marker("", compute_task_sha256(identity()))
        with self.assertRaisesRegex(PublisherRegistryError, "Multiple open PRs"):
            resolve_task_pr(identity(), [pr(1, marker), pr(2, marker)],
                            scan_complete=True, expected_repo=REPO, expected_base=BASE)

    def test_malformed_marker_fails_closed(self):
        with self.assertRaisesRegex(PublisherRegistryError, "invalid task key marker"):
            resolve_task_pr(identity(), [pr(3, "<!-- task-key-v1: broken --> trailing")],
                            scan_complete=True, expected_repo=REPO, expected_base=BASE)

    def test_conflicting_markers_fail_closed(self):
        body = "<!-- task-key-v1: one -->\n<!-- task-key-v1: two -->"
        with self.assertRaisesRegex(PublisherRegistryError, "conflicting task keys"):
            resolve_task_pr(identity(), [pr(4, body)], scan_complete=True,
                            expected_repo=REPO, expected_base=BASE)

    def test_closed_and_merged_prs_are_ignored(self):
        from scripts.task_dedup.task_identity import compute_task_sha256
        marker = set_task_key_marker("", compute_task_sha256(identity()))
        result = resolve_task_pr(
            identity(),
            [
                pr(5, marker, state="closed"),
                pr(6, marker, merged_at="2026-12-01T00:00:00Z"),
            ],
            scan_complete=True, expected_repo=REPO, expected_base=BASE,
        )
        self.assertEqual(result.status, DeduplicationStatus.NO_MATCH)

    def test_wrong_repository_fails_closed(self):
        with self.assertRaisesRegex(PublisherRegistryError, "wrong repository or base"):
            resolve_task_pr(identity(), [pr(7, "", repo="someone/else")],
                            scan_complete=True, expected_repo=REPO, expected_base=BASE)

    def test_wrong_base_fails_closed(self):
        with self.assertRaisesRegex(PublisherRegistryError, "wrong repository or base"):
            resolve_task_pr(identity(), [pr(8, "", base="develop")],
                            scan_complete=True, expected_repo=REPO, expected_base=BASE)

    def test_identity_scope_must_match_lookup_scope(self):
        with self.assertRaisesRegex(PublisherRegistryError, "identity repository/base"):
            resolve_task_pr(identity(), [], scan_complete=True,
                            expected_repo=REPO, expected_base="develop")

    def test_malformed_pr_record_fails_closed(self):
        with self.assertRaisesRegex(PublisherRegistryError, "missing fields"):
            resolve_task_pr(identity(), [{"number": 9}], scan_complete=True,
                            expected_repo=REPO, expected_base=BASE)

    def test_duplicate_pr_numbers_fail_closed(self):
        with self.assertRaisesRegex(PublisherRegistryError, "duplicate PR number"):
            resolve_task_pr(identity(), [pr(10, ""), pr(10, "")],
                            scan_complete=True, expected_repo=REPO, expected_base=BASE)

    def test_marker_replacement_preserves_description_and_is_idempotent(self):
        body = "Summary paragraph.\n\nMore context."
        first = set_task_key_marker(body, "task-old")
        updated = set_task_key_marker(first, "task-new")
        repeated = set_task_key_marker(updated, "task-new")

        self.assertTrue(updated.startswith(body + "\n"))
        self.assertEqual(updated.count("task-key-v1"), 1)
        self.assertIn("<!-- task-key-v1: task-new -->", updated)
        self.assertEqual(repeated, updated)
        self.assertNotIn("task-old", updated)

    def test_repeated_identical_markers_collapse_to_one(self):
        body = "Description\n<!-- task-key-v1: same -->\n<!-- task-key-v1: SAME -->"
        result = set_task_key_marker(body, "replacement")
        self.assertEqual(result.count("task-key-v1"), 1)
        self.assertIn("Description", result)
        self.assertIn("<!-- task-key-v1: replacement -->", result)

    def test_marker_update_rejects_conflicting_existing_markers(self):
        body = "<!-- task-key-v1: one -->\n<!-- task-key-v1: two -->"
        with self.assertRaisesRegex(PublisherRegistryError, "conflicting task keys"):
            set_task_key_marker(body, "three")


if __name__ == "__main__":
    unittest.main()
