"""Regression tests for independent auditor test-integrity checks."""
import unittest
from unittest.mock import patch

from scripts.agent_roles.pr_review import (
    evidence,
    is_test_path,
    test_integrity_findings as check_test_integrity,
)


class TestIntegrityGuardTests(unittest.TestCase):
    def test_recognizes_supported_test_file_paths(self):
        self.assertTrue(is_test_path("tests/test_retry.py"))
        self.assertTrue(is_test_path("test_cloud_agent.py"))
        self.assertTrue(is_test_path("src/agent_test.py"))
        self.assertFalse(is_test_path("src/agent.py"))

    def test_flags_deleted_assertions_without_equivalent_replacement(self):
        files = [{
            "filename": "tests/test_old.py",
            "status": "modified",
            "additions": 2,
            "deletions": 10,
            "patch": (
                "@@ -1,3 +1,2 @@\n"
                "-def test_old_behavior():\n"
                "-    assert first_condition\n"
                "-    assert second_condition\n"
                "+def test_new_behavior():\n"
                "+    assert first_condition\n"
            ),
        }]
        findings = check_test_integrity(files)
        self.assertTrue(any("exact equivalent" in item for item in findings))

    def test_allows_exact_test_move_across_test_files(self):
        files = [
            {
                "filename": "tests/test_old.py",
                "status": "removed",
                "additions": 0,
                "deletions": 2,
                "patch": "-def test_old():\n-    assert old_value\n",
            },
            {
                "filename": "tests/test_new.py",
                "status": "added",
                "additions": 2,
                "deletions": 0,
                "patch": "+def test_old():\n+    assert old_value\n",
            },
        ]
        self.assertEqual(check_test_integrity(files), [])

    def test_flags_removed_test_file_without_replacement(self):
        files = [{
            "filename": "tests/test_removed.py",
            "status": "removed",
            "additions": 0,
            "deletions": 30,
            "patch": "-def test_removed_case():\n-    assert expected\n",
        }]
        findings = check_test_integrity(files)
        self.assertTrue(any("Test file removal" in item for item in findings))

    def test_flags_large_net_test_shrink_when_patch_is_unavailable(self):
        files = [{
            "filename": "tests/test_large.py",
            "status": "modified",
            "additions": 0,
            "deletions": 100,
            "patch": None,
        }]
        findings = check_test_integrity(files)
        self.assertTrue(any("large net deletion" in item for item in findings))
        self.assertTrue(any("diff unavailable" in item for item in findings))

    def test_flags_same_count_but_different_assertion_replacement(self):
        files = [{
            "filename": "tests/test_logic.py",
            "status": "modified",
            "additions": 2,
            "deletions": 2,
            "patch": (
                "-def test_result():\n"
                "-    assert result == expected\n"
                "+def test_result():\n"
                "+    assert result is not None\n"
            ),
        }]
        findings = check_test_integrity(files)
        self.assertTrue(any("exact equivalent" in item for item in findings))

    def test_flags_same_count_test_function_rename(self):
        files = [{
            "filename": "tests/test_logic.py",
            "status": "modified",
            "additions": 1,
            "deletions": 1,
            "patch": "-def test_old_behavior():\n+def test_new_behavior():\n",
        }]
        findings = check_test_integrity(files)
        self.assertTrue(any("exact equivalent" in item for item in findings))

    def test_flags_test_file_renamed_out_of_discovery_path(self):
        files = [{
            "filename": "src/legacy_checks.py",
            "previous_filename": "tests/test_old_name.py",
            "status": "renamed",
            "additions": 0,
            "deletions": 0,
            "patch": "",
        }]
        findings = check_test_integrity(files)
        self.assertTrue(any("test_old_name.py" in item for item in findings))

    def test_flags_unavailable_test_patch_even_without_large_deletion(self):
        files = [{
            "filename": "tests/test_unavailable.py",
            "status": "modified",
            "additions": 1,
            "deletions": 1,
            "patch": None,
        }]
        findings = check_test_integrity(files)
        self.assertTrue(any("diff unavailable" in item for item in findings))

    def test_evidence_fails_closed_when_test_patch_is_unavailable(self):
        sha = "a" * 40
        files = [{
            "filename": "tests/test_unavailable.py",
            "status": "modified",
            "additions": 1,
            "deletions": 1,
            "patch": None,
        }]
        checks = [{"name": "Python tests", "status": "completed", "conclusion": "success"}]
        with (
            patch("scripts.agent_roles.pr_review.snapshot", return_value=({}, files, checks)),
            patch("scripts.agent_roles.pr_review.load_reconnaissance", return_value={
                "scan_id": "b" * 64, "head_sha": sha, "files_inventoried": 10,
                "inventory_truncated": False, "category_counts": {},
                "workflow_files": [], "test_paths": [], "agent_instruction_files": [],
            }),
            patch("scripts.agent_roles.pr_review.paged", return_value=[]),
            patch("scripts.agent_roles.pr_review.api") as api_call,
        ):
            evidence(42, sha, "Agent Role - Independent Auditor", "success")
        body = api_call.call_args.args[2]["body"]
        self.assertIn("NOT READY", body)
        self.assertIn("patches are unavailable", body)
        self.assertIn("Test file diff unavailable", body)

    def test_ignores_assertions_in_non_test_source_files(self):
        files = [{
            "filename": "src/feature.py",
            "status": "modified",
            "additions": 0,
            "deletions": 10,
            "patch": "-    assert internal_condition\n",
        }]
        self.assertEqual(check_test_integrity(files), [])


if __name__ == "__main__":
    unittest.main()
