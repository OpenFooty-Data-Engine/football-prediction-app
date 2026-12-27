"""System Information: what is configured, which build is running, what is guaranteed.

Operational detail lives here rather than on the landing page, so a reader who
wants a forecast is not handed connection settings, and an operator still has one
place to check the source, the schema and the release.
"""
from __future__ import annotations

import platform

import streamlit as st

from navigation_registry import breadcrumb_trail

from app_report_persistence import report_persistence_enabled
from build_info import BUILD_IDENTITY_FILE, BUILD_TAG, read_build_identity
from database_connection import (
    READONLY_DATABASE_URL_ENV,
    environment_prediction_database_url,
    readonly_database_url,
)
from openfooty_contract_drift import check_contract_drift, drift_display_state
from openfooty_neon_cache import cached_read, last_fetched_at
from openfooty_neon_picker_ui import CATALOGUE_LIMIT
from openfooty_neon_reader import OpenFootyNeonReadError
from prediction_lab_data import (
    DEFAULT_DYNAMIC_STATE_PATH,
    DEFAULT_MAPPING_PATH,
    DEFAULT_STAGE_STORE_PATH,
    LAB_DATABASE_URL_ENV,
    REPO_ROOT,
    PredictionLabPathError,
    connection_source,
    resolve_data_path,
)
from ui_shared import load_catalogue, refresh_button, show_refresh_feedback
from ui_theme import (
    breadcrumbs,
    definition_list,
    empty_state,
    hero,
    inject,
    note,
    render,
    section,
    status_card,
    status_card_grid,
    status_pill,
)

st.set_page_config(page_title="System Information — OpenFooty", layout="wide")
inject(st, active="system", page_key="system")

render(st, breadcrumbs(breadcrumb_trail("system")))

render(
    st,
    hero(
        "System information",
        "The build, the data sources, the schema check and the guarantees this app "
        "makes. Nothing here changes a setting: it reports one.",
        eyebrow="System",
        pills=[status_pill(f"Build {BUILD_TAG}", "info")],
    ),
)

identity = read_build_identity() or {}
lab_url_now = environment_prediction_database_url()
database_url_now = readonly_database_url(st.secrets)
reports_on = report_persistence_enabled(st)
render(
    st,
    status_card_grid(
        [
            status_card(
                "Build identity",
                str(identity.get("commit") or "not published")[:12],
                "ok" if identity else "warn",
                BUILD_TAG,
            ),
            status_card(
                "Read-only views",
                "configured" if database_url_now else "not configured",
                "ok" if database_url_now else "warn",
                "SELECT on openfooty.v_prediction_* only",
            ),
            status_card(
                "Prediction Lab store",
                "configured" if lab_url_now else "not configured",
                "ok" if lab_url_now else "warn",
                LAB_DATABASE_URL_ENV + " or a local fallback",
            ),
            status_card(
                "Runtime telemetry",
                "enabled" if reports_on else "not configured",
                "ok" if reports_on else "info",
                "readiness heartbeats and error uploads",
            ),
        ]
    ),
)

show_refresh_feedback(st)
refresh_button(
    st,
    key="system_refresh",
    rerun=True,
    help_text="Drop the cached reads and probe the data source again.",
)

section(st, "Build")
identity = read_build_identity() or {}
render(
    st,
    definition_list(
        [
            ("Build tag", BUILD_TAG),
            ("Published identity file", str(BUILD_IDENTITY_FILE)),
            ("Published commit", identity.get("commit") or "not published"),
            ("Release", identity.get("release") or "—"),
            ("Python", platform.python_version()),
        ]
    ),
)
if not identity:
    render(
        st,
        note(
            "No published build identity was found. On a deployment the entry point "
            "publishes it before Streamlit starts, which is what release verification "
            "reads.",
            "warn",
        ),
    )

