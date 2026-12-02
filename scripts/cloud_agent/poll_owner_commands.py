"""Poll open PR conversations for one unprocessed, owner-authored agent command.

The scheduled fallback is deliberately narrow: only issue comments in this
control repository, authored by the exact owner account, are eligible. It
never reads PR descriptions or review comments and never invokes the model.
"""
from __future__ import annotations
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from parse_trigger import parse_request_command
from mark_owner_command import CLAIM_AUTHOR, CLAIM_REACTION

API = "https://api.github.com"
REPOSITORY = "OpenFooty-Data-Engine/football-prediction-app"
OWNER = "jacksonader003-ship-it"
MAX_PAGES = 2
# Commands older than this are never replayed: they predate claim reactions or
# outlived an outage, and the owner must re-post them deliberately.
MAX_COMMAND_AGE = timedelta(hours=2)

def is_owner_command(comment):
    if not isinstance(comment, dict):
        return False
    user = comment.get("user") or {}
    body = comment.get("body")
    if user.get("login") != OWNER or not isinstance(body, str) or not isinstance(comment.get("id"), int):
        return False
    try:
        parse_request_command(body)
    except ValueError:
        return False
    return True

def paginate(fetch_page, url, max_pages=MAX_PAGES):
    """Fetch every page, failing closed if the configured bound is exceeded."""
    items = []
    current = url
    pages = 0
    while current:
        if pages >= max_pages:
            raise RuntimeError("Pagination limit reached; refusing an incomplete command scan")
        page_items, next_url = fetch_page(current)
        if not isinstance(page_items, list):
            raise RuntimeError("GitHub returned a malformed paginated response")
        items.extend(page_items)
        pages += 1
        current = next_url
    return items

def created_at(comment):
    try:
        return datetime.strptime(comment.get("created_at", ""), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        raise RuntimeError("GitHub returned a command comment without a valid timestamp") from None

def choose_command(pr_comment_sets, now, is_claimed):
    """Return the oldest recent owner command that is_claimed(comment) reports unclaimed, or None."""
    candidates = []
    for pr, comments in pr_comment_sets:
        for comment in comments:
            if not is_owner_command(comment):
                continue
            created = created_at(comment)
            if timedelta(0) <= now - created <= MAX_COMMAND_AGE:
                candidates.append((created, comment["id"], pr, comment))
    for _, _, pr, comment in sorted(candidates, key=lambda row: (row[0], row[1])):
        if not is_claimed(comment):
            return pr, comment
    return None

def claimed_by_reactions(comment, fetch_reactions):
    """A command is claimed once github-actions[bot] has left the claim reaction on it."""
    summary = comment.get("reactions")
    if isinstance(summary, dict) and summary.get(CLAIM_REACTION) == 0:
        return False
    reactions = fetch_reactions(comment["id"])
    return any(isinstance(r, dict) and (r.get("user") or {}).get("login") == CLAIM_AUTHOR
               and r.get("content") == CLAIM_REACTION for r in reactions)

def api_page(token, url):
    request = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "OpenFooty-Cloud-Agent-Poller",
    })
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.loads(response.read().decode("utf-8"))
            link = response.headers.get("Link", "")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"GitHub polling failed with HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"GitHub polling failed ({type(exc).__name__})") from None
    match = re.search(r'<([^>]+)>; rel="next"', link)
    return data, (match.group(1) if match else None)

def fetch_all(token, url):
    return paginate(lambda current: api_page(token, current), url)

def synthetic_event(pr, comment):
    """Shape a polled comment like an issue_comment event, copying real identity fields so
    parse_trigger.py re-checks the author, PR linkage and command exactly as on the fast path."""
    if not isinstance(pr.get("url"), str) or not pr["url"]:
        raise RuntimeError("GitHub returned a pull request without its API URL")
    return {
        "repository": {"full_name": REPOSITORY},
        "issue": {"number": pr["number"], "pull_request": {"url": pr["url"]}},
        "comment": {
            "id": comment["id"],
            "body": comment["body"],
            "user": {"login": (comment.get("user") or {}).get("login")},
            "created_at": comment.get("created_at"),
        },
    }

def emit(values):
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as stream:
        for key, value in values.items():
            if "\n" in str(value) or "\r" in str(value):
                raise ValueError("Multiline workflow output is not permitted")
            stream.write(f"{key}={value}\n")

def main():
    if os.environ.get("GITHUB_REPOSITORY") != REPOSITORY:
        raise RuntimeError("Scheduled command polling is restricted to the public control repository")
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        raise RuntimeError("GITHUB_TOKEN is unavailable to the scheduled poller")
    prs = fetch_all(token, f"{API}/repos/{REPOSITORY}/pulls?state=open&per_page=50")
    if len(prs) > 100:
        raise RuntimeError("Open-PR scan exceeded its configured bound")
    pr_comment_sets = []
    for pr in prs:
        number = pr.get("number")
        if not isinstance(number, int):
            raise RuntimeError("GitHub returned an invalid pull-request record")
        comments = fetch_all(token, f"{API}/repos/{REPOSITORY}/issues/{number}/comments?per_page=100")
        pr_comment_sets.append((pr, comments))
    def fetch_reactions(comment_id):
        return fetch_all(token, f"{API}/repos/{REPOSITORY}/issues/comments/{comment_id}/reactions?content={CLAIM_REACTION}&per_page=100")
    selected = choose_command(pr_comment_sets, datetime.now(timezone.utc),
                              lambda comment: claimed_by_reactions(comment, fetch_reactions))
    if selected is None:
        emit({"has_command": "false"})
        print("No unprocessed owner-authored cloud-agent command found.")
        return
    pr, comment = selected
    event = synthetic_event(pr, comment)
    event_path = Path(os.environ.get("RUNNER_TEMP", ".")) / "cloud-agent-polled-event.json"
    event_path.write_text(json.dumps(event), encoding="utf-8")
    emit({"has_command": "true", "event_path": str(event_path),
          "comment_id": str(comment["id"]), "pr_number": str(pr["number"])})
    print(f"Selected owner command comment {comment['id']} on PR #{pr['number']}.")

if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        print(f"Scheduled command poll failed closed: {exc}", file=sys.stderr)
        raise SystemExit(2)
