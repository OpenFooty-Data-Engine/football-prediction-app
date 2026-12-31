"""Feedback & Support: bug, feature, data and general reports.

Reports are archived through the same repository-report path the runtime error
uploader uses. Nothing leaves the app without first being redacted for secret
patterns, and a submission is only reported as successful when the archive write
actually succeeded.
"""
from __future__ import annotations

import streamlit as st

from app_report_persistence import (
    ReportPersistenceDisabled,
    report_persistence_enabled,
    upload_report_once,
)
from build_info import BUILD_TAG
from navigation_registry import PAGES_BY_KEY, breadcrumb_trail
from ui_shared import (
    FEEDBACK_CATEGORIES,
    MAX_FEEDBACK_CONTACT,
    MAX_FEEDBACK_FIXTURE_REF,
    MAX_FEEDBACK_MESSAGE,
    MIN_FEEDBACK_MESSAGE,
    validate_feedback,
)
from ui_theme import (
    breadcrumbs,
    hero,
    inject,
    note,
    render,
    section,
    status_pill,
)

_PAGE_NAMES = ["(no specific page)"] + [page.title for page in PAGES_BY_KEY.values()]


st.set_page_config(page_title="Feedback — OpenFooty", layout="wide")
inject(st, active="feedback", page_key="feedback")

render(st, breadcrumbs(breadcrumb_trail("feedback")))
render(
    st,
    hero(
        "Feedback & Support",
        "Report a bug, ask for a feature, flag incorrect data or send general "
        "feedback. Reports are validated, length-limited and secret-redacted before "
        "they are archived.",
        eyebrow="System & Support",
        pills=[status_pill("Validated", "info")],
    ),
)

section(st, "How reporting works")
render(
    st,
    note(
        "When the deployment is configured with a report token, your report is "
        "archived as a JSON file in the project reports directory and a 'latest' "
        "copy is kept. If reporting is not configured, nothing is claimed to have "
        "been sent: this page shows you what to do instead.",
    ),
)

with st.form("feedback_form", clear_on_submit=True):
    category = st.selectbox("Category", FEEDBACK_CATEGORIES, key="feedback_category")
    page_name = st.selectbox(
        "Related page (optional)",
        _PAGE_NAMES,
        key="feedback_page",
    )
    fixture_ref = st.text_input(
        "Fixture reference (optional, e.g. a fixture id from the Match Centre URL)",
        key="feedback_fixture",
        max_chars=MAX_FEEDBACK_FIXTURE_REF,
    )
    message = st.text_area(
        "Your message",
        key="feedback_message",
        height=180,
        help=f"At least {MIN_FEEDBACK_MESSAGE} characters, at most {MAX_FEEDBACK_MESSAGE}.",
    )
    contact = st.text_input(
        "Contact (optional, e.g. an email or handle)",
        key="feedback_contact",
        max_chars=MAX_FEEDBACK_CONTACT,
    )
    submitted = st.form_submit_button("Submit feedback")

if submitted:
    errors, payload = validate_feedback(
        category,
        message,
        page_name=page_name,
        fixture_ref=fixture_ref,
        contact=contact,
    )
    if errors:
        for error in errors:
            st.error(error)
    elif not report_persistence_enabled(st):
        st.info(
            "Reporting is not configured on this deployment, so nothing was sent. "
            "You can paste your message directly into the repository's issue "
            "tracker or contact the maintainers manually."
        )
        st.code(payload["message"], language=None)
    else:
        try:
            result = upload_report_once(st, "user_feedback", payload)
        except ReportPersistenceDisabled:
            st.info(
                "Reporting configuration became unavailable, so nothing was sent. "
                "Your message is shown below to copy instead."
            )
            st.code(payload["message"], language=None)
        except Exception as error:  # noqa: BLE001 - class only, no internals
            st.error(
                f"The report could not be archived ({type(error).__name__}). "
                "Nothing was sent; please try again later."
            )
        else:
            if result:
                st.success("Your feedback was archived successfully.")
                st.caption("Open the archived report to see your submission as stored.")
                if result.get("latest_url"):
                    st.markdown(f"[Open archived report]({result['latest_url']})")
            else:
                st.info(
                    "This exact report was already archived during this session, "
                    "so nothing new was written."
                )

section(st, "What never goes into a report")
st.markdown(
    "Reports must not include private prediction records, database credentials, "
    "tokens or any secret values. Messages are checked against secret patterns "
    "before archiving, but the best safeguard is not to paste them in the first "
    "place."
)
st.caption(
    f"Reports include the build tag ({BUILD_TAG}) so a maintainer can match a "
    "problem to the deployed version."
)