section(st, "Data sources")
database_url = readonly_database_url(st.secrets)
lab_url = environment_prediction_database_url()
try:
    mapping_file = resolve_data_path(DEFAULT_MAPPING_PATH)
    store_file = resolve_data_path(DEFAULT_STAGE_STORE_PATH)
    dynamic_file = resolve_data_path(DEFAULT_DYNAMIC_STATE_PATH)
except PredictionLabPathError as error:
    st.error(str(error))
    st.stop()

lab_source = connection_source(
    ("OPENFOOTY_PREDICTION_DATABASE_URL (environment)", lab_url),
) or "not configured"
render(
    st,
    definition_list(
        [
            ("OpenFooty read-only views", "configured" if database_url else f"{READONLY_DATABASE_URL_ENV} is not set"),
            ("Prediction Lab store", lab_source),
            ("Probability mapping", str(mapping_file.relative_to(REPO_ROOT))),
            ("Stage store fallback", str(store_file.relative_to(REPO_ROOT))),
            ("Dynamic state", str(dynamic_file.relative_to(REPO_ROOT))),
            ("Runtime telemetry", "enabled" if report_persistence_enabled(st) else "not configured"),
        ]
    ),
)
st.caption(
    f"The Prediction Lab reads {LAB_DATABASE_URL_ENV}; it never reuses the read-only "
    "catalogue URL, and it never reads a container's owner DATABASE_URL from the "
    "environment."
)

section(st, "Connection and schema", "One read and one contract probe, both read-only.")
if not database_url:
    render(
        st,
        empty_state(
            "No data source is configured",
            f"Set {READONLY_DATABASE_URL_ENV} in Streamlit Secrets to check the "
            "connection and the view contract.",
        ),
    )
else:
    try:
        with st.spinner("Reading the catalogue…"):
            fixtures = load_catalogue(st, database_url, limit=CATALOGUE_LIMIT)
    except OpenFootyNeonReadError as error:
        st.error(
            f"The read-only views could not be read ({type(error).__name__}). "
            "Credentials are never displayed."
        )
        diagnostics = getattr(error, "diagnostics", None)
        if diagnostics:
            with st.expander("Technical diagnostics (safe to share)", expanded=True):
                st.json(diagnostics)
    except Exception as error:  # noqa: BLE001 - surface the class only
        st.error(f"The read-only views could not be read ({type(error).__name__}).")
    else:
        render(
            st,
            '<div class="of-fixture__meta">'
            + status_pill("Read-only views reachable", "ok")
            + status_pill(f"{len(fixtures)} fixtures", "info")
            + "</div>",
        )
        if last_fetched_at(st):
            st.caption(f"Last fetched (UTC): {last_fetched_at(st)}")

    # The probe opens its own connection with a bounded timeout, and it used to run
    # without any progress indicator after the catalogue spinner had closed.
    with st.spinner("Checking the Neon view contract…"):
        drift = cached_read(
            st,
            database_url,
            "contract_drift",
            lambda: check_contract_drift(database_url),
        )
    drift_level, drift_message = drift_display_state(drift)
    if drift_level == "pass":
        st.caption(drift_message)
    elif drift_level in {"warn", "probe_failed"}:
        st.warning(drift_message)
        st.caption(
            "A schema warning does not change the fixtures or forecasts shown in this "
            "app: the views are versioned, and an extra column is reported rather than "
            "consumed."
        )
        with st.expander("Contract probe details", expanded=False):
            st.json(drift)
    else:
        st.error(drift_message)
        with st.expander("Contract drift details", expanded=True):
            st.json(drift)

section(st, "Guarantees")
render(
    st,
    definition_list(
        [
            ("Data access", "SELECT on openfooty.v_prediction_* only"),
            ("Transactions", "read-only, bounded statement timeout"),
            ("Writes", "none: no provider collection, no model run, no ledger write"),
            ("Missing data", "shown as a dash with a reason, never imputed"),
            ("Credentials", "never rendered; error messages carry the class only"),
        ]
    ),
)
st.caption(
    "The app role inherits SELECT access to the versioned views and cannot read the "
    "canonical base tables or write to any table."
)
