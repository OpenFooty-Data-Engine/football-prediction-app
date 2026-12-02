"""Merge only a cloud-agent PR whose exact test-only patch passed PR workflow runs."""
from __future__ import annotations
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from access_policy import parse_targets, safe_target

API = "https://api.github.com"
OWNER = "jacksonader003-ship-it"
REPOS = {
    "app": "OpenFooty-Data-Engine/football-prediction-app",
    "engine": "OpenFooty-Data-Engine/OpenFooty-Data-Engine",
}
MAX_WAIT_SECONDS = 1200
POLL_SECONDS = 15

def request(token: str, method: str, url: str, body=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
        "User-Agent": "OpenFooty-Bounded-Agent",
    })
    try:
        with urllib.request.urlopen(req, timeout=45) as response:
            raw = response.read()
            return json.loads(raw.decode("utf-8")) if raw else {}
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"GitHub API operation failed with HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"GitHub API operation failed ({type(exc).__name__})") from None

def safe_path(path: str, mode: str = "test_only") -> bool:
    """Compatibility wrapper around the shared fail-closed allowlist."""
    return safe_target(mode, path)

def get_pr_workflow_runs(token: str, repo: str, sha: str, pr_number: int):
    url = f"{API}/repos/{repo}/actions/runs?head_sha={sha}&per_page=100"
    data = request(token, "GET", url)
    if data.get("total_count", 0) > 100:
        raise RuntimeError("More than 100 workflow runs exist for this SHA; refusing incomplete validation")
    runs = [
        row for row in data.get("workflow_runs", [])
        if row.get("event") == "pull_request"
        and any(item.get("number") == pr_number for item in row.get("pull_requests", []))
    ]
    if not runs:
        raise RuntimeError("No pull-request workflow runs were found for this PR head SHA")
    return runs

def workflow_runs_pass(runs: list[dict]) -> bool:
    for run in runs:
        if run.get("status") == "completed" and run.get("conclusion") != "success":
            raise RuntimeError("A PR workflow failed, was cancelled, or did not conclude successfully; PR left open")
    return all(run.get("status") == "completed" and run.get("conclusion") == "success" for run in runs)

def main():
    token = os.environ.get("GH_AGENT_TOKEN", "").strip()
    key = os.environ.get("TARGET_REPOSITORY", "").strip()
    repo = REPOS.get(key)
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    pr_number = os.environ.get("PR_NUMBER", "")
    mode = os.environ.get("ACCESS_MODE", "test_only").strip()
    raw_targets = os.environ.get("AGENT_TARGET_FILES", "")
    if not token or not repo or not run_id.isdigit() or not pr_number.isdigit():
        raise SystemExit("Missing or invalid merge authorization metadata")
    if mode not in {"test_only", "project"}:
        raise SystemExit("Unknown access mode; refusing to merge")
    try:
        targets = parse_targets(raw_targets, mode)
    except ValueError as exc:
        raise SystemExit(f"Target list is outside the {mode} allowlist: {exc}") from None

    pr_url = f"{API}/repos/{repo}/pulls/{pr_number}"
    pr = request(token, "GET", pr_url)
    expected_branch = f"agent/cloud-{run_id}"
    if (
        pr.get("state") != "open"
        or pr.get("draft") is True
        or pr.get("base", {}).get("ref") != "main"
        or pr.get("base", {}).get("repo", {}).get("full_name") != repo
        or pr.get("head", {}).get("ref") != expected_branch
        or pr.get("head", {}).get("repo", {}).get("full_name") != repo
        or pr.get("user", {}).get("login") != OWNER
        or f"Workflow run: {run_id}" not in pr.get("body", "")
        or not (
            pr.get("title", "").startswith("Cloud agent proposal:")
            if mode == "test_only"
            else pr.get("title", "").startswith("Cloud agent [project]:")
        )
        or f"Access mode: {mode}." not in pr.get("body", "")
    ):
        raise RuntimeError("PR identity or provenance did not match this successful agent run")
    sha = pr.get("head", {}).get("sha", "")
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise RuntimeError("PR head SHA is invalid")

    files = request(token, "GET", f"{API}/repos/{repo}/pulls/{pr_number}/files?per_page=100")
    changed = {item.get("filename") for item in files}
    if changed != set(targets) or len(files) != len(targets):
        raise RuntimeError("PR changed-file list does not exactly match the approved targets")
    if any(item.get("status") not in {"added", "modified"} for item in files):
        raise RuntimeError("Deleted or renamed files are not eligible for automatic merge")
    if any(not safe_path(item.get("filename", ""), mode) for item in files):
        raise RuntimeError("PR contains a protected or out-of-scope file")

    deadline = time.monotonic() + MAX_WAIT_SECONDS
    while True:
        runs = get_pr_workflow_runs(token, repo, sha, int(pr_number))
        if workflow_runs_pass(runs):
            break
        if time.monotonic() >= deadline:
            raise RuntimeError("PR workflows did not all complete successfully within 20 minutes; PR left open")
        print(f"Waiting for PR workflows: {len(runs)} run(s).", flush=True)
        time.sleep(POLL_SECONDS)

    latest = request(token, "GET", pr_url)
    if latest.get("head", {}).get("sha") != sha or latest.get("state") != "open":
        raise RuntimeError("PR changed while workflows were running; refusing to merge")
    files_again = request(token, "GET", f"{API}/repos/{repo}/pulls/{pr_number}/files?per_page=100")
    if (
        {item.get("filename") for item in files_again} != set(targets)
        or len(files_again) != len(targets)
        or any(item.get("status") not in {"added", "modified"} for item in files_again)
        or any(not safe_path(item.get("filename", ""), mode) for item in files_again)
    ):
        raise RuntimeError("PR changed-file list changed during validation")
    if not workflow_runs_pass(get_pr_workflow_runs(token, repo, sha, int(pr_number))):
        raise RuntimeError("PR workflow state changed during final validation")

    result = request(
        token, "PUT", f"{API}/repos/{repo}/pulls/{pr_number}/merge",
        {"sha": sha, "merge_method": "squash"},
    )
    if result.get("merged") is not True:
        raise RuntimeError("GitHub did not confirm the automatic merge")
    print(f"Automatically merged validated {mode} PR #{pr_number} at {result.get('sha')}.")
    print("Merge required owner-trigger provenance, exact target files, protected-path policy, unchanged SHA and successful PR workflows.")

if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        print(f"Automatic merge stopped safely: {exc}", file=sys.stderr)
        raise SystemExit(1)
