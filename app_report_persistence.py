"""GitHub report persistence helpers used by the Streamlit application."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone

import requests

from report_retention import prune_report_archives, should_prune


class ReportPersistenceDisabled(RuntimeError):
    """The optional archive token is absent, so archiving is switched off.

    This is a configuration state, not a failure: callers skip quietly instead of
    reporting a problem the reader cannot act on.
    """


def ledger_signature(records):
    return json.dumps(records, sort_keys=True, ensure_ascii=False, default=str)


def _blob_url(owner_repo: str, branch: str, path: str) -> str:
    return f"https://github.com/{owner_repo}/blob/{branch}/{path}"


def _commit_files(
    owner_repo: str,
    headers: dict,
    branch: str,
    files,
    message: str,
    http=None,
    attempts: int = 3,
) -> str:
    """Write every file in one commit and return the commit sha.

    Writing the archive and the latest copy through the contents API took two
    commits, so a failure between them left an archive with no matching latest
    copy. One tree, one commit, one ref update makes the pair atomic and halves
    the commit count. A concurrent writer moves the ref under us, which the
    update rejects; that is retried rather than forced.
    """
    http = requests if http is None else http
    last_status = None
    for attempt in range(attempts):
        head = http.get(
            f"https://api.github.com/repos/{owner_repo}/git/ref/heads/{branch}",
            headers=headers,
            timeout=20,
        )
        if head.status_code != 200:
            raise RuntimeError(
                f"GitHub ref lookup failed for {branch} (HTTP {head.status_code})."
            )
        head_sha = head.json()["object"]["sha"]
        base = http.get(
            f"https://api.github.com/repos/{owner_repo}/git/commits/{head_sha}",
            headers=headers,
            timeout=20,
        )
        if base.status_code != 200:
            raise RuntimeError(
                f"GitHub commit lookup failed for {head_sha} (HTTP {base.status_code})."
            )
        entries = []
        for path, content in files:
            blob = http.post(
                f"https://api.github.com/repos/{owner_repo}/git/blobs",
                headers=headers,
                json={
                    "content": base64.b64encode(content).decode("ascii"),
                    "encoding": "base64",
                },
                timeout=30,
            )
            if blob.status_code != 201:
                raise RuntimeError(
                    f"GitHub blob write failed for {path} (HTTP {blob.status_code})."
                )
            entries.append(
                {"path": path, "mode": "100644", "type": "blob", "sha": blob.json()["sha"]}
            )
        tree = http.post(
            f"https://api.github.com/repos/{owner_repo}/git/trees",
            headers=headers,
            json={"base_tree": base.json()["tree"]["sha"], "tree": entries},
            timeout=30,
        )
        if tree.status_code != 201:
            raise RuntimeError(f"GitHub tree write failed (HTTP {tree.status_code}).")
        commit = http.post(
            f"https://api.github.com/repos/{owner_repo}/git/commits",
            headers=headers,
            json={"message": message, "tree": tree.json()["sha"], "parents": [head_sha]},
            timeout=30,
        )
        if commit.status_code != 201:
            raise RuntimeError(f"GitHub commit failed (HTTP {commit.status_code}).")
        new_sha = commit.json()["sha"]
        update = http.patch(
            f"https://api.github.com/repos/{owner_repo}/git/refs/heads/{branch}",
            headers=headers,
            json={"sha": new_sha, "force": False},
            timeout=20,
        )
        if update.status_code == 200:
            return new_sha
        last_status = update.status_code
        if update.status_code in (409, 422) and attempt < attempts - 1:
            time.sleep(0.25 * (attempt + 1))
            continue
        raise RuntimeError(
            f"GitHub ref update failed for {branch} (HTTP {update.status_code})."
        )
    raise RuntimeError(f"GitHub ref update failed for {branch} (HTTP {last_status}).")


def redact_secrets(text: str, *, limit: int | None = None) -> str:
    """Remove credentials from text that may be shown or uploaded.

    Covers bearer tokens, URL passwords and ``key=value`` credential patterns. A
    caller that renders the result keeps the failure, not the credential.
    """
    raw = str(text or "")
    raw = re.sub(r"(?i)(Bearer\s+)[A-Za-z0-9._~+/=-]+", r"\1[REDACTED]", raw)
    raw = re.sub(r"(postgres(?:ql)?://[^:/\s]+:)[^@/\s]+@", r"\1[REDACTED]@", raw)
    raw = re.sub(
        r"(?i)(api[_-]?key|token|password|secret)(\s*[=:]\s*)[^\s,;]+",
        r"\1\2[REDACTED]",
        raw,
    )
    return raw[:limit] if limit is not None else raw


REPORT_TOKEN_NAME = "GITHUB_REPORT_TOKEN"


def report_token(st) -> str:
    """The archive token, from Streamlit Secrets or the process environment.

    Streamlit reads secrets only from ``.streamlit/secrets.toml``, so a container
    host that supplies configuration as environment variables — Render does —
    was never able to publish a readiness heartbeat at all.
    """
    try:
        configured = st.secrets.get(REPORT_TOKEN_NAME, "")
    except Exception:
        configured = ""
    return str(configured or "").strip() or str(os.environ.get(REPORT_TOKEN_NAME, "")).strip()


def report_persistence_enabled(st) -> bool:
    """Whether a report can be archived at all, decided without trying to write."""
    return bool(report_token(st))


def upload_report_to_github(st, report_name, report, latest_path=None, branch="main"):
    """Archive a generated report and maintain a latest copy in GitHub."""
    token = report_token(st)
    if not token:
        raise ReportPersistenceDisabled(
            "GITHUB_REPORT_TOKEN is not configured in Streamlit Secrets or the environment."
        )

    owner_repo = "OpenFooty-Data-Engine/football-prediction-app"
    safe_name = "".join(
        character.lower() if character.isalnum() else "_"
        for character in str(report_name)
    ).strip("_")
    if not safe_name:
        raise ValueError("A report name is required.")

    generated_at = datetime.now(timezone.utc)
    report_payload = dict(report) if isinstance(report, dict) else {"data": report}
    report_payload.setdefault("generated_at_utc", generated_at.isoformat())
    report_payload.setdefault("report_name", safe_name)
    serialized = json.dumps(
        report_payload, ensure_ascii=False, indent=2, default=str
    ).encode("utf-8")
    content_hash = hashlib.sha256(serialized).hexdigest()
    archive_path = (
        f"reports/{safe_name}/archive/"
        f"{generated_at.strftime('%Y%m%dT%H%M%S%fZ')}.json"
    )
    latest_path = latest_path or f"reports/{safe_name}/latest.json"

    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    commit_sha = _commit_files(
        owner_repo,
        headers,
        branch,
        [(archive_path, serialized), (latest_path, serialized)],
        f"Archive {safe_name} report",
    )

    # Best effort: a retention failure must not undo a completed upload.
    if should_prune(safe_name):
        try:
            prune_report_archives(owner_repo, headers, safe_name)
        except Exception:
            pass
    return {
        "archive_path": archive_path,
        "archive_url": _blob_url(owner_repo, branch, archive_path),
        "latest_path": latest_path,
        "latest_url": _blob_url(owner_repo, branch, latest_path),
        "content_sha256": content_hash,
        "commit_sha": commit_sha,
    }


def upload_fixture_diagnostic_to_github(st, report):
    """Keep the existing fixture-diagnostic path while archiving each run."""
    return upload_report_to_github(
        st,
        "fixture_history",
        report,
        latest_path="reports/fixture_history_diagnostics/latest.json",
    )


def upload_report_once(st, report_name, report):
    """Avoid creating duplicate archive commits during ordinary Streamlit reruns."""
    payload = dict(report) if isinstance(report, dict) else {"data": report}
    fingerprint = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    ).hexdigest()
    uploaded = st.session_state.setdefault("_github_report_fingerprints", {})
    if uploaded.get(report_name) == fingerprint:
        return None
    result = upload_report_to_github(st, report_name, payload)
    uploaded[report_name] = fingerprint
    return result


def upload_reports_once_parallel(st, report_items):
    """Upload independent reports while preserving rerun deduplication."""
    uploaded = st.session_state.setdefault("_github_report_fingerprints", {})
    pending = {}
    results = {}
    for report_name, report_payload in report_items.items():
        payload = dict(report_payload) if isinstance(report_payload, dict) else {"data": report_payload}
        fingerprint = hashlib.sha256(
            json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
        ).hexdigest()
        if uploaded.get(report_name) == fingerprint:
            results[report_name] = None
        else:
            pending[report_name] = (payload, fingerprint)

    if not pending:
        return results

    # GitHub's Contents API creates commits on the same branch ref. Uploading
    # separate reports concurrently can race those commits and produce HTTP 409
    # conflicts, so keep these small report writes sequential.
    for name, (payload, fingerprint) in pending.items():
        try:
            results[name] = upload_report_to_github(st, name, payload)
            uploaded[name] = fingerprint
        except Exception as exc:
            results[name] = exc
    return results
