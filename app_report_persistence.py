"""GitHub report persistence helpers used by the Streamlit application."""
from __future__ import annotations

import base64
import hashlib
import json
import time
from datetime import datetime, timezone

import requests

from report_retention import PRUNED_REPORTS, prune_report_archives


class ReportPersistenceDisabled(RuntimeError):
    """The optional archive token is absent, so archiving is switched off.

    This is a configuration state, not a failure: callers skip quietly instead of
    reporting a problem the reader cannot act on.
    """


def ledger_signature(records):
    return json.dumps(records, sort_keys=True, ensure_ascii=False, default=str)


def upload_report_to_github(st, report_name, report, latest_path=None):
    """Archive a generated report and maintain a latest copy in GitHub."""
    token = st.secrets.get("GITHUB_REPORT_TOKEN", "")
    if not token:
        raise ReportPersistenceDisabled(
            "GITHUB_REPORT_TOKEN is not configured in Streamlit Secrets."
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

    def _put_file(path, message, existing_sha=None):
        api_url = f"https://api.github.com/repos/{owner_repo}/contents/{path}"
        content = base64.b64encode(serialized).decode("ascii")
        current_sha = existing_sha
        for attempt in range(3):
            payload = {"message": message, "content": content}
            if current_sha:
                payload["sha"] = current_sha
            saved = requests.put(api_url, headers=headers, json=payload, timeout=30)
            if saved.status_code in (200, 201):
                result = saved.json()
                return {
                    "path": path,
                    "html_url": result.get("content", {}).get("html_url"),
                    "commit_sha": result.get("commit", {}).get("sha"),
                }
            if saved.status_code == 409 and attempt < 2:
                # Another report may have advanced the same branch between
                # our GET and PUT. Refresh this path's blob SHA and retry.
                current = requests.get(api_url, headers=headers, timeout=20)
                if current.status_code not in (200, 404):
                    raise RuntimeError(
                        f"GitHub report conflict refresh failed for {path} (HTTP {current.status_code})."
                    )
                current_sha = current.json().get("sha") if current.status_code == 200 else None
                time.sleep(0.25 * (attempt + 1))
                continue
            raise RuntimeError(
                f"GitHub report upload failed for {path} (HTTP {saved.status_code})."
            )

    # The timestamped archive is immutable; the latest copy is replaced on each run.
    archived = _put_file(archive_path, f"Archive {safe_name} report")
    latest_url = f"https://api.github.com/repos/{owner_repo}/contents/{latest_path}"
    current = requests.get(latest_url, headers=headers, timeout=20)
    if current.status_code not in (200, 404):
        raise RuntimeError(
            f"GitHub report lookup failed for {latest_path} (HTTP {current.status_code})."
        )
    latest_sha = current.json().get("sha") if current.status_code == 200 else None
    latest = _put_file(
        latest_path,
        f"Update latest {safe_name} report",
        existing_sha=latest_sha,
    )
    if safe_name in PRUNED_REPORTS:
        try:
            prune_report_archives(owner_repo, headers, safe_name)
        except Exception:
            pass
    return {
        "archive_path": archived["path"],
        "archive_url": archived["html_url"],
        "latest_path": latest["path"],
        "latest_url": latest["html_url"],
        "content_sha256": content_hash,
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
