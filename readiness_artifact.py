"""Operational readiness heartbeat written by the Streamlit app.

The app writes a small JSON artifact to GitHub after a successful render and on
the startup-error path, so the scheduled deployment probe can tell a running
app from a merely reachable one. Only operational telemetry is written: no
football data, no prediction records, no secrets.
"""
from __future__ import annotations

import base64
import json
import os
import platform
import time
from datetime import datetime, timezone
from typing import Any

import requests

from app_report_persistence import ReportPersistenceDisabled, upload_report_once
from build_info import BUILD_TAG, build_identity

try:  # pragma: no cover - absent on non-Unix
    import resource as _resource
except ImportError:  # pragma: no cover
    _resource = None

REPORT_NAME = "deployment_readiness"
SCHEMA_VERSION = 1
DEFAULT_BUCKET_SECONDS = 1800
STATUS_READY = "ready"
STATUS_STARTUP_ERROR = "startup_error"
OWNER_REPO = "OpenFooty-Data-Engine/football-prediction-app"
LATEST_PATH = f"reports/{REPORT_NAME}/latest.json"

_PROCESS_STARTED = time.monotonic()
_BUCKET_SESSION_KEY = "_readiness_bucket"


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _read_vm_rss_mb() -> float | None:
    try:
        with open("/proc/self/status", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("VmRSS:"):
                    return round(int(line.split()[1]) / 1024.0, 2)
    except (OSError, ValueError, IndexError):
        return None
    return None


def _streamlit_version() -> str | None:
    try:
        import streamlit

        return str(getattr(streamlit, "__version__", "")) or None
    except Exception:
        return None


def collect_resource_metrics() -> dict[str, Any]:
    """Return process metrics from the standard library; never raise."""
    usage = _resource.getrusage(_resource.RUSAGE_SELF) if _resource else None
    max_rss_mb = round(usage.ru_maxrss / 1024.0, 2) if usage else None
    rss_mb = _read_vm_rss_mb()
    return {
        "rss_mb": rss_mb if rss_mb is not None else max_rss_mb,
        "max_rss_mb": max_rss_mb,
        "cpu_user_seconds": round(usage.ru_utime, 3) if usage else None,
        "cpu_system_seconds": round(usage.ru_stime, 3) if usage else None,
        "uptime_seconds": round(time.monotonic() - _PROCESS_STARTED, 1),
        "pid": os.getpid(),
        "python_version": platform.python_version(),
        "streamlit_version": _streamlit_version(),
        "platform": platform.platform(terse=True),
    }


def bucket_moment(moment: datetime, bucket_seconds: int) -> datetime:
    """Floor a timestamp to a bucket so repeated renders share one payload."""
    bucket = max(1, int(bucket_seconds))
    epoch = int(moment.timestamp())
    return datetime.fromtimestamp(epoch - epoch % bucket, tz=timezone.utc)


def build_readiness_payload(
    *,
    status: str,
    generated_at: datetime | None = None,
    traceback_redacted: str | None = None,
    resource_metrics: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if status not in (STATUS_READY, STATUS_STARTUP_ERROR):
        raise ValueError(f"Unsupported readiness status: {status!r}")
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "report_name": REPORT_NAME,
        "status": status,
        "generated_at_utc": _iso(generated_at or datetime.now(timezone.utc)),
        "build_tag": BUILD_TAG,
        "build": build_identity(),
        "resource_metrics": (
            resource_metrics if resource_metrics is not None else collect_resource_metrics()
        ),
    }
    if traceback_redacted:
        payload["traceback_redacted"] = traceback_redacted
    return payload


def _latest_artifact_is_fresh(st, bucket_seconds: int) -> bool:
    """One GET per session: skip a write when the published heartbeat is recent."""
    if st.session_state.get("_readiness_freshness_checked") is True:
        return False
    st.session_state["_readiness_freshness_checked"] = True
    try:
        token = st.secrets.get("GITHUB_REPORT_TOKEN", "")
    except Exception:
        token = ""
    if not token:
        return False
    try:
        response = requests.get(
            f"https://api.github.com/repos/{OWNER_REPO}/contents/{LATEST_PATH}",
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            timeout=10,
        )
        if response.status_code != 200:
            return False
        published = json.loads(base64.b64decode(response.json()["content"]).decode("utf-8"))
        stamp = str(published.get("generated_at_utc") or "")
        moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        if moment.tzinfo is None:
            return False
        return (datetime.now(timezone.utc) - moment).total_seconds() < max(1, int(bucket_seconds))
    except Exception:
        return False


def record_readiness(
    st,
    *,
    status: str = STATUS_READY,
    bucket_seconds: int = DEFAULT_BUCKET_SECONDS,
    traceback_redacted: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Write the heartbeat; a telemetry failure must never break the render."""
    current = now or datetime.now(timezone.utc)
    bucket_key = None
    if status == STATUS_READY:
        generated_at = bucket_moment(current, bucket_seconds)
        bucket_key = _iso(generated_at)
        # At most one attempt per bucket per session, whether that attempt wrote
        # or was skipped because the published heartbeat was already fresh.
        if st.session_state.get(_BUCKET_SESSION_KEY) == bucket_key:
            return {}
        if _latest_artifact_is_fresh(st, bucket_seconds):
            st.session_state[_BUCKET_SESSION_KEY] = bucket_key
            return {}
    else:
        # An error marker must always be the newest artifact for this app.
        generated_at = current
    payload = build_readiness_payload(
        status=status,
        generated_at=generated_at,
        traceback_redacted=traceback_redacted,
    )
    try:
        upload_report_once(st, REPORT_NAME, payload)
        if bucket_key is not None:
            st.session_state[_BUCKET_SESSION_KEY] = bucket_key
    except ReportPersistenceDisabled:
        return payload
    except Exception as error:
        try:
            st.session_state["github_readiness_upload_error"] = (
                f"{type(error).__name__}: {error}"
            )
        except Exception:
            pass
    return payload
