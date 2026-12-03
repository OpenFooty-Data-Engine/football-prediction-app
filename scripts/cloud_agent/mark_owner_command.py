"""Atomically claim an accepted owner comment command before execution.

GitHub creates a reaction once per (user, comment, content): the first create
returns 201 and any repeat returns 200. A `github-actions[bot]` claim reaction
is therefore a test-and-set lock shared by the comment fast path, the scheduled
poller and re-runs, so each comment command executes at most once.
"""
from __future__ import annotations
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.github.com"
REPOSITORY = "OpenFooty-Data-Engine/football-prediction-app"
CLAIM_REACTION = "rocket"
CLAIM_AUTHOR = "github-actions[bot]"

def post(token, url, payload, urlopen=None):
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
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
        with (urlopen or urllib.request.urlopen)(request, timeout=30) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"GitHub rejected the command claim (HTTP {exc.code})") from None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Could not reach GitHub to claim the command ({type(exc).__name__})") from None

def claim(token, comment_id, urlopen=None):
    """Return True if this run won the claim, False if the command was already claimed."""
    status, result = post(token, f"{API}/repos/{REPOSITORY}/issues/comments/{comment_id}/reactions",
                          {"content": CLAIM_REACTION}, urlopen)
    if not isinstance(result, dict) or (result.get("user") or {}).get("login") != CLAIM_AUTHOR \
            or result.get("content") != CLAIM_REACTION:
        raise RuntimeError("GitHub did not confirm the claim reaction")
    if status == 201:
        return True
    if status == 200:
        return False
    raise RuntimeError(f"Unexpected claim response (HTTP {status})")

def main():
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    comment_id = os.environ.get("CLAIM_COMMENT_ID", "")
    pr_number = os.environ.get("CLAIM_PR_NUMBER", "")
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    runner = os.environ.get("CLAIM_RUNNER", "")
    rejected = os.environ.get("CLAIM_OUTCOME", "accepted") == "rejected"
    if not token or not comment_id.isdigit() or not pr_number.isdigit() or not run_id.isdigit() \
            or (not rejected and runner not in {"github", "blacksmith"}):
        raise ValueError("Missing claim credentials or identifiers")
    won = claim(token, comment_id)
    if rejected:
        # Retire a command the shared parser refused so the poller does not re-select it every tick.
        if won:
            post(token, f"{API}/repos/{REPOSITORY}/issues/{pr_number}/comments",
                 {"body": f"Cloud-agent command {comment_id} was rejected by run {run_id} and will not be retried. "
                          "See the run log, then post a corrected command."})
        print(f"Retired rejected owner command {comment_id}.")
        return
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as stream:
        stream.write(f"claimed={'true' if won else 'false'}\n")
    if not won:
        print(f"::notice::Owner command {comment_id} was already claimed; this run will not execute it.")
        return
    # Audit trail only; the reaction above is the authoritative claim.
    post(token, f"{API}/repos/{REPOSITORY}/issues/{pr_number}/comments",
         {"body": f"Cloud-agent command {comment_id} claimed by run {run_id} on the `{runner}` runner."})
    print(f"Claimed owner command {comment_id} for run {run_id} on the {runner} runner.")

if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        print(f"Command claim failed closed: {exc}", file=sys.stderr)
        raise SystemExit(2)
