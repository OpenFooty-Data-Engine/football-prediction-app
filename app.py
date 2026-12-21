"""OpenFooty read-only fixture picker — production entry point.

The app renders the versioned v2 selection catalogue and the prediction-action
gate. It does not collect provider data, execute a model or write to a store.
"""
from __future__ import annotations

import base64
import json
import logging
import re
import traceback
from datetime import datetime, timezone

import requests
import streamlit as st

from report_retention import prune_report_archives


def _redact_runtime_trace(raw_trace):
    try:
        secret_values = []
        for key in st.secrets:
            value = st.secrets.get(key)
            if isinstance(value, (str, int, float)) and str(value):
                secret_values.append(str(value))
        for secret in sorted(set(secret_values), key=len, reverse=True):
            raw_trace = raw_trace.replace(secret, "[REDACTED]")
    except Exception:
        pass
    raw_trace = re.sub(r"(?i)(Bearer\s+)[A-Za-z0-9._~+/=-]+", r"\1[REDACTED]", raw_trace)
    raw_trace = re.sub(r"(postgres(?:ql)?://[^:/\s]+:)[^@/\s]+@", r"\1[REDACTED]@", raw_trace)
    raw_trace = re.sub(r"(?i)(api[_-]?key|token|password|secret)(\s*[=:]\s*)[^\s,;]+", r"\1\2[REDACTED]", raw_trace)
    return raw_trace[-24000:]


