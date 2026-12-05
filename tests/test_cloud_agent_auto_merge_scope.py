import unittest

from scripts.cloud_agent.auto_merge_pr import validate_changed_files


class AutoMergeChangedFileScopeTests(unittest.TestCase):
    def test_allows_a_nonempty_subset_of_approved_context_targets(self):
        files = [
            {"filename": "docs/verification/audit.md", "status": "added"},
        ]
        self.assertEqual(
            validate_changed_files(
                files,
                [
                    "openfooty_prediction_gate.py",
                    "tests/test_engine_prediction_readiness_gate.py",
                    "docs/verification/audit.md",
                ],
                "project",
            ),
            {"docs/verification/audit.md"},
        )

    def test_rejects_any_changed_path_outside_the_approved_set(self):
        with self.assertRaisesRegex(RuntimeError, "out-of-scope"):
            validate_changed_files(
                [
                    {"filename": "docs/verification/audit.md", "status": "added"},
                    {"filename": "app.py", "status": "modified"},
                ],
                ["docs/verification/audit.md"],
                "project",
            )

    def test_rejects_empty_or_duplicate_changed_file_lists(self):
        with self.assertRaisesRegex(RuntimeError, "no changed files"):
            validate_changed_files([], ["docs/verification/audit.md"], "project")
        with self.assertRaisesRegex(RuntimeError, "duplicate"):
            validate_changed_files(
                [
                    {"filename": "docs/verification/audit.md", "status": "added"},
                    {"filename": "docs/verification/audit.md", "status": "added"},
                ],
                ["docs/verification/audit.md"],
                "project",
            )

    def test_rejects_deletions_and_renames(self):
        for status in ("removed", "renamed"):
            with self.subTest(status=status):
                with self.assertRaisesRegex(RuntimeError, "deleted, renamed"):
                    validate_changed_files(
                        [{"filename": "docs/verification/audit.md", "status": status}],
                        ["docs/verification/audit.md"],
                        "project",
                    )


if __name__ == "__main__":
    unittest.main()
