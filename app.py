"""OpenFooty entry point: startup guard, shared chrome and the page registry.

The application is a read-only consumer of the versioned OpenFooty Neon views. It
never collects provider data, executes a model or writes to a store, and this
file holds no product content: each section is a page, and the navigation below
is the one place that decides what exists and in which order.

Navigation is declared explicitly rather than inferred from the ``pages/``
directory so every destination has a title a reader recognises, a stable URL, and
a position in a group. The existing ``/Prediction_Lab`` and ``/OpenFooty_Data``
paths are unchanged, and the dashboard still answers on ``/``.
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
    redact_secrets,
    upload_report_to_github,
)
from build_info import BUILD_TAG
from database_connection import READONLY_DATABASE_URL_ENV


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
        str(value)
        for name in SECRET_ENVIRONMENT_NAMES
        if (value := os.environ.get(name))
    )
    return values


def _redact_runtime_trace(raw_trace):
    for secret in sorted(set(_configured_secret_values()), key=len, reverse=True):
        if secret:
            raw_trace = raw_trace.replace(secret, "[REDACTED]")
    return redact_secrets(raw_trace)[-24000:]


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
    from ui_theme import inject as _inject_theme
except Exception:
    _inject_theme = None


try:
    # Imported for its side effect on the startup guard: a broken runtime import
    # must be reported here, before a page renders half of the product.
    from openfooty_neon_picker_ui import render_openfooty_neon_picker  # noqa: F401
except Exception:
    safe_trace = _redact_runtime_trace(traceback.format_exc())
    st.set_page_config(page_title="OpenFooty — startup error", layout="centered")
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


st.set_page_config(
    page_title="OpenFooty",
    layout="centered",
    # "auto" expands on a desktop and collapses on a phone. "expanded" covered the
    # whole 390-pixel viewport with the navigation, so the page opened behind it.
    initial_sidebar_state="auto",
)

if _inject_theme is not None:
    _inject_theme(st)


def navigation() -> dict:
    """The seven destinations, grouped, with stable URLs.

    ``/`` stays the dashboard, so the deployment verifier, the Render health
    check and every existing link keep working.
    """
    return {
        "Overview": [
            st.Page("pages/0_Dashboard.py", title="Dashboard", url_path="", default=True),
        ],
        "Fixtures": [
            st.Page(
                "pages/1_Upcoming_Fixtures.py",
                title="Upcoming Fixtures",
                url_path="Upcoming_Fixtures",
            ),
        ],
        "Predictions": [
            st.Page(
                "pages/2_Prediction_Lab.py",
                title="Prediction Lab",
                url_path="Prediction_Lab",
            ),
            st.Page(
                "pages/4_Prediction_History.py",
                title="Prediction History",
                url_path="Prediction_History",
            ),
            st.Page(
                "pages/5_Model_Performance.py",
                title="Model Performance",
                url_path="Model_Performance",
            ),
        ],
        "OpenFooty data": [
            st.Page(
                "pages/3_OpenFooty_Data.py",
                title="OpenFooty Data",
                url_path="OpenFooty_Data",
            ),
        ],
        "System": [
            st.Page(
                "pages/6_System_Information.py",
                title="System Information",
                url_path="System_Information",
            ),
        ],
    }


st.navigation(navigation()).run()

# A footer on every page: which build is answering this request. The deployment
# verifier reads the same tag from /app/static/build.json.
st.caption(f"Deployment build: {BUILD_TAG}")
