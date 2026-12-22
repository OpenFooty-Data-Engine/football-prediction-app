"""Deterministic tests for the scheduled owner-command recovery path."""
import importlib.util
import json
import os
import re
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
import unittest
from unittest.mock import patch
import urllib.error

ROOT = Path(__file__).resolve().parents[1]

def load_module(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

poller = load_module("cloud_agent_poller", "scripts/cloud_agent/poll_owner_commands.py")
parser = load_module("cloud_agent_parser_runner", "scripts/cloud_agent/parse_trigger.py")
claimer = load_module("cloud_agent_claim", "scripts/cloud_agent/mark_owner_command.py")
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

    def test_claimed_command_is_never_replayed(self):
        comments = [self.comment(100, "/cloud-agent run app test_x.py")]
        self.assertIsNone(poller.choose_command([({"number": 10}, comments)], NOW, lambda c: True))

    def test_only_github_actions_claim_reaction_counts_as_claimed(self):
        command = dict(self.comment(100, "/cloud-agent run app test_x.py"), reactions={"rocket": 2})
        others = [{"content": "rocket", "user": {"login": poller.OWNER}},
                  {"content": "rocket", "user": {"login": "someone-else"}}]
        self.assertFalse(poller.claimed_by_reactions(command, lambda ident: others))
        bot = others + [{"content": "rocket", "user": {"login": "github-actions[bot]"}}]
        self.assertTrue(poller.claimed_by_reactions(command, lambda ident: bot))

    def test_zero_claim_reactions_skips_the_lookup(self):
        command = dict(self.comment(100, "/cloud-agent run app test_x.py"), reactions={"rocket": 0})
        def fail(ident):
            raise AssertionError("reaction lookup should be skipped")
        self.assertFalse(poller.claimed_by_reactions(command, fail))

    def test_missing_reaction_summary_is_looked_up(self):
        command = self.comment(100, "/cloud-agent run app test_x.py")
        self.assertTrue(poller.claimed_by_reactions(
            command, lambda ident: [{"content": "rocket", "user": {"login": "github-actions[bot]"}}]))

    def test_reaction_lookup_errors_fail_closed(self):
        command = dict(self.comment(100, "/cloud-agent run app test_x.py"), reactions={"rocket": 1})
        def boom(ident):
            raise RuntimeError("GitHub polling failed with HTTP 403")
        with self.assertRaises(RuntimeError):
            poller.choose_command([({"number": 10}, [command])], NOW,
                                  lambda c: poller.claimed_by_reactions(c, boom))

    def test_other_users_bots_and_non_commands_are_never_selected(self):
        comments = [
            self.comment(100, "/cloud-agent run app test_x.py", author="someone-else"),
            self.comment(101, "/cloud-agent run app test_x.py", author="github-actions[bot]"),
            self.comment(102, "please /cloud-agent run app test_x.py"),
            self.comment(103, "/cloud-agent signoff merge 731 " + "a" * 40),
        ]
        self.assertIsNone(poller.choose_command([({"number": 10}, comments)], NOW, lambda c: False))

    def test_oldest_unclaimed_command_wins_across_prs(self):
        older = self.comment(101, "/cloud-agent run app test_a.py", created="2026-12-02T10:00:00Z")
        newer = self.comment(102, "/cloud-agent run app test_b.py", created="2026-12-02T11:00:00Z")
        newest = self.comment(103, "/cloud-agent run app test_c.py", created="2026-12-02T11:10:00Z")
        sets = [({"number": 10}, [newer, older]), ({"number": 11}, [newest])]
        self.assertEqual(poller.choose_command(sets, NOW, lambda c: False)[1]["id"], 101)
        self.assertEqual(poller.choose_command(sets, NOW, lambda c: c["id"] == 101)[1]["id"], 102)

    def test_commands_older_than_the_replay_window_are_never_replayed(self):
        stale = (NOW - poller.MAX_COMMAND_AGE - timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        comments = [self.comment(100, "/cloud-agent run app test_x.py", created=stale)]
        self.assertIsNone(poller.choose_command([({"number": 10}, comments)], NOW, lambda c: False))

    def test_command_without_valid_timestamp_fails_closed(self):
        comments = [self.comment(100, "/cloud-agent run app test_x.py", created="yesterday")]
        with self.assertRaises(RuntimeError):
            poller.choose_command([({"number": 10}, comments)], NOW, lambda c: False)

    def test_future_dated_command_is_not_selected(self):
        future = (NOW + timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        comments = [self.comment(100, "/cloud-agent run app test_x.py", created=future)]
        self.assertIsNone(poller.choose_command([({"number": 10}, comments)], NOW, lambda c: False))

    def test_default_pagination_bound_covers_three_page_active_pr_threads(self):
        pages = {
            "page1": ([1], "page2"),
            "page2": ([2], "page3"),
            "page3": ([3], None),
        }
        self.assertEqual(poller.MAX_PAGES, 4)
        self.assertEqual(poller.paginate(lambda url: pages[url], "page1"), [1, 2, 3])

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

class FakeResponse:
    def __init__(self, status, payload):
        self.status, self.payload = status, payload
    def __enter__(self):
        return self
    def __exit__(self, *exc):
        return False
    def read(self):
        return json.dumps(self.payload).encode("utf-8")

class ClaimTests(unittest.TestCase):
    reaction = {"content": "rocket", "user": {"login": "github-actions[bot]"}}

    def test_first_claim_wins_and_repeat_claim_is_refused(self):
        self.assertTrue(claimer.claim("t", "42", lambda req, timeout: FakeResponse(201, self.reaction)))
        self.assertFalse(claimer.claim("t", "42", lambda req, timeout: FakeResponse(200, self.reaction)))

    def test_claim_targets_the_comment_reaction_endpoint(self):
        seen = []
        def urlopen(req, timeout):
            seen.append((req.get_method(), req.full_url, json.loads(req.data)))
            return FakeResponse(201, self.reaction)
        claimer.claim("t", "42", urlopen)
        self.assertEqual(seen, [("POST", f"{claimer.API}/repos/{claimer.REPOSITORY}/issues/comments/42/reactions",
                                 {"content": "rocket"})])

    def test_claim_fails_closed_on_errors_and_unexpected_responses(self):
        def forbidden(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 403, "forbidden", {}, None)
        with self.assertRaises(RuntimeError):
            claimer.claim("t", "42", forbidden)
        with self.assertRaises(RuntimeError):
            claimer.claim("t", "42", lambda req, timeout: FakeResponse(201, {"content": "rocket", "user": {"login": "x"}}))
        with self.assertRaises(RuntimeError):
            claimer.claim("t", "42", lambda req, timeout: FakeResponse(202, self.reaction))

class RetireRejectedCommandTests(unittest.TestCase):
    def test_rejected_command_is_claimed_without_a_runner(self):
        calls = []
        def urlopen(req, timeout):
            calls.append(req.full_url)
            if req.full_url.endswith("/reactions"):
                return FakeResponse(201, ClaimTests.reaction)
            return FakeResponse(201, {"id": 1})
        env = {"GITHUB_TOKEN": "t", "CLAIM_COMMENT_ID": "42", "CLAIM_PR_NUMBER": "731",
               "GITHUB_RUN_ID": "9", "CLAIM_OUTCOME": "rejected"}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, dict(env, GITHUB_OUTPUT=str(Path(tmp) / "o")), clear=True), \
                mock.patch.object(claimer.urllib.request, "urlopen", urlopen):
            claimer.main()
        self.assertTrue(calls[0].endswith("/issues/comments/42/reactions"))
        self.assertTrue(calls[1].endswith("/issues/731/comments"))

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

    def polled_event(self, body, author=parser.OWNER):
        pr = {"number": 731, "url": "https://api.github.com/repos/OpenFooty-Data-Engine/football-prediction-app/pulls/731"}
        comment = {"id": 42, "body": body, "created_at": "2026-12-02T10:00:00Z", "user": {"login": author}}
        return poller.synthetic_event(pr, comment)

    def test_polled_event_passes_the_same_parser_and_allowlist(self):
        out = self.run_parser(self.polled_event("/cloud-agent run app test_sample.py"),
                              EVENT_NAME="issue_comment", BLACKSMITH_RUNNER_ENABLED="false")
        self.assertEqual((out["target_files"], out["runner_label"]), ("test_sample.py", "ubuntu-latest"))
        self.assertEqual((out["comment_id"], out["pr_number"]), ("42", "731"))

    def test_polled_event_is_rechecked_by_the_parser(self):
        for event in (self.polled_event("/cloud-agent run app test_sample.py", author="someone-else"),
                      self.polled_event("/cloud-agent run app app.py"),
                      self.polled_event("/cloud-agent run app ../secrets/test_x.py"),
                      self.polled_event("/cloud-agent run app --runner blacksmith test_sample.py")):
            with self.assertRaises(ValueError):
                self.run_parser(event, EVENT_NAME="issue_comment", BLACKSMITH_RUNNER_ENABLED="false")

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
    ci = (ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8")

    def test_standard_ci_uses_free_github_hosted_runner(self):
        self.assertIn("runs-on: ubuntu-latest", self.ci)
        self.assertNotIn("runs-on: blacksmith", self.ci)

    def test_blacksmith_probe_is_manual_only(self):
        self.assertIn("workflow_dispatch", self.probe)
        self.assertNotIn("pull_request:", self.probe)

    def test_write_permissions_are_scoped_to_command_claim_job(self):
        resolve, execute = self.workflow.split("  propose-and-test:")
        self.assertIn("issues: write", resolve)
        self.assertNotIn("issues: write", execute)
        self.assertIn("permissions:\n      actions: read\n      contents: read", execute)

    def test_blacksmith_2604_is_enabled_only_with_recorded_probe_proof(self):
        self.assertIn("BLACKSMITH_RUNNER_ENABLED: 'true'", self.workflow)
        self.assertIn("Proven by probe run 46938635638", self.workflow)
        self.assertIn("runs-on: blacksmith-2vcpu-ubuntu-2604", self.probe)
        self.assertEqual(self.workflow.count("BLACKSMITH_RUNNER_ENABLED:"), 1)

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
        self.assertIn("steps.claim.outputs.claimed == 'true'", resolve)

    def test_parser_rejections_are_retired_instead_of_re_polled(self):
        resolve = self.workflow.split("  propose-and-test:")[0]
        retire = resolve.split("- name: Retire owner comment command rejected by the parser")[1]
        self.assertIn("steps.request.outcome == 'failure'", retire)
        self.assertIn("github.event_name != 'workflow_dispatch'", retire)
        self.assertIn("CLAIM_OUTCOME: rejected", retire)

    def test_poll_ticks_and_distinct_owner_commands_use_isolated_concurrency_groups(self):
        self.assertIn("group: cloud-ai-agent-pr-only-${{ github.event_name == 'schedule' && 'poll' || github.event.comment.id || github.run_id }}", self.workflow)
        self.assertIn("github.event.comment.id", self.workflow)
        self.assertIn("github.run_id", self.workflow)
        self.assertIn("&& 'poll'", self.workflow)
        self.assertIn("cancel-in-progress: false", self.workflow)
        self.assertIn('cron: "*/5 * * * *"', self.workflow)

    def test_scheduled_runs_reuse_the_comment_validation_pipeline(self):
        self.assertIn("EVENT_NAME: ${{ github.event_name == 'schedule' && 'issue_comment' || github.event_name }}", self.workflow)
        self.assertEqual(self.workflow.count("parse_trigger.py"), 1)
        self.assertEqual(self.workflow.count("publish_pr.py"), 1)
        self.assertEqual(self.workflow.count("auto_merge_pr.py"), 1)

    def test_no_privileged_permissions_and_expected_provider_secrets(self):
        for scope in ("actions: write", "administration", "secrets: write", "deployments"):
            self.assertNotIn(scope, self.workflow)
        self.assertEqual(sorted(set(re.findall(r"secrets\.(\w+)", self.workflow))),
                         ["CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_ACCOUNT_ID2", "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_API_TOKEN2", "GEMINI_API_KEY", "GH_AGENT_TOKEN", "NVIDIA_API_KEY"])
        model_step = self.workflow.split("- name: Generate bounded patch proposal")[1].split("- name:")[0]
        self.assertNotIn("GITHUB_TOKEN", model_step)
        self.assertNotIn("GH_AGENT_TOKEN", model_step)

    def test_probe_uses_the_agent_blacksmith_label_without_privileges(self):
        self.assertIn(f"runs-on: {parser.RUNNER_LABELS['blacksmith']}", self.probe)
        self.assertIn("permissions: {}", self.probe)
        self.assertNotIn("secrets.", self.probe)

class DisabledOperationsTests(unittest.TestCase):
    workflow = (ROOT / ".github/workflows/cloud-ai-agent-pr-only.yml").read_text(encoding="utf-8")
    poller_source = (ROOT / "scripts/cloud_agent/poll_owner_commands.py").read_text(encoding="utf-8")
    claim_source = (ROOT / "scripts/cloud_agent/mark_owner_command.py").read_text(encoding="utf-8")

    def test_command_paths_cannot_dispatch_collection_prediction_or_training(self):
        for source in (self.workflow, self.poller_source, self.claim_source):
            for forbidden in ("/dispatches", "upcoming-fixture-collection", "scheduled-tipmaster-refresh",
                              "autonomous-development", "gh workflow run"):
                self.assertNotIn(forbidden, source)
            # A public composite-action reference contains "/.github/actions/".
            # Block GitHub REST workflow/action dispatch endpoints, not that safe
            # repository path.
            self.assertNotRegex(source, r"/repos/[^/\s]+/[^/\s]+/actions/")

    def test_poller_and_claim_only_touch_pr_conversation_endpoints(self):
        endpoints = re.findall(r'f"\{API\}/repos/\{REPOSITORY\}/([a-z]+)', self.poller_source + self.claim_source)
        self.assertTrue(endpoints)
        self.assertEqual(set(endpoints), {"pulls", "issues"})

    def test_model_prompt_still_forbids_collection_prediction_and_training(self):
        prompt = (ROOT / "scripts/cloud_agent/patch_agent.py").read_text(encoding="utf-8")
        self.assertIn("Never execute or enable natural collection, fixture discovery, predictions or training.", prompt)

if __name__ == "__main__":
    unittest.main()
