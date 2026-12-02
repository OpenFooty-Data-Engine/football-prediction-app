"""Merge only a cloud-agent PR whose exact test-only patch passed PR checks."""
from __future__ import annotations
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

API = "https://api.github.com"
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

def safe_path(path: str) -> bool:
    if not isinstance(path, str) or not path or path.startswith("/") or "\\" in path:
        return False
    if any(part in {"", ".", ".."} for part in path.split("/")):
        return False
    low = path.lower()
    denied = (
        ".github/", "scripts/cloud_agent/", "tvd.py", "engine.py", "app.py",
        "requirements", "pyproject.toml", "setup.py", "lock", "secret", "credential",
        "migration", "database", "provider", "adapter", "collector", "collection",
        "prediction", "model", "scoring", "ledger", "workflow", "config/", "data/",
        "diagnostics/", "reports/",
    )
    return (
        not any(token in low for token in denied)
        and path.endswith(".py")
        and (path.startswith("tests/") or re.fullmatch(r"test_[A-Za-z0-9_]+\.py", path) is not None)
    )

def main():
    token = os.environ.get("GH_AGENT_TOKEN", "").strip()
    key = os.environ.get("TARGET_REPOSITORY", "").strip()
    repo = REPOS.get(key)
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    pr_number = os.environ.get("PR_NUMBER", "")
    targets = [x.strip() for x in re.split(r"[,\n]+", os.environ.get("AGENT_TARGET_FILES", "")) if x.strip()]
    if not token or not repo or not run_id.isdigit() or not pr_number.isdigit():
        raise SystemExit("Missing or invalid merge authorization metadata")
    if not targets or len(targets) > 5 or len(set(targets)) != len(targets) or not all(safe_path(x) for x in targets):
        raise SystemExit("Target list is outside the test-only allowlist")

    pr_url = f"{API}/repos/{repo}/pulls/{pr_number}"
    pr = request(token, "GET", pr_url)
    expected_branch = f"agent/cloud-{run_id}"
    if (
        pr.get("state") != "open"
        or pr.get("draft") is True
        or pr.get("base", {}).get("ref") != "main"
        or pr.get("head", {}).get("ref") != expected_branch
        or pr.get("body", "").find(f"Workflow run: {run_id}") < 0
        or not pr.get("title", "").startswith("Cloud agent proposal:")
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
    if any(not safe_path(item.get("filename", "")) for item in files):
        raise RuntimeError("PR contains a protected or non-test file")

    deadline = time.monotonic() + MAX_WAIT_SECONDS
    while True:
        check_data = request(token, "GET", f"{API}/repos/{repo}/commits/{sha}/check-runs?per_page=100")
        checks = check_data.get("check_runs", [])
        statuses = request(token, "GET", f"{API}/repos/{repo}/commits/{sha}/statuses")
        status_rows = statuses if isinstance(statuses, list) else []
        if any(row.get("state") in {"failure", "error"} for row in status_rows):
            raise RuntimeError("A commit status failed; PR left open")
        if checks and all(
            row.get("status") == "completed" and row.get("conclusion") == "success"
            for row in checks
        ) and all(row.get("state") == "success" for row in status_rows):
            break
        if any(
            row.get("status") == "completed" and row.get("conclusion") not in {"success", None}
            for row in checks
        ):
            raise RuntimeError("A PR check failed or was cancelled; PR left open")
        if time.monotonic() >= deadline:
            raise RuntimeError("PR checks did not all complete successfully within 20 minutes; PR left open")
        print(f"Waiting for PR checks: {len(checks)} check run(s), {len(status_rows)} status(es).", flush=True)
        time.sleep(POLL_SECONDS)

    latest = request(token, "GET", pr_url)
    if latest.get("head", {}).get("sha") != sha or latest.get("state") != "open":
        raise RuntimeError("PR changed while checks were running; refusing to merge")
    files_again = request(token, "GET", f"{API}/repos/{repo}/pulls/{pr_number}/files?per_page=100")
    if {item.get("filename") for item in files_again} != set(targets) or len(files_again) != len(targets):
        raise RuntimeError("PR changed-file list changed during validation")

    result = request(
        token, "PUT", f"{API}/repos/{repo}/pulls/{pr_number}/merge",
        {"sha": sha, "merge_method": "squash"},
    )
    if result.get("merged") is not True:
        raise RuntimeError("GitHub did not confirm the automatic merge")
    print(f"Automatically merged validated test-only PR #{pr_number} at {result.get('sha')}.")
    print("Merge was blocked unless the exact target-file set and all PR checks passed.")

if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        print(f"Automatic merge stopped safely: {exc}", file=sys.stderr)
        raise SystemExit(1)
