import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "scripts" / "cloud_agent"))

import publish_pr
from scripts.task_dedup.publisher_registry import resolve_task_pr, set_task_key_marker
from scripts.task_dedup.pr_registry import DeduplicationStatus
from scripts.task_dedup.task_identity import build_task_identity, compute_task_sha256


REPO = "OpenFooty-Data-Engine/football-prediction-app"


def make_pr(number, marker, *, run_id, body_prefix="Existing description"):
    return {
        "number": number,
        "state": "open",
        "merged_at": None,
        "body": body_prefix + "\n" + marker,
        "base": {"ref": "main", "repo": {"full_name": REPO}},
        "head": {"ref": f"agent/cloud-{run_id}", "repo": {"full_name": REPO}},
    }


class TestPublisherCrossRunDeduplication(unittest.TestCase):
    def test_task_branch_name_is_deterministic_and_run_independent(self):
        key = compute_task_sha256(build_task_identity(REPO, "main", "same task", ["scripts/a.py"]))
        self.assertEqual(publish_pr.task_branch_name(key), publish_pr.task_branch_name(key))
        self.assertEqual(publish_pr.task_branch_name(key), "agent/task-" + key[:24])
        self.assertNotIn("run", publish_pr.task_branch_name(key))

    def test_access_mode_is_part_of_canonical_publisher_identity(self):
        project = publish_pr.build_publisher_task_identity(REPO, "main", "project", "same task", ["scripts/a.py"])
        test_only = publish_pr.build_publisher_task_identity(REPO, "main", "test_only", "same task", ["scripts/a.py"])
        self.assertNotEqual(compute_task_sha256(project), compute_task_sha256(test_only))
        with self.assertRaisesRegex(ValueError, "access mode"):
            publish_pr.build_publisher_task_identity(REPO, "main", "unknown", "same task", ["scripts/a.py"])

    def test_pagination_collects_every_page_before_lookup(self):
        first = [{"number": n} for n in range(1, 101)]
        second = [{"number": 101}, {"number": 102}]
        with patch.object(publish_pr, "request", side_effect=[first, second]) as mocked:
            result = publish_pr.fetch_all_open_prs("token", REPO, "main")
        self.assertEqual(len(result), 102)
        self.assertEqual(mocked.call_count, 2)
        self.assertIn("page=1", mocked.call_args_list[0].args[2])
        self.assertIn("page=2", mocked.call_args_list[1].args[2])
        self.assertIn("sort=created&direction=asc", mocked.call_args_list[0].args[2])

    def test_full_final_page_at_safety_bound_fails_closed(self):
        page = [{"number": n} for n in range(100)]
        with patch.object(publish_pr, "MAX_OPEN_PR_SCAN_PAGES", 2):
            with patch.object(publish_pr, "request", side_effect=[page, page]):
                with self.assertRaisesRegex(RuntimeError, "incomplete"):
                    publish_pr.fetch_all_open_prs("token", REPO, "main")

    def test_invalid_page_fails_closed(self):
        with patch.object(publish_pr, "request", return_value={"message": "not a list"}):
            with self.assertRaisesRegex(RuntimeError, "invalid open-PR page"):
                publish_pr.fetch_all_open_prs("token", REPO, "main")

    def test_same_owner_task_across_distinct_runs_has_same_identity_and_reuses_pr(self):
        identity_a = build_task_identity(REPO, "main", "Implement cross-run PR reuse", ["scripts/a.py", "tests/test_a.py"])
        identity_b = build_task_identity(REPO, "main", "Implement cross-run PR reuse", ["tests/test_a.py", "scripts/a.py"])
        self.assertEqual(compute_task_sha256(identity_a), compute_task_sha256(identity_b))
        marker = set_task_key_marker("", compute_task_sha256(identity_a))
        existing = make_pr(51, marker, run_id=111)
        first = resolve_task_pr(identity_a, [existing], scan_complete=True, expected_repo=REPO, expected_base="main")
        second = resolve_task_pr(identity_b, [existing], scan_complete=True, expected_repo=REPO, expected_base="main")
        self.assertEqual(first.status, DeduplicationStatus.MATCH)
        self.assertEqual(second.status, DeduplicationStatus.MATCH)
        self.assertEqual(first.matched_pr["number"], 51)
        self.assertEqual(second.matched_pr["number"], 51)
        self.assertEqual(first.matched_pr["head"]["ref"], "agent/cloud-111")

    def test_different_task_does_not_reuse_existing_pr(self):
        existing_identity = build_task_identity(REPO, "main", "Task A", ["scripts/a.py"])
        requested_identity = build_task_identity(REPO, "main", "Task B", ["scripts/a.py"])
        marker = set_task_key_marker("", compute_task_sha256(existing_identity))
        result = resolve_task_pr(
            requested_identity, [make_pr(52, marker, run_id=112)],
            scan_complete=True, expected_repo=REPO, expected_base="main",
        )
        self.assertEqual(result.status, DeduplicationStatus.NO_MATCH)
        self.assertIsNone(result.matched_pr)


if __name__ == "__main__":
    unittest.main()
