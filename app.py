"""OpenFooty read-only fixture picker — production entry point.

The app renders the versioned v2 selection catalogue and the prediction-action
gate. It does not collect provider data, execute a model or write to a store.
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import traceback
from collections.abc import Mapping

import streamlit as st

from app_report_persistence import (
    ReportPersistenceDisabled,
    report_persistence_enabled,
    upload_report_to_github,
)
from build_info import BUILD_TAG, write_build_identity
from database_connection import READONLY_DATABASE_URL_ENV, readonly_database_url


def _secret_values(node, found=None):
    """Every leaf secret, including values nested in a TOML section."""
    found = [] if found is None else found
    if isinstance(node, Mapping):
        for value in node.values():
            _secret_values(value, found)
    elif isinstance(node, (list, tuple, set)):
        for value in node:
            _secret_values(value, found)
    elif isinstance(node, (str, int, float)) and not isinstance(node, bool):
        text = str(node)
        if text:
            found.append(text)
    return found


SECRET_ENVIRONMENT_NAMES = (
    "GITHUB_REPORT_TOKEN",
    READONLY_DATABASE_URL_ENV,
    "OPENFOOTY_PREDICTION_DATABASE_URL",
    "DATABASE_URL",
)


def _configured_secret_values():
    """Secret values from st.secrets and from the host's environment.

    A container host supplies configuration as environment variables, which
    st.secrets never sees, so redacting only what st.secrets holds would leave
    the deployed values unredacted in a captured startup trace.
    """
    try:
        values = _secret_values(st.secrets)
    except Exception:
        values = []
    values.extend(
        str(value) for name in SECRET_ENVIRONMENT_NAMES if (value := os.environ.get(name))
    )
    return values


def _redact_runtime_trace(raw_trace):
    for secret in sorted(set(_configured_secret_values()), key=len, reverse=True):
        if secret:
            raw_trace = raw_trace.replace(secret, "[REDACTED]")
    raw_trace = re.sub(r"(?i)(Bearer\s+)[A-Za-z0-9._~+/=-]+", r"\1[REDACTED]", raw_trace)
    raw_trace = re.sub(r"(postgres(?:ql)?://[^:/\s]+:)[^@/\s]+@", r"\1[REDACTED]@", raw_trace)
    raw_trace = re.sub(r"(?i)(api[_-]?key|token|password|secret)(\s*[=:]\s*)[^\s,;]+", r"\1\2[REDACTED]", raw_trace)
    return raw_trace[-24000:]


def _upload_startup_failure(trace_text, event_name="streamlit_application_error"):
    result = upload_report_to_github(
        st,
        "streamlit_runtime_logs",
        {
            "event": event_name,
            "traceback": trace_text,
            "sensitive_data_policy": (
                "Secrets and credential patterns are redacted; no prediction ledger "
                "or user data is included."
            ),
        },
    )
    return (
        result["latest_url"],
        "https://github.com/OpenFooty-Data-Engine/football-prediction-app"
        "/tree/main/reports/streamlit_runtime_logs/archive",
    )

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
    except ReportPersistenceDisabled:
        st.info(
            "Automatic GitHub log upload is switched off: GITHUB_REPORT_TOKEN is not "
            "configured. Copy the traceback above instead."
        )
    except Exception as upload_error:
        st.warning(f"Automatic GitHub log upload failed: {upload_error}")
    else:
        st.success("The redacted startup log was uploaded to GitHub.")
        st.markdown(f"[Open latest runtime log]({latest_log_url})")
        st.markdown(f"[Browse archived runtime logs]({archive_logs_url})")
    try:
        record_readiness(st, status="startup_error", traceback_redacted=safe_trace)
    except Exception:
        pass
    st.stop()


# Streamlit records uncaught script exceptions through its logger. Forward only
# error-level exception records; the traceback is redacted before leaving the app.
class _GitHubRuntimeLogHandler(logging.Handler):
    """Upload error-level exceptions, once per distinct traceback, at most a few.

    Streamlit logs the same exception on every rerun, so an unguarded upload
    turned one broken widget into an unbounded stream of GitHub API writes, each
    holding the script thread for the HTTP timeout. The budget is per handler,
    i.e. per process, and a failed upload still spends its slot: retrying a
    failure the API already rejected only repeats it.
    """

    max_uploads = 5

    def __init__(self):
        super().__init__()
        self._uploaded: set[str] = set()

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
            fingerprint = hashlib.sha256(safe_details.encode("utf-8")).hexdigest()
            if fingerprint in self._uploaded or len(self._uploaded) >= self.max_uploads:
                return
            self._uploaded.add(fingerprint)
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
    """The one line a reader needs when the data source is unconfigured.

    The picker used to repeat the same condition in a second, differently worded
    message inside its expander; it now stays quiet and this text carries the fix.
    """
    configured = bool(readonly_database_url(st.secrets))
    if not configured:
        return (
            "Data source: Neon read-only URL not configured — the fixture picker is "
            f"disabled. Add {READONLY_DATABASE_URL_ENV} to Streamlit Secrets with the "
            "read-only OpenFooty app role to enable it."
        )
    return ""


def _safe_banner_text(value) -> str:
    """An upload failure for a reader: redacted, and short enough to read."""
    return _redact_runtime_trace(str(value))[:300]


st.set_page_config(page_title="Football Prediction Lab", page_icon="⚽", layout="centered")
st.title("⚽ Football Prediction Lab")
# Published for the release verifier: identity only, never configuration.
write_build_identity(os.path.dirname(os.path.abspath(__file__)))
# Build and telemetry detail is release machinery, not product information; it
# used to head the landing page.
with st.expander("Deployment status", expanded=False):
    st.caption(f"Deployment build: {BUILD_TAG}")
    # The heartbeat is optional telemetry. The deployed commit is published
    # separately at /app/static/build.json without any token, so a missing token
    # never hides which build is running.
    if not report_persistence_enabled(st):
        st.caption(
            "Render telemetry is not published: no GITHUB_REPORT_TOKEN is configured. "
            "The deployed commit and interpreter are still published at "
            "/app/static/build.json, which is what release verification reads. "
            "The app itself is unaffected."
        )
_catalogue_warning = _catalogue_status()
if _catalogue_warning:
    st.warning(_catalogue_warning)
# Both labels must fit one line at 390 pixels: a longer one is clipped by the
# navigation container, and the descriptions below already carry the detail.
st.page_link("pages/2_Prediction_Lab.py", label="Prediction Lab", icon="📊")
st.page_link("pages/3_OpenFooty_Data.py", label="OpenFooty Data", icon="🗄️")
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
        + _safe_banner_text(st.session_state.pop("github_runtime_log_upload_error"))
    )
if "github_readiness_upload_error" in st.session_state:
    st.warning(
        "Readiness heartbeat upload failed: "
        + _safe_banner_text(st.session_state.pop("github_readiness_upload_error"))
    )

st.caption(
    "Model estimates, not guarantees. If you bet, 18+ and only what you can "
    "afford to lose. A fixture with missing inputs shows no forecast rather than "
    "a guessed one."
)
render_openfooty_neon_picker(st, explain_missing_url=False)

try:
    record_readiness(st)
except Exception:
    pass