def _upload_startup_failure(trace_text, event_name="streamlit_application_error"):
    token = st.secrets.get("GITHUB_REPORT_TOKEN", "")
    if not token:
        raise RuntimeError("GITHUB_REPORT_TOKEN is not configured.")
    generated = datetime.now(timezone.utc)
    payload = {
        "report_name": "streamlit_runtime_logs",
        "generated_at_utc": generated.isoformat(),
        "event": event_name,
        "traceback": trace_text,
        "sensitive_data_policy": "Secrets and credential patterns are redacted; no prediction ledger or user data is included.",
    }
    encoded = base64.b64encode(json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")).decode("ascii")
    owner_repo = "OpenFooty-Data-Engine/football-prediction-app"
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    def put(path, message, existing_sha=None):
        body = {"message": message, "content": encoded}
        if existing_sha:
            body["sha"] = existing_sha
        response = requests.put(
            f"https://api.github.com/repos/{owner_repo}/contents/{path}",
            headers=headers, json=body, timeout=25,
        )
        if response.status_code not in (200, 201):
            raise RuntimeError(f"GitHub log upload failed (HTTP {response.status_code}).")
        return response.json().get("content", {}).get("html_url")

    stamp = generated.strftime("%Y%m%dT%H%M%S%fZ")
    archive = f"reports/streamlit_runtime_logs/archive/{stamp}.json"
    latest = "reports/streamlit_runtime_logs/latest.json"
    put(archive, "Archive redacted Streamlit startup failure log")
    current = requests.get(
        f"https://api.github.com/repos/{owner_repo}/contents/{latest}",
        headers=headers, timeout=20,
    )
    if current.status_code not in (200, 404):
        raise RuntimeError(f"GitHub latest-log lookup failed (HTTP {current.status_code}).")
    existing_sha = current.json().get("sha") if current.status_code == 200 else None
    latest_url = put(latest, "Update latest redacted Streamlit startup failure log", existing_sha)
    try:
        prune_report_archives(owner_repo, headers, "streamlit_runtime_logs")
    except Exception:
        pass
    return latest_url, f"https://github.com/{owner_repo}/tree/main/reports/streamlit_runtime_logs/archive"


try:
    from readiness_artifact import record_readiness
except Exception:
    def record_readiness(*args, **kwargs):
        """Telemetry is optional: a broken heartbeat must not break the app."""
        return {}


try:
    from openfooty_neon_picker_ui import render_openfooty_neon_picker
except Exception:
    safe_trace = _redact_runtime_trace(traceback.format_exc())
    st.set_page_config(page_title="Football Prediction Lab — Startup error", page_icon="⚠️", layout="wide")
    st.error("The application could not load. A redacted startup traceback is shown below.")
    st.code(safe_trace)
    try:
        latest_log_url, archive_logs_url = _upload_startup_failure(safe_trace)
        st.success("The redacted startup log was uploaded to GitHub.")
        st.markdown(f"[Open latest runtime log]({latest_log_url})")
        st.markdown(f"[Browse archived runtime logs]({archive_logs_url})")
    except Exception as upload_error:
        st.warning(f"Automatic GitHub log upload failed: {upload_error}")
    try:
        record_readiness(st, status="startup_error", traceback_redacted=safe_trace)
    except Exception:
        pass
    st.stop()


# Streamlit records uncaught script exceptions through its logger. Forward only
# error-level exception records; the traceback is redacted before leaving the app.
class _GitHubRuntimeLogHandler(logging.Handler):
    def emit(self, record):
        if record.levelno < logging.ERROR:
            return
        if not (record.exc_info or "scriptrunner" in record.name.lower()):
            return
        try:
            details = f"Logger: {record.name}\nMessage: {record.getMessage()}\n"
            if record.exc_info:
                details += "".join(traceback.format_exception(*record.exc_info))
            safe_details = _redact_runtime_trace(details)
            _upload_startup_failure(safe_details, "streamlit_runtime_exception")
        except Exception as upload_error:
            try:
                st.session_state["github_runtime_log_upload_error"] = str(upload_error)
            except Exception:
                pass


_runtime_logger = logging.getLogger("streamlit")
if not any(getattr(handler, "_football_github_runtime_handler", False) for handler in _runtime_logger.handlers):
    _runtime_handler = _GitHubRuntimeLogHandler()
    _runtime_handler._football_github_runtime_handler = True
    _runtime_logger.addHandler(_runtime_handler)

def _catalogue_status() -> str:
    try:
        configured = bool(
            str(st.secrets.get("OPENFOOTY_APP_READONLY_DATABASE_URL", "") or "").strip()
        )
    except Exception:
        configured = False
    if not configured:
        return "Data source: Neon read-only URL not configured — the picker is disabled."
    fixtures = st.session_state.get("openfooty_neon_fixtures")
    if not isinstance(fixtures, list):
        return "Data source: Neon prediction views ready — refresh to load fixtures."
    return f"Data source: Neon prediction views — {len(fixtures)} fixture(s) loaded."


st.set_page_config(page_title="Football Prediction Lab", page_icon="⚽", layout="wide")
st.title("⚽ Football Prediction Lab")
st.caption("Deployment build: openfooty-neon-picker 2026-12-21")
st.caption(_catalogue_status())
st.page_link(
    "pages/2_Prediction_Lab.py",
    label="Prediction Lab: forecasts, stage history and measured performance",
    icon="📊",
)
st.page_link(
    "pages/3_OpenFooty_Data.py",
    label="OpenFooty Data: Neon fixtures and evidence",
    icon="🗄️",
)
with st.expander("What this app shows", expanded=False):
    st.markdown(
        "- **Fixtures**: the read-only Neon prediction views below. Filter by "
        "competition, team or period. Readiness is shown per fixture; prediction "
        "execution remains blocked until the approved model inputs are present.\n"
        "- **OpenFooty Data**: read-only fixture, result, team/player statistics, "
        "availability and tactical evidence from Neon prediction views.\n"
        "- **Prediction Lab**: the forecast for a stored fixture, its immutable early / "
        "updated / final stages, the change between stages, and the measured accuracy, "
        "Brier score and log loss of each probability mapping.\n"
        "- **Nothing here writes**: no provider collection, model execution or "
        "prediction-ledger write happens in this app."
    )
if "github_runtime_log_upload_error" in st.session_state:
    st.warning(
        "Automatic GitHub runtime-log upload failed: "
        + str(st.session_state.pop("github_runtime_log_upload_error"))
    )
if "github_readiness_upload_error" in st.session_state:
    st.warning(
        "Readiness heartbeat upload failed: "
        + str(st.session_state.pop("github_readiness_upload_error"))
    )

render_openfooty_neon_picker(st)

try:
    record_readiness(st)
except Exception:
    pass
