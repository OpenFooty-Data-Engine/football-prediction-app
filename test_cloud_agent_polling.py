"""Deterministic tests for the scheduled owner-command recovery path."""
import importlib.util
import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
import unittest
from unittest.mock import patch
import urllib.error

ROOT = Path(__file__).resolve().parent

def load_module(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

poller = load_module("cloud_agent_poller", "scripts/cloud_agent/poll_owner_commands.py")
parser = load_module("cloud_agent_parser_runner", "scripts/cloud_agent/parse_trigger.py")
NOW = datetime(2026, 12, 2, 11, 30, tzinfo=timezone.utc)

class PollerTests(unittest.TestCase):
    def comment(self, ident, body, author=poller.OWNER, created="2026-12-02T10:00:00Z"):
        return {"id": ident, "body": body, "created_at": created, "user": {"login": author}}

    def test_only_exact_owner_issue_comment_command_is_eligible(self):
        self.assertTrue(poller.is_owner_command(self.comment(1, "/cloud-agent run app test_x.py")))
        self.assertTrue(poller.is_owner_command(self.comment(2, "/cloud-agent project app app.py :: update tests")))
        self.assertFalse(poller.is_owner_command(self.comment(3, "/cloud-agent run app test_x.py", "someone-else")))
        self.assertFalse(poller.is_owner_command(self.comment(4, "/cloud-agent diagnostic")))
        self.assertFalse(poller.is_owner_command(self.comment(7, "/cloud-agent run app not a valid path")))
        self.assertFalse(poller.is_owner_command({"id": 5, "body": "/cloud-agent run app test_x.py"}))
        self.assertFalse(poller.is_owner_command({"id": "6", "body": "/cloud-agent run app test_x.py", "user": {"login": poller.OWNER}}))

    def test_processed_comment_marker_prevents_replay(self):
        pr = {"number": 10}
        comments = [
            self.comment(100, "/cloud-agent run app test_x.py"),
            {"id": 101, "body": "<!-- cloud-agent-processed:100 -->", "user": {"login": "github-actions[bot]"}},
        ]
        self.assertIsNone(poller.choose_command([(pr, comments)], NOW))

    def test_markers_from_other_authors_do_not_suppress_commands(self):
        comments = [
            self.comment(100, "/cloud-agent run app test_x.py"),
            self.comment(101, "<!-- cloud-agent-processed:100 -->", author="someone-else"),
            self.comment(102, "<!-- cloud-agent-processed:100 -->"),
        ]
        self.assertEqual(poller.choose_command([({"number": 10}, comments)], NOW)[1]["id"], 100)

    def test_commands_older_than_the_replay_window_are_never_replayed(self):
        stale = (NOW - poller.MAX_COMMAND_AGE - timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        comments = [self.comment(100, "/cloud-agent run app test_x.py", created=stale)]
        self.assertIsNone(poller.choose_command([({"number": 10}, comments)], NOW))

    def test_command_without_valid_timestamp_fails_closed(self):
        comments = [self.comment(100, "/cloud-agent run app test_x.py", created="yesterday")]
        with self.assertRaises(RuntimeError):
            poller.choose_command([({"number": 10}, comments)], NOW)

    def test_future_dated_command_is_not_selected(self):
        future = (NOW + timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        comments = [self.comment(100, "/cloud-agent run app test_x.py", created=future)]
        self.assertIsNone(poller.choose_command([({"number": 10}, comments)], NOW))

    def test_oldest_unprocessed_owner_command_is_selected(self):
        pr = {"number": 10}
        comments = [
            self.comment(102, "/cloud-agent run app test_b.py", created="2026-12-02T11:00:00Z"),
            self.comment(101, "/cloud-agent run app test_a.py", created="2026-12-02T10:00:00Z"),
        ]
        selected = poller.choose_command([(pr, comments)], NOW)
        self.assertEqual(selected[1]["id"], 101)

    def test_pagination_follows_next_links_and_stops_at_bound(self):
        pages = {
            "page1": ([1], "page2"),
            "page2": ([2], None),
        }
        result = poller.paginate(lambda url: pages[url], "page1", max_pages=2)
        self.assertEqual(result, [1, 2])
        pages["page2"] = ([2], "page3")
        with self.assertRaises(RuntimeError):
            poller.paginate(lambda url: pages[url], "page1", max_pages=2)
        with self.assertRaises(RuntimeError):
            poller.paginate(lambda url: ({"not": "a list"}, None), "page1")
        failure = urllib.error.HTTPError("https://api.github.com", 403, "forbidden", {}, None)
        with patch.object(poller.urllib.request, "urlopen", side_effect=failure):
            with self.assertRaises(RuntimeError):
                poller.api_page("token", "https://api.github.com/repos/example/repo/pulls")

    def test_runner_syntax_preserves_github_default_and_allows_explicit_blacksmith(self):
        old = parser.parse_request_command("/cloud-agent run app test_sample.py")
        self.assertEqual(old[4], "github")
        explicit = parser.parse_request_command("/cloud-agent run engine --runner blacksmith tests/test_sample.py")
        self.assertEqual(explicit[4], "blacksmith")
        project = parser.parse_request_command("/cloud-agent project app --runner github app.py,tests/test_app.py :: Add deterministic tests")
        self.assertEqual(project[4], "github")

    def test_blacksmith_selection_fails_closed_until_provisioning_is_enabled(self):
        self.assertEqual(parser.resolve_runner_label("github", ""), "ubuntu-latest")
        with self.assertRaisesRegex(ValueError, "BLACKSMITH_RUNNER_ENABLED"):
            parser.resolve_runner_label("blacksmith", "")
        self.assertEqual(parser.resolve_runner_label("blacksmith", "true"), "blacksmith-2vcpu-ubuntu-2604")
        with self.assertRaises(ValueError):
            parser.resolve_runner_label("unknown", "true")

class ParserRunnerSelectionTests(unittest.TestCase):
    def run_parser(self, event, **env):
        with tempfile.TemporaryDirectory() as tmp:
            event_path = Path(tmp) / "event.json"
            output_path = Path(tmp) / "output"
            event_path.write_text(json.dumps(event), encoding="utf-8")
            output_path.write_text("", encoding="utf-8")
            values = {"EVENT_PATH": str(event_path), "GITHUB_OUTPUT": str(output_path), **env}
            with mock.patch.dict(os.environ, values, clear=True):
                parser.main()
            return dict(line.split("=", 1) for line in output_path.read_text(encoding="utf-8").splitlines())

    def comment_event(self, body):
        return {
            "repository": {"full_name": "OpenFooty-Data-Engine/football-prediction-app"},
            "issue": {"number": 731, "pull_request": {"url": "https://api.github.com/x"}},
            "comment": {"id": 42, "body": body, "user": {"login": parser.OWNER}},
        }

    def dispatch_event(self):
        return {"repository": {"full_name": "OpenFooty-Data-Engine/football-prediction-app"},
                "sender": {"login": parser.OWNER}}

    def dispatch_env(self, runner):
        return {"EVENT_NAME": "workflow_dispatch", "DISPATCH_MODE": "test_only", "DISPATCH_TASK": "Add tests",
                "DISPATCH_REPOSITORY": "app", "DISPATCH_FILES": "test_sample.py", "DISPATCH_RUNNER": runner,
                "BLACKSMITH_RUNNER_ENABLED": "true"}

    def test_existing_comment_command_runs_on_github_and_is_claimable(self):
        out = self.run_parser(self.comment_event("/cloud-agent run app test_sample.py"),
                              EVENT_NAME="issue_comment", BLACKSMITH_RUNNER_ENABLED="true")
        self.assertEqual((out["runner"], out["runner_label"]), ("github", "ubuntu-latest"))
        self.assertEqual((out["comment_id"], out["pr_number"]), ("42", "731"))

    def test_comment_command_can_select_blacksmith(self):
        out = self.run_parser(self.comment_event("/cloud-agent run app --runner blacksmith test_sample.py"),
                              EVENT_NAME="issue_comment", BLACKSMITH_RUNNER_ENABLED="true")
        self.assertEqual((out["runner"], out["runner_label"]), ("blacksmith", "blacksmith-2vcpu-ubuntu-2604"))

    def test_blacksmith_comment_fails_closed_without_falling_back(self):
        with self.assertRaisesRegex(ValueError, "BLACKSMITH_RUNNER_ENABLED"):
            self.run_parser(self.comment_event("/cloud-agent run app --runner blacksmith test_sample.py"),
                            EVENT_NAME="issue_comment", BLACKSMITH_RUNNER_ENABLED="false")

    def test_ambiguous_runner_syntax_is_rejected(self):
        for body in ("/cloud-agent run app --runner=blacksmith test_sample.py",
                     "/cloud-agent run app --runner Blacksmith test_sample.py",
                     "/cloud-agent run app test_sample.py --runner blacksmith",
                     "/cloud-agent run app --runner github --runner blacksmith test_sample.py"):
            with self.assertRaises(ValueError, msg=body):
                parser.parse_request_command(body)

    def test_dispatch_runner_choice_is_validated_and_never_claimed(self):
        github = self.run_parser(self.dispatch_event(), **self.dispatch_env("github"))
        self.assertEqual(github["runner_label"], "ubuntu-latest")
        self.assertNotIn("comment_id", github)
        blacksmith = self.run_parser(self.dispatch_event(), **self.dispatch_env("blacksmith"))
        self.assertEqual(blacksmith["runner_label"], "blacksmith-2vcpu-ubuntu-2604")
        with self.assertRaises(ValueError):
            self.run_parser(self.dispatch_event(), **self.dispatch_env("ubuntu-latest"))

class RunnerWorkflowTests(unittest.TestCase):
    workflow = (ROOT / ".github/workflows/cloud-ai-agent-pr-only.yml").read_text(encoding="utf-8")
    probe = (ROOT / ".github/workflows/cloud-ai-agent-runner-probe.yml").read_text(encoding="utf-8")

    def test_write_permissions_are_scoped_to_command_claim_job(self):
        resolve, execute = self.workflow.split("  propose-and-test:")
        self.assertIn("issues: write", resolve)
        self.assertNotIn("issues: write", execute)
        self.assertIn("permissions:\\n      contents: read", execute)

    def test_blacksmith_2604_remains_disabled_until_probe_is_verified(self):
        self.assertIn("BLACKSMITH_RUNNER_ENABLED: 'false'", self.workflow)
        self.assertIn("runs-on: blacksmith-2vcpu-ubuntu-2604", self.probe)

    def test_dispatch_offers_github_default_and_blacksmith(self):
        self.assertIn("options: [github, blacksmith]\n        default: github", self.workflow)
        self.assertIn("DISPATCH_RUNNER: ${{ inputs.runner || 'github' }}", self.workflow)

    def test_agent_job_uses_only_the_validated_label(self):
        self.assertIn("runs-on: ${{ needs.resolve-request.outputs.runner_label }}", self.workflow)
        self.assertEqual(self.workflow.count("runs-on: blacksmith"), 0)

    def test_comment_commands_are_claimed_before_execution(self):
        resolve, execute = self.workflow.split("  propose-and-test:")
        self.assertIn("mark_owner_command.py", resolve)
        self.assertNotIn("mark_owner_command.py", execute)

    def test_probe_uses_the_agent_blacksmith_label_without_privileges(self):
        self.assertIn(f"runs-on: {parser.RUNNER_LABELS['blacksmith']}", self.probe)
        self.assertIn("permissions: {}", self.probe)
        self.assertNotIn("secrets.", self.probe)

if __name__ == "__main__":
    unittest.main()
