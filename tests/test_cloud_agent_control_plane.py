"""Offline tests for the cloud-agent command and merge allowlists."""
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


def load_script(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


parser = load_script("cloud_agent_parse_trigger", "scripts/cloud_agent/parse_trigger.py")
merge = load_script("cloud_agent_auto_merge", "scripts/cloud_agent/auto_merge_pr.py")


class CloudAgentControlPlaneTests(unittest.TestCase):
    def test_comment_author_identity_is_used_instead_of_app_sender(self):
        event = {
            "sender": {"login": "chatgpt-codex-connector[bot]"},
            "comment": {"user": {"login": parser.OWNER}},
        }
        self.assertTrue(parser.is_owner_comment(event))
        event["comment"]["user"]["login"] = "untrusted-user"
        self.assertFalse(parser.is_owner_comment(event))

    def test_manual_dispatch_still_uses_event_sender_identity(self):
        self.assertTrue(parser.is_owner_dispatch({"sender": {"login": parser.OWNER}}))
        self.assertFalse(parser.is_owner_dispatch({"sender": {"login": "untrusted-user"}}))

    def test_owner_command_accepts_only_fixed_command_shape(self):
        self.assertEqual(parser.parse_owner_command("/cloud-agent run app test_sample.py"),
                         ("app", "test_sample.py"))
        self.assertEqual(parser.parse_owner_command("/cloud-agent run engine tests/test_sample.py"),
                         ("engine", "tests/test_sample.py"))

    def test_owner_command_rejects_arbitrary_task_text(self):
        with self.assertRaises(ValueError):
            parser.parse_owner_command("/cloud-agent run app test_sample.py please change app.py")
        with self.assertRaises(ValueError):
            parser.parse_owner_command("cloud-agent run app test_sample.py")

    def test_targets_accept_comma_and_newline_separated_test_files(self):
        self.assertEqual(parser.parse_targets("test_one.py,test_two.py"),
                         ["test_one.py", "test_two.py"])
        self.assertEqual(parser.parse_targets("test_one.py\ntests/test_two.py"),
                         ["test_one.py", "tests/test_two.py"])

    def test_target_parser_rejects_duplicates_and_excess_files(self):
        with self.assertRaises(ValueError):
            parser.parse_targets("test_one.py,test_one.py")
        with self.assertRaises(ValueError):
            parser.parse_targets(",".join(f"test_{n}.py" for n in range(6)))

    def test_workflow_run_gate_requires_success(self):
        self.assertTrue(merge.runs_pass([{"status": "completed", "conclusion": "success"}]))
        self.assertFalse(merge.runs_pass([{"status": "in_progress", "conclusion": None}]))
        with self.assertRaises(RuntimeError):
            merge.runs_pass([{"status": "completed", "conclusion": "failure"}])
        self.assertFalse(merge.runs_pass([]))

    def test_workflow_lookup_filters_by_pr_number_and_event(self):
        original = merge.request
        merge.request = lambda token, method, url: {
            "total_count": 3,
            "workflow_runs": [
                {"event": "pull_request", "pull_requests": [{"number": 727}], "status": "completed", "conclusion": "success"},
                {"event": "push", "pull_requests": [], "status": "completed", "conclusion": "success"},
                {"event": "pull_request", "pull_requests": [{"number": 728}], "status": "completed", "conclusion": "success"},
            ],
        }
        try:
            runs = merge.get_runs("token", "owner/repo", "a" * 40, 727)
        finally:
            merge.request = original
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]["pull_requests"][0]["number"], 727)

    def test_workflow_lookup_fails_closed_without_pr_runs(self):
        original = merge.request
        merge.request = lambda token, method, url: {"total_count": 0, "workflow_runs": []}
        try:
            runs = merge.get_runs("token", "owner/repo", "a" * 40, 727)
            self.assertFalse(merge.runs_pass(runs))
        finally:
            merge.request = original

    def test_trigger_path_allowlist_accepts_python_tests(self):
        self.assertTrue(parser.safe_target("test_sample.py"))
        self.assertTrue(parser.safe_target("tests/test_sample.py"))
        self.assertTrue(merge.safe_path("tests/test_sample.py"))

    def test_project_mode_merge_allowlist_accepts_code_docs_tests_and_ordinary_workflows(self):
        self.assertTrue(merge.safe_path("app.py", "project"))
        self.assertTrue(merge.safe_path("src/providers/feed_adapter.py", "project"))
        self.assertTrue(merge.safe_path("docs/architecture.md", "project"))
        self.assertTrue(merge.safe_path(".github/workflows/agent.yml", "project"))
        self.assertTrue(merge.requires_owner_signoff([".github/workflows/agent.yml"]))
        self.assertTrue(merge.safe_path("scripts/cloud_agent/auto_merge_pr.py", "project"))
        self.assertTrue(merge.requires_owner_signoff(["scripts/cloud_agent/auto_merge_pr.py"]))

    def test_project_mode_merge_allowlist_still_blocks_control_plane_and_state(self):
        for path in (".github/workflows/cloud-ai-agent-pr-only.yml",
                     ".github/workflows/cloud-agent-owner-signoff.yml",
                     ".github/workflows/cloud-ai-agent-runner-probe.yml",
                     ".env",
                     "data/fixtures.json", "reports/result.json",
                     "requirements.txt", "db/migrations/001.sql"):
            with self.subTest(path=path):
                self.assertFalse(merge.safe_path(path, "project"))

    def test_trigger_path_allowlist_rejects_production_and_traversal(self):
        for path in ("app.py", "engine.py", "../test_sample.py", "tests/../../app.py",
                     ".github/workflows/test_sample.py", "scripts/cloud_agent/test_sample.py"):
            with self.subTest(path=path):
                self.assertFalse(parser.safe_target(path))
                self.assertFalse(merge.safe_path(path))


if __name__ == "__main__":
    unittest.main()
