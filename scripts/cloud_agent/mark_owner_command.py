"""Persist an idempotency marker after a polled owner command is published."""
from __future__ import annotations
import json
import os
import re
import sys
import urllib.error
import urllib.request

API = "https://api.github.com"
REPOSITORY = "OpenFooty-Data-Engine/football-prediction-app"

def main():
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    comment_id = os.environ.get("POLL_COMMENT_ID", "")
    pr_number = os.environ.get("POLL_PR_NUMBER", "")
    if not token or not comment_id.isdigit() or not pr_number.isdigit():
        raise ValueError("Missing poll marker credentials or identifiers")
    body = f"<!-- cloud-agent-processed:{comment_id} -->\nCloud-agent command {comment_id} published successfully."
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
    if not isinstance(result.get("id"), int):
        raise RuntimeError("GitHub did not confirm the processed-command marker")
    print(f"Persisted processed marker for owner command {comment_id}.")

if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Could not persist command marker: {exc}", file=sys.stderr)
        raise SystemExit(2)
