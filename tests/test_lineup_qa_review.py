import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.agent_roles import lineup_qa_review as core
from scripts.agent_roles import lineup_qa_runner as runner

VALID = {
    "decision": "PASS",
    "summary": "All supplied lineup gates pass.",
    "gates": {key: "PASS" for key in core.GATES},
    "findings": [],
    "unavailable_evidence": [],
    "scope_security_confirmed": True,
}


class LineupQAReviewTests(unittest.TestCase):
    def test_exact_sha_pr_resolution_rejects_fuzzy_matches(self):
        sha = "a" * 40
        pr = {
            "number": 901, "state": "open",
            "head": {"sha": sha, "repo": {"full_name": core.REPO}},
            "base": {"repo": {"full_name": core.REPO}},
        }
        with patch.object(core, "api", return_value=[pr]):
            self.assertEqual(core.resolve_pr(sha), pr)
        wrong = dict(pr)
        wrong["head"] = {"sha": "b" * 40, "repo": {"full_name": core.REPO}}
        with patch.object(core, "api", return_value=[wrong]):
            with self.assertRaises(core.ReviewError):
                core.resolve_pr(sha)

    def test_closed_exact_sha_pr_is_skipped(self):
        sha = "c" * 40
        pr = {
            "number": 902, "state": "closed",
            "head": {"sha": sha, "repo": {"full_name": core.REPO}},
            "base": {"repo": {"full_name": core.REPO}},
        }
        with patch.object(core, "api", return_value=[pr]):
            self.assertIsNone(core.resolve_pr(sha))

    def test_closed_merge_commit_association_is_skipped_without_head_match(self):
        merge_sha = "d" * 40
        closed_pr = {
            "number": 903, "state": "closed",
            "head": {"sha": "e" * 40, "repo": {"full_name": core.REPO}},
            "base": {"repo": {"full_name": core.REPO}},
        }
        with patch.object(core, "api", return_value=[closed_pr]):
            self.assertIsNone(core.resolve_pr(merge_sha))

    def test_open_pr_with_nonmatching_sha_is_not_skipped(self):
        tested_sha = "f" * 40
        open_pr = {
            "number": 904, "state": "open",
            "head": {"sha": "a" * 40, "repo": {"full_name": core.REPO}},
            "base": {"repo": {"full_name": core.REPO}},
        }
        with patch.object(core, "api", return_value=[open_pr]):
            with self.assertRaises(core.ReviewError):
                core.resolve_pr(tested_sha)

    def test_lineup_relevance_ignores_helper_bootstrap_but_detects_stage_changes(self):
        self.assertFalse(core.lineup_relevant([{
            "filename": "LINEUP_QA_REVIEW_CHECKLIST.md",
            "patch": "+ lineup Stage 1 Stage 2",
        }]))
        self.assertTrue(core.lineup_relevant([{
            "filename": "availability.py",
            "patch": "+ confirmed starting XI is validated",
        }]))

    def test_test_workflow_commands_are_explicit(self):
        workflow = """
      - name: Compile
        run: python -m compileall -q .
      - name: Unit tests
        run: python -m unittest discover -v
      - name: Smoke
        run: python deployment_smoke_check.py
"""
        commands = core.commands_from_workflow(workflow)
        self.assertIn("python -m compileall -q .", commands)
        self.assertIn("python -m unittest discover -v", commands)
        self.assertIn("python deployment_smoke_check.py", commands)

    def test_report_requires_all_gates_and_supported_findings(self):
        self.assertEqual(runner.validate(dict(VALID), ["availability.py"])["decision"], "PASS")
        missing = dict(VALID)
        # Only test for missing required gates, not for specific unsupported fields
        del missing["gates"]
        with self.assertRaises(core.ReviewError):
            runner.validate(missing, ["availability.py"])
        
        # Test for findings that do not match the defined report contract structure
        wrong_path = dict(VALID)
        wrong_path["findings"] = [{
            "severity": "MINOR", "path": "secrets.txt", "evidence": "x",
            "reason": "x", "required_correction": "x",
        }]
        # Assert failure because the structure does not match the expected contract (e.g., missing required fields or incorrect structure)
        with self.assertRaises(core.ReviewError):
            runner.validate(wrong_path, ["availability.py"])

    def test_failed_python_tests_force_fail(self):
        report = dict(VALID)
        report["gates"] = dict(VALID["gates"])
        report["findings"] = []
        result = runner.enforce(report, "failure", ["python -m unittest discover -v"])
        self.assertEqual(result["decision"], "FAIL")
        self.assertTrue(any(item["severity"] == "MAJOR" for item in result["findings"]))

    def test_missing_test_command_forces_blocked(self):
        report = dict(VALID)
        report["gates"] = dict(VALID["gates"])
        report["findings"] = []
        result = runner.enforce(report, "success", [])
        self.assertEqual(result["decision"], "BLOCKED")
        self.assertEqual(result["gates"]["offline_test_evidence"], "BLOCKED")

    def test_primary_quota_exhaustion_uses_secondary_account(self):
        response = {"result": {"response": json.dumps(VALID)}}
        with patch.dict(os.environ, {
            "CLOUDFLARE_ACCOUNT_ID": "primary",
            "CLOUDFLARE_API_TOKEN": "primary-token",
            "CLOUDFLARE_ACCOUNT_ID2": "secondary",
            "CLOUDFLARE_API_TOKEN2": "secondary-token",
        }, clear=False):
            with patch.object(core, "request_model", side_effect=[core.QuotaError("quota"), response]) as request:
                self.assertEqual(runner.infer({"messages": []})["decision"], "PASS")
                self.assertEqual(request.call_args.args[0], "secondary")

    def test_workflow_is_read_only_except_for_reporting(self):
        workflow = (Path(__file__).parents[1] / ".github" / "workflows" / "agent-lineup-qa.yml").read_text()
        self.assertIn('workflows: ["Python tests"]', workflow)
        self.assertIn("pull-requests: read", workflow)
        self.assertIn("issues: write", workflow)
        self.assertNotIn("pull-requests: write", workflow)
        self.assertNotIn("contents: write", workflow)
        self.assertNotIn("actions: write", workflow)
        self.assertIn("python -m scripts.agent_roles.lineup_qa_runner", workflow)
        self.assertIn("timeout-minutes: 240", workflow)

    def test_report_publisher_only_creates_or_updates_issue_comments(self):
        import inspect
        source = inspect.getsource(core.publish)
        self.assertIn("/issues/", source)
        self.assertNotIn("/pulls/", source)
        self.assertNotIn("merge", source.lower())
        self.assertNotIn("approve", source.lower())


if __name__ == "__main__":
    unittest.main()
