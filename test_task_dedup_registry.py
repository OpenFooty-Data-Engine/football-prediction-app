import unittest

from scripts.task_dedup.pr_registry import (
    ConflictingTaskKeysError,
    DeduplicationResult,
    DeduplicationStatus,
    MalformedMarkerError,
    UnsupportedVersionError,
    canonicalize_task_key,
    find_open_pr_match,
    format_task_key_marker,
    parse_pr_body_task_keys,
)


class TestTaskDedupRegistry(unittest.TestCase):

    def test_canonicalize_task_key_normalizes_case_and_whitespace(self):
        self.assertEqual(canonicalize_task_key(" Task-Key-123 "), "task-key-123")
        self.assertEqual(canonicalize_task_key("FEATURE_ABC"), "feature_abc")

    def test_canonicalize_invalid_input_raises(self):
        with self.assertRaises(MalformedMarkerError):
            canonicalize_task_key("   ")
        with self.assertRaises(MalformedMarkerError):
            canonicalize_task_key(None)  # type: ignore
        with self.assertRaises(MalformedMarkerError):
            canonicalize_task_key("key with spaces")

    def test_format_task_key_marker(self):
        marker = format_task_key_marker("Task-456")
        self.assertEqual(marker, "<!-- task-key-v1: task-456 -->")

    def test_parse_valid_marker(self):
        body = "This PR implements feature.\n<!-- task-key-v1: task-456 -->\nDone."
        keys = parse_pr_body_task_keys(body)
        self.assertEqual(keys, ["task-456"])

    def test_case_sensitivity_and_matching(self):
        body = "<!-- task-key-v1: TASK-789-ABC -->"
        res = find_open_pr_match(
            [{"number": 1, "state": "open", "body": body}],
            "task-789-abc",
        )
        self.assertTrue(res.is_match)
        self.assertEqual(res.status, DeduplicationStatus.MATCH)
        self.assertEqual(res.matched_pr["number"], 1)

    def test_unrelated_prs_ignored(self):
        prs = [
            {"number": 10, "state": "open", "body": "Fix typo in README"},
            {"number": 11, "state": "open", "body": "<!-- task-key-v1: other-task -->"},
        ]
        res = find_open_pr_match(prs, "task-789")
        self.assertEqual(res.status, DeduplicationStatus.NO_MATCH)
        self.assertIsNone(res.matched_pr)

    def test_closed_or_merged_prs_ignored(self):
        prs = [
            {
                "number": 20,
                "state": "closed",
                "body": "<!-- task-key-v1: task-100 -->",
            },
            {
                "number": 21,
                "state": "open",
                "merged_at": "2026-12-01T12:00:00Z",
                "body": "<!-- task-key-v1: task-100 -->",
            },
        ]
        res = find_open_pr_match(prs, "task-100")
        self.assertEqual(res.status, DeduplicationStatus.NO_MATCH)

    def test_version_mismatch_fails_closed(self):
        body = "<!-- task-key-v2: task-100 -->"
        prs = [{"number": 30, "state": "open", "body": body}]
        res = find_open_pr_match(prs, "task-100")
        self.assertEqual(res.status, DeduplicationStatus.ERROR)
        self.assertIn("Unsupported task-key marker version", res.error_message)

    def test_malformed_unclosed_marker_fails_closed(self):
        body = "<!-- task-key-v1: task-100 without closing tag"
        prs = [{"number": 40, "state": "open", "body": body}]
        res = find_open_pr_match(prs, "task-100")
        self.assertEqual(res.status, DeduplicationStatus.ERROR)
        self.assertIn("Unclosed task-key comment marker", res.error_message)

    def test_malformed_empty_payload_fails_closed(self):
        body = "<!-- task-key-v1: -->"
        prs = [{"number": 41, "state": "open", "body": body}]
        res = find_open_pr_match(prs, "task-100")
        self.assertEqual(res.status, DeduplicationStatus.ERROR)

    def test_duplicate_matching_open_prs_fails_closed(self):
        prs = [
            {"number": 50, "state": "open", "body": "<!-- task-key-v1: task-dup -->"},
            {"number": 51, "state": "open", "body": "<!-- task-key-v1: TASK-DUP -->"},
        ]
        res = find_open_pr_match(prs, "task-dup")
        self.assertEqual(res.status, DeduplicationStatus.ERROR)
        self.assertIn("Multiple open PRs match canonical task key", res.error_message)

    def test_conflicting_task_keys_in_single_pr_fails_closed(self):
        body = "<!-- task-key-v1: task-a -->\n<!-- task-key-v1: task-b -->"
        with self.assertRaises(ConflictingTaskKeysError):
            parse_pr_body_task_keys(body)

        res = find_open_pr_match(
            [{"number": 60, "state": "open", "body": body}],
            "task-a",
        )
        self.assertEqual(res.status, DeduplicationStatus.ERROR)
        self.assertIn("contains invalid task key marker", res.error_message)

    def test_repeated_identical_markers_in_single_pr(self):
        body = "<!-- task-key-v1: TASK-123 -->\n<!-- task-key-v1: task-123 -->"
        keys = parse_pr_body_task_keys(body)
        self.assertEqual(keys, ["task-123"])

        res = find_open_pr_match(
            [{"number": 61, "state": "open", "body": body}],
            "task-123",
        )
        self.assertEqual(res.status, DeduplicationStatus.MATCH)
        self.assertTrue(res.is_match)

    def test_explicit_case_sensitivity_and_normalization(self):
        body = "<!-- task-key-v1: TASK-XYZ-999 -->"
        keys = parse_pr_body_task_keys(body)
        self.assertEqual(keys, ["task-xyz-999"])

        res = find_open_pr_match(
            [{"number": 62, "state": "open", "body": body}],
            "Task-Xyz-999",
        )
        self.assertEqual(res.status, DeduplicationStatus.MATCH)
        self.assertEqual(res.canonical_task_key, "task-xyz-999")

    def test_marker_grammar_requires_exact_lowercase_label_and_spacing(self):
        valid = "<!-- task-key-v1: TASK-XYZ-999 -->"
        self.assertEqual(parse_pr_body_task_keys(valid), ["task-xyz-999"])

        malformed = [
            "<!--task-key-v1: task-1 -->",
            "<!-- task-key-v1:task-1 -->",
            "<!-- task-key-v1 : task-1 -->",
            "<!--  task-key-v1: task-1 -->",
            "<!-- task-key-v1:  task-1 -->",
            "<!-- task-key-v1: task-1  -->",
            "<!-- task-key-v1: task-1 --> ",
            "<!-- TASK-KEY-V1: task-1 -->",
            "<!-- task-key-v1:\\ttask-1 -->",
            "<!-- task-key-v1: task-1\\t-->",
        ]
        for body in malformed:
            with self.subTest(body=body):
                with self.assertRaises(MalformedMarkerError):
                    parse_pr_body_task_keys(body)

    def test_malformed_marker_like_strings_fail_closed(self):
        bad_bodies = [
            "<!-- task-key-v1 task-100 -->",
            "<!-- task-key-v1: task key with spaces -->",
            "<!-- task-key-v1: task>key -->",
        ]
        for body in bad_bodies:
            with self.assertRaises(MalformedMarkerError):
                parse_pr_body_task_keys(body)


if __name__ == "__main__":
    unittest.main()
