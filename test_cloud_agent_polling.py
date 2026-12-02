"""Deterministic tests for the scheduled owner-command recovery path."""
import importlib.util
from pathlib import Path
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
        self.assertIsNone(poller.choose_command([(pr, comments)]))

    def test_oldest_unprocessed_owner_command_is_selected(self):
        pr = {"number": 10}
        comments = [
            self.comment(102, "/cloud-agent run app test_b.py", created="2026-12-02T11:00:00Z"),
            self.comment(101, "/cloud-agent run app test_a.py", created="2026-12-02T10:00:00Z"),
        ]
        selected = poller.choose_command([(pr, comments)])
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

if __name__ == "__main__":
    unittest.main()
