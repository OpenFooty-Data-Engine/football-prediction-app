"""Help & Guide: how the product works, with accordions, an FAQ and a glossary.

Explanations here reflect what the pages and stores actually do today: the
fixture catalogue, readiness gates, the three forecast stages and the frozen
probability mappings are all described as they are implemented.
"""
from __future__ import annotations

import streamlit as st

from navigation_registry import PAGES_BY_KEY, breadcrumb_trail, href_for
from ui_theme import (
    breadcrumbs,
    chips,
    hero,
    inject,
    note,
    render,
    section,
    status_pill,
)

_NAV_LINKS = (
    ("Explore fixtures", "fixtures"),
    ("Fixture catalogues", "data"),
    ("One fixture in full", "match"),
    ("Prediction Lab", "lab"),
    ("Prediction history", "history"),
    ("Model performance", "performance"),
    ("Search everything", "search"),
    ("Settings", "settings"),
)

_FAQ = (
    (
        "Why does a fixture have no probability?",
        (
            "A forecast is only produced when the core inputs exist: an exact kick-off, "
            "enough recent league history, enough venue matches, enough rated opponents "
            "and both tactical profiles. When any of these is missing, the readiness "
            "block names the missing input instead of degrading the probability."
        ),
    ),
    (
        "Why is player availability not part of every forecast?",
        (
            "Availability needs timestamped news. Historically that evidence is sparse, "
            "so V1 forecasts run on the reduced basis the data actually supports. "
            "The app never imputes a player-availability term."
        ),
    ),
    (
        "What do the confidence bands mean?",
        (
            "Low is below 45%, Medium 45–60%, High 60% or above. They are always shown "
            "beside the evidence level (full or limited), so a confident-looking number "
            "never hides thin evidence."
        ),
    ),
    (
        "Are these probabilities betting advice?",
        (
            "No. Forecasts are model outputs over verified inputs and can be wrong. "
            "Nothing on this site is a recommendation to place a bet."
        ),
    ),
    (
        "My settings disappeared. Why?",
        (
            "Preferences are session-only because the app has no accounts. A new session "
            "starts with defaults; use bookmarked URLs to keep anything important."
        ),
    ),
    (
        "Can I report a data problem?",
        (
            "Yes — open Feedback and choose 'Incorrect data', or use the Match Centre's "
            "fixture link to keep the report on the right match."
        ),
    ),
)

_GLOSSARY = (
    ("Fixture catalogue", "The read-only list of fixtures with their verified metadata, evidence coverage and readiness."),
    ("Readiness", "Whether a fixture has the core inputs required before any forecast is produced."),
    ("Core inputs", "Exact kick-off, recent league history, venue history, rated opponents and tactical profiles."),
    ("Prediction stage", "One stored forecast for a fixture at a fixed cutoff: Early (T-7), Updated (T-2) or Final (T-0)."),
    ("Component score", "One of the seven weighted inputs (form, goals for/against, venue, schedule, availability, tactics)."),
    ("Probability mapping", "The frozen function that turns a weighted composite difference into 1X2 probabilities."),
    ("Reduced basis", "A forecast built from only the components for which verified evidence exists, with the missing ones named."),
    ("Verified result", "A settled match outcome that passed verification and is stored with its evidence reference."),
    ("Provenance", "The source, identifier and content hash attached to each piece of evidence."),
    ("Confidence band", "Low / Medium / High labels for the probability level, always paired with the evidence level."),
    ("Evidence level", "Full or limited, describing how complete the underlying evidence is."),
    ("Imputation", "Inventing a value for missing data. Prohibited: missing inputs are named, never filled in."),
    ("Stage monitor", "A read-only integrity check that detects broken or duplicated prediction stage chains."),
)


def _nav_chip_rows():
    return [
        (PAGES_BY_KEY[key].title, href_for(key))
        for key in _NAV_LINKS
        if key in PAGES_BY_KEY
    ]


st.set_page_config(page_title="Help & Guide — OpenFooty", layout="wide")
inject(st, active="help", page_key="help")

render(st, breadcrumbs(breadcrumb_trail("help")))
render(
    st,
    hero(
        "Help & Guide",
        "How to move around, read probabilities, understand stages and readiness, "
        "and check model performance — with an FAQ and a glossary.",
        eyebrow="System & Support",
        pills=[status_pill("Reference", "info")],
    ),
)

section(st, "In this guide")
render(st, chips(_nav_chip_rows()))

section(st, "Getting started")
with st.expander("First steps", expanded=True):
    st.markdown(
        "Open **Fixtures** to browse the catalogue and open any fixture's **Match "
        "Centre**. Use **Search** from the sidebar to jump straight to a page, team, "
        "competition or stored prediction. Pages open on **Explore**, **Predict**, "
        "**Evaluate**, **System & Support** and **Personal** workspaces."
    )
    st.markdown(
        f"Reach the rest of the app from the phone dock's **More** sheet; "
        f"{len(PAGES_BY_KEY)} destinations are registered today."
    )

