"""Privacy & Data Policy: what the app reads, stores and reports.

Written from the application's actual behaviour: the read-only views it consumes,
the session-only preferences, the separate prediction-stage store, the database
access separation and the redacted diagnostic reports. No broader guarantee is
made than what the code does.
"""
from __future__ import annotations

import streamlit as st

from app_report_persistence import report_persistence_enabled
from navigation_registry import breadcrumb_trail
from ui_theme import (
    breadcrumbs,
    definition_list,
    hero,
    inject,
    note,
    render,
    section,
    status_pill,
)

st.set_page_config(page_title="Privacy — OpenFooty", layout="wide")
inject(st, active="privacy", page_key="privacy")

render(st, breadcrumbs(breadcrumb_trail("privacy")))
render(
    st,
    hero(
        "Privacy & Data Policy",
        "A plain account of what this application reads, what it keeps, what it "
        "reports and who can read it — described from the way the app is built.",
        eyebrow="System & Support",
        pills=[status_pill("Read-only", "info")],
    ),
)

section(st, "Data read by the application")
render(
    st,
    note(
        "OpenFooty is a read-only consumer. It reads the versioned OpenFooty "
        "views (fixtures, verified results, team statistics, coverage and stored "
        "prediction stages) and writes nothing to the canonical data store.",
    ),
)
render(
    st,
    definition_list(
        [
            ("Fixture catalogue", "Metadata, teams, kick-offs and readiness state."),
            ("Verified results", "Settled outcomes that passed verification."),
            ("Statistics and tactics", "Team statistics, availability and tactical evidence."),
            ("Prediction stages", "Stored forecasts and their evidence references."),
        ]
    ),
)

section(st, "Session-based preferences")
st.markdown(
    "Appearance (Stadium Night / Daylight), time zone, default landing page, "
    "favourite teams and competitions, recently viewed items, recently visited "
    "destinations and saved views are all stored in the browser session state "
    "only. The app has no accounts, so preferences are never written to a "
    "database and do not survive a new session."
)

section(st, "Prediction-stage storage")
st.markdown(
    "Stored forecast stages live in the separate Prediction Lab store, which is "
    "written by the pipeline and read by the application. Stage records are "
    "immutable and carry an evidence reference and hash; integrity monitors "
    "check the stored chains. The app itself never creates or modifies a stage."
)

section(st, "Database access separation")
st.markdown(
    "The application uses a dedicated read-only connection for the OpenFooty "
    "views and a separate Prediction Lab connection for the stage store. The app "
    "never reuses a container's owner connection string and never exposes "
    "connection credentials in its pages."
)

section(st, "Diagnostic reporting")
reports_enabled = report_persistence_enabled(st)
st.markdown(
    "When the deployment has diagnostic reporting configured, two kinds of "
    "information can be archived to the project reports directory: error-level "
    "startup/runtime traces (with secret values redacted) and user-submitted "
    "feedback reports (validated, length-limited and secret-redacted). Nothing "
    "user-identifying is collected automatically."
)
render(
    st,
    status_pill(
        "Diagnostic reporting currently enabled" if reports_enabled else "Diagnostic reporting not configured",
        "ok" if reports_enabled else "info",
    ),
)

section(st, "Security practices")
render(
    st,
    definition_list(
        [
            ("Writes", "None: no provider collection, no model run, no ledger write from the app."),
            ("Credentials", "Never rendered; redacted from traces before upload; error messages carry the error class only."),
            ("Missing data", "Shown as a state with a reason; never imputed."),
            ("Content", "User-entered content is escaped and validated before display."),
        ]
    ),
)

section(st, "Data retention and deletion")
st.markdown(
    "Session preferences exist for the lifetime of the browser session and are "
    "gone when it ends; a Reset control clears them immediately. Archived reports "
    "are retained in the repository and pruned by the retention policy, which "
    "keeps the most recent copies. There is no user account system and therefore "
    "no user account data to delete."
)

section(st, "Boundary of this policy")
render(
    st,
    note(
        "This page describes what the application does. It is not a legal or "
        "regulatory privacy statement, and it makes no guarantee about data "
        "handling beyond the behaviour described here and in System Information.",
    ),
)
