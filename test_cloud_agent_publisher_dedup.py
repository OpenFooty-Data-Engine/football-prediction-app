import base64
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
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


    def test_publisher_main_reuses_same_pr_across_distinct_run_ids(self):
        task = "Implement cross-run PR reuse"
        targets = ["test_example.py"]
        identity = publish_pr.build_publisher_task_identity(REPO, "main", "test_only", task, targets)
        task_key = compute_task_sha256(identity)
        branch = publish_pr.task_branch_name(task_key)
        marker = set_task_key_marker("Existing PR description", task_key)
        existing = make_pr(77, marker, run_id=999)
        existing["head"]["ref"] = branch
        existing["head"]["sha"] = "b" * 40
        existing["html_url"] = "https://github.com/OpenFooty-Data-Engine/football-prediction-app/pull/77"
        existing["base"]["repo"]["full_name"] = REPO

        branch_content = {"value": b"old content\\n"}
        calls = []

        def fake_request(token, method, url, body=None):
            calls.append((method, url, body))
            if method == "GET" and "/contents/test_example.py?" in url:
                if "ref=main" in url:
                    value = b"old content\\n"
                else:
                    value = branch_content["value"]
                return {
                    "type": "file", "encoding": "base64",
                    "content": base64.b64encode(value).decode("ascii"),
                    "sha": "c" * 40,
                }
            if method == "GET" and url.endswith("/git/ref/heads/main"):
                return {"object": {"sha": "a" * 40}}
            if method == "GET" and url.endswith("/git/ref/heads/" + branch):
                return {"object": {"sha": "d" * 40}}
            if method == "GET" and "/compare/" in url:
                return {"status": "ahead", "files": [{"filename": "test_example.py"}]}
            if method == "PUT" and "/contents/test_example.py" in url:
                branch_content["value"] = base64.b64decode(body["content"])
                return {"content": {"sha": "e" * 40}}
            if method == "GET" and url.endswith("/pulls/77"):
                return {
                    "number": 77, "html_url": existing["html_url"],
                    "body": marker, "head": {"ref": branch, "sha": "f" * 40},
                }
            raise AssertionError(f"Unexpected GitHub request: {method} {url}")

        with tempfile.TemporaryDirectory() as directory:
            previous = Path.cwd()
            try:
                os.chdir(directory)
                Path("agent-patch.json").write_text(json.dumps({
                    "target_repository": "football-prediction-app",
                    "access_mode": "test_only",
                    "summary": "updated test",
                    "changes": [{
                        "repo": "football-prediction-app",
                        "path": "test_example.py",
                        "content": "new content\\n",
                    }],
                }), encoding="utf-8")
                for run_id in ("1001", "2002"):
                    output = Path(directory) / f"output-{run_id}.txt"
                    env = {
                        "GH_AGENT_TOKEN": "test-token",
                        "TARGET_REPOSITORY": "app",
                        "ACCESS_MODE": "test_only",
                        "AGENT_TASK": task,
                        "AGENT_TARGET_FILES": "test_example.py",
                        "GITHUB_RUN_ID": run_id,
                        "GITHUB_OUTPUT": str(output),
                    }
                    with patch.dict(os.environ, env, clear=False), patch.object(
                        publish_pr, "request", side_effect=fake_request
                    ), patch.object(publish_pr, "fetch_all_open_prs", return_value=[existing]):
                        with redirect_stdout(StringIO()):
                            publish_pr.main()
                    self.assertEqual(output.read_text(encoding="utf-8"), "pr_number=77\\n")
            finally:
                os.chdir(previous)

        self.assertEqual(branch_content["value"], b"new content\\n")
        self.assertFalse(any(method == "POST" and ("/git/refs" in url or "/pulls" in url)
                             for method, url, _ in calls))
        self.assertTrue(any(method == "GET" and url.endswith("/pulls/77")
                            for method, url, _ in calls))

if __name__ == "__main__":
    unittest.main()
