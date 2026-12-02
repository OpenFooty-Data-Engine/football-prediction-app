"""Claim an accepted owner comment command so the scheduled poller never replays it."""
from __future__ import annotations
import json
import os
import sys
import urllib.error
import urllib.request

API = "https://api.github.com"
REPOSITORY = "OpenFooty-Data-Engine/football-prediction-app"

def main():
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    comment_id = os.environ.get("CLAIM_COMMENT_ID", "")
    pr_number = os.environ.get("CLAIM_PR_NUMBER", "")
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    runner = os.environ.get("CLAIM_RUNNER", "")
    if not token or not comment_id.isdigit() or not pr_number.isdigit() or not run_id.isdigit() or runner not in {"github", "blacksmith"}:
        raise ValueError("Missing claim credentials or identifiers")
    body = (f"<!-- cloud-agent-processed:{comment_id} -->\n"
            f"Cloud-agent command {comment_id} accepted by run {run_id} on the `{runner}` runner.")
    request = urllib.request.Request(
        f"{API}/repos/{REPOSITORY}/issues/{pr_number}/comments",
        data=json.dumps({"body": body}).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
            "User-Agent": "OpenFooty-Cloud-Agent-Poller",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Could not persist processed-command marker (HTTP {exc.code})") from None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Could not persist processed-command marker ({type(exc).__name__})") from None
    if not isinstance(result.get("id"), int):
        raise RuntimeError("GitHub did not confirm the processed-command marker")
    print(f"Claimed owner command {comment_id} for run {run_id} on the {runner} runner.")

if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Could not persist command marker: {exc}", file=sys.stderr)
        raise SystemExit(2)