section(st, "Navigating the application")
with st.expander("Workspaces and the dock"):
    st.markdown(
        "The sidebar groups pages by workspace: Explore (products' data surfaces), "
        "Predict (stored forecasts and history), Evaluate (measured performance), "
        "System & Support (build, help, settings, feedback, privacy) and Personal "
        "(this session's workspace and alerts). On a phone a dock holds Home, "
        "Fixtures and Prediction Lab, and the **More** sheet lists every other "
        "destination."
    )
with st.expander("Search discovery"):
    st.markdown(
        "Search reads the same registry descriptions the navigation reads, so any "
        "new destination is immediately findable. Results say what they are and "
        "where they lead before you tap."
    )
with st.expander("Breadcrumbs and URLs"):
    st.markdown(
        "Every page shows a breadcrumb trail: Home / workspace / page. URLs are "
        "stable and can be bookmarked, and the Dashboard still answers on `/`."
    )

section(st, "Finding fixtures")
with st.expander("The catalogue and filters"):
    st.markdown(
        "Fixtures can be filtered by competition, period, date, team and readiness. "
        "Active filters live in the URL so a view can be bookmarked, and cards are "
        "paginated with a 'Load more' control."
    )
with st.expander("Calendar, teams and competitions"):
    st.markdown(
        "The **Calendar** groups kick-offs by day, week or month in your chosen "
        "timezone. **Teams** builds profiles from verified results, and "
        "**Competitions** groups fixtures and coverage per season."
    )

section(st, "Understanding prediction probabilities")
with st.expander("How a probability is produced"):
    st.markdown(
        "Seven component scores are blended with the frozen V1 weights, then the "
        "composite difference is mapped to home/draw/away probabilities by a frozen "
        "per-stage mapping. Missing components are never filled in: the forecast "
        "runs on the reduced basis the evidence supports."
    )
with st.expander("Reading a probability, not a certainty"):
    st.markdown(
        "A 65% home probability is not a certainty. Confidence bands and evidence "
        "levels are shown with every forecast, and Model Performance reports "
        "calibration and Brier scores rather than a single accuracy number."
    )

section(st, "Understanding prediction stages")
with st.expander("Early, Updated, Final"):
    st.markdown(
        "A fixture can carry several stored forecast stages: Early at T-7, Updated "
        "at T-2 and Final at T-0 after the team sheet. Each stage is immutable and "
        "has its own probability mapping, so a T-7 forecast is never calibrated with "
        "information that only exists at T-0."
    )
with st.expander("Stage integrity"):
    st.markdown(
        "Stage records are stored immutably with hashes, and a read-only monitor "
        "checks the chain for gaps, duplicated evidence and broken links. "
        "Prediction History shows the timeline for every fixture."
    )

section(st, "Understanding readiness")
with st.expander("Why a fixture is or is not ready"):
    st.markdown(
        "Readiness is a gate, not a style: a fixture is only ready when it has an "
        "exact kick-off, enough recent league history, enough venue matches, enough "
        "rated opponents and both tactical profiles. The readiness block names the "
        "missing input when a forecast cannot be produced."
    )

section(st, "Understanding model performance")
with st.expander("How forecasts are measured"):
    st.markdown(
        "Model Performance reports Brier score, log loss and accuracy beside "
        "calibration, competition splits and sample sizes, and shows error patterns. "
        "It evaluates stored forecasts against verified results on a chronological "
        "basis rather than a single headline number."
    )

section(st, "Understanding evidence and data coverage")
with st.expander("Provenance and verification"):
    st.markdown(
        "Every figure comes from the versioned OpenFooty views and carries a "
        "verified result, evidence reference and content hash. Coverage is reported "
        "as data states (full, partial, missing, unknown); nothing is imputed."
    )

section(st, "FAQ")
for question, answer in _FAQ:
    with st.expander(question, expanded=False):
        st.markdown(answer)

section(st, "Glossary")
glossary_filter = st.text_input(
    "Filter glossary",
    key="help_glossary_filter",
    label_visibility="collapsed",
    placeholder="Type a term to filter…",
)
needle = str(glossary_filter or "").strip().casefold()
terms = [
    (term, definition)
    for term, definition in _GLOSSARY
    if not needle or needle in term.casefold() or needle in definition.casefold()
]
if terms:
    for term, definition in terms:
        st.markdown(f"**{term}** — {definition}")
else:
    render(
        st,
        note(
            f"No glossary terms matched {glossary_filter!r}. Try a broader term.",
            "warn",
        ),
    )

st.caption(
    "For operational detail — build, data sources, schema check and guarantees — "
    "open System Information."
)
