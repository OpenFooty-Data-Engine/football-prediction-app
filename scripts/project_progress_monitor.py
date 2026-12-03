#!/usr/bin/env python3
"""Read-only 30-minute progress monitor for the two OpenFooty repositories."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

APP_REPO = "OpenFooty-Data-Engine/football-prediction-app"
ENGINE_REPO = "OpenFooty-Data-Engine/OpenFooty-Data-Engine"
TRACKING_ISSUE = 721
MARKER = "<!-- openfooty-progress-monitor -->"
OWNER = "@jacksonader003-ship-it"


def api(token: str, url: str, method: str = "GET", payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        url, data=data, method=method,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=25) as response:
        raw = response.read()
        return json.loads(raw) if raw else {}


def repo_snapshot(repo: str, token: str) -> dict:
    base = f"https://api.github.com/repos/{repo}"
    runs = api(token, f"{base}/actions/runs?per_page=50").get("workflow_runs", [])
    prs = api(token, f"{base}/pulls?state=open&per_page=8")
    return {
        "repo": repo,
        "runs": [{
            "id": r.get("id"), "name": r.get("name"), "status": r.get("status"),
            "conclusion": r.get("conclusion"), "url": r.get("html_url"),
            "created_at": r.get("created_at"),
        } for r in runs],
        "prs": [{
            "number": p.get("number"), "title": p.get("title"),
            "draft": p.get("draft"), "updated_at": p.get("updated_at"),
            "url": p.get("html_url"), "head_sha": (p.get("head") or {}).get("sha"),
        } for p in prs],
    }


def fingerprint(snapshots: list[dict]) -> str:
    canonical = json.dumps(snapshots, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


def latest_workflow_status(snapshots: list[dict], repo: str, workflow_name: str) -> str:
    snapshot = next((item for item in snapshots if item.get('repo') == repo), {})
    matches = [run for run in snapshot.get('runs', []) if run.get('name') == workflow_name]
    if not matches:
        return 'not observed yet'
    run = matches[0]
    state = run.get('status') if run.get('status') != 'completed' else 'completed / ' + str(run.get('conclusion'))
    return state + ' — ' + str(run.get('url'))
def render_report(snapshots: list[dict], digest: str) -> str:
    lines = [
        f"{MARKER}<!-- fingerprint:{digest} -->",
        f"## OpenFooty 30-minute project monitor — {OWNER}",
        f"_Checked {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}. Read-only status; no approvals or merges._",
    ]
    for snap in snapshots:
        lines.append(f"### {snap['repo']}")
        if snap["runs"]:
            for run in snap["runs"][:5]:
                state = run["status"] if run["status"] != "completed" else f"completed / {run['conclusion']}"
                lines.append(f"- Run [{run['name']} #{run['id']}]({run['url']}): **{state}** ({run['created_at']})")
        else:
            lines.append("- No recent workflow runs returned.")
        if snap["prs"]:
            for pr in snap["prs"][:5]:
                lines.append(f"- PR [#{pr['number']} — {pr['title']}]({pr['url']}) — {'draft' if pr['draft'] else 'open'}, updated {pr['updated_at']}")
        else:
            lines.append("- No open pull requests.")
    lines.extend([
        "### Three-agent rollout",
        "- **Engineering:** " + latest_workflow_status(snapshots, APP_REPO, "Cloud AI Agent - bounded PR proposal"),
        "- **Independent auditor (read-only):** " + latest_workflow_status(snapshots, APP_REPO, "Agent Role - Independent Auditor"),
        "- **Evidence review (decision packet only):** " + latest_workflow_status(snapshots, APP_REPO, "Agent Role - Evidence Review"),
        "- Role statuses come from actual workflow runs; an unobserved run is not proof of readiness.",
        "### Escalation",
        "Review any failed/in-progress run linked above. Evidence review cannot approve or merge; owner-only decisions remain paused until explicitly authorized.",
    ])
    return "\n".join(lines)


def latest_monitor_fingerprint(comments: list[dict]) -> str | None:
    for comment in reversed(comments):
        body = comment.get("body") or ""
        if MARKER in body:
            match = re.search(r"<!-- fingerprint:([0-9a-f]{16}) -->", body)
            return match.group(1) if match else None
    return None


def publish_if_changed(token: str, report: str, digest: str) -> bool:
    base = f"https://api.github.com/repos/{APP_REPO}/issues/{TRACKING_ISSUE}/comments"
    comments = api(token, base + "?per_page=100")
    if latest_monitor_fingerprint(comments) == digest:
        print("No material change; notification suppressed.")
        return False
    api(token, base, method="POST", payload={"body": report})
    print("Published changed project status to tracking PR conversation.")
    return True


def main():
    app_token = os.environ["GITHUB_TOKEN"]
    engine_token = os.environ.get("GH_AGENT_TOKEN") or app_token
    snapshots = [repo_snapshot(APP_REPO, app_token), repo_snapshot(ENGINE_REPO, engine_token)]
    digest = fingerprint(snapshots)
    report = render_report(snapshots, digest)
    publish_if_changed(app_token, report, digest)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"Progress monitor failed closed: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise
