"""About OpenFooty: what the product is, the model, the evidence philosophy.

The content here is grounded in the repository: the frozen V1 weights and the
tactical subweights come from the model decision register, the build identity
comes from ``build_info``, and the evidence rules are the ones the pages and
store actually enforce. Nothing here is a marketing claim.
"""
from __future__ import annotations

import platform

import streamlit as st

from build_info import BUILD_TAG, read_build_identity
from navigation_registry import breadcrumb_trail
from ui_theme import (
    breadcrumbs,
    chips,
    definition_list,
    hero,
    inject,
    note,
    render,
    section,
    status_pill,
)

COMPONENT_WEIGHTS = (
    ("Recent form", "20%", "Latest five league matches at 60%, the preceding five at 40%."),
    ("Goals scored", "10%", "How many goals a team has been scoring."),
    ("Goals conceded", "10%", "How many goals a team has been conceding."),
    ("Home / away performance", "10%", "Venue-specific points rate over the recent window."),
    ("Strength of schedule", "15%", "Average points per game of the opponents faced."),
    ("Player availability", "5%", "Timed news about who is missing (not imputed)."),
    ("Tactical analysis", "30%", "Rule-scored compatibility between the two sides."),
)

TACTICAL_SUBWEIGHTS = (
    ("Playing style", "6%"),
    ("Defensive structure", "7%"),
    ("Attacking approach", "7%"),
    ("Tactical compatibility", "10%"),
)



st.set_page_config(page_title="About — OpenFooty", layout="wide")
inject(st, active="about", page_key="about")

render(st, breadcrumbs(breadcrumb_trail("about")))
render(
    st,
    hero(
        "About OpenFooty",
        "An open, read-only window onto verified football data and the staged "
        "forecasts built from it. No provider collection, no hidden writes, no "
        "invented numbers.",
        eyebrow="About",
        pills=[status_pill("Read-only", "info")],
    ),
)

section(st, "What OpenFooty is")
render(
    st,
    note(
        "OpenFooty is a read-only consumer of versioned OpenFooty data views. It "
        "never collects provider data, never writes to a store and never executes a "
        "model: the prediction stages shown in the app are built by verified "
        "evidence pipelines and read here as-is.",
    ),
)
render(
    st,
    chips(
        [
            ("Explore fixtures", "/Upcoming_Fixtures"),
            ("Prediction Lab", "/Prediction_Lab"),
            ("System information", "/System_Information"),
        ]
    ),
)

section(st, "Mission and purpose")
st.markdown(
    "The purpose of the product is to make a football analytics pipeline inspectable: "
    "what a fixture's data says, whether that data is complete, when each forecast "
    "stage was computed, what each readiness gate saw and how forecasts have behaved. "
    "The governing rules are that missing data is shown as missing — never silently "
    "filled in — and that a forecast is only produced when enough verified, "
    "pre-kickoff information exists."
)

section(st, "The seven-component model")
st.markdown(
    "A prediction is a weighted blend of seven component scores, frozen for the V1 "
    "model. The weights are documented in the model decision register and are not "
    "changed by this application."
)
render(
    st,
    definition_list(
        [(name, f"{weight} — {detail}") for name, weight, detail in COMPONENT_WEIGHTS]
    ),
)

section(st, "Tactical breakdown")
st.markdown(
    "The tactical component carries 30% of the model and is itself a weighted mix of "
    "four documented sub-scores."
)
render(
    st,
    definition_list([(name, weight) for name, weight in TACTICAL_SUBWEIGHTS]),
)
render(
    st,
    note(
        "Forecast stages use separate, frozen probability mappings. A T-7 forecast is "
        "never calibrated with information that only exists at T-0.",
    ),
)

section(st, "Evidence and verification philosophy")
st.markdown(
    "Every figure a reader sees is either read from the versioned OpenFooty views or "
    "computed from records that carry a verified result, an evidence reference and a "
    "hash. The app reports completeness as data states (full, partial, missing, "
    "unknown) rather than guessing. Nothing is retrodicted and no missing input is "
    "substituted with an invented value."
)

section(st, "Data and coverage")
st.markdown(
    "Fixtures are only shown as ready when the underlying core inputs exist: an exact "
    "kick-off, enough recent league history, enough venue matches, enough rated "
    "opponents and both tactical profiles. When a forecast cannot be produced, the "
    "readiness block names the missing input instead of degrading the probability."
)

section(st, "Model limitations")
st.markdown(
    "OpenFooty is a data inspection and forecasting display, not betting advice. "
    "Probabilities are model outputs over verified inputs and carry uncertainty: "
    "confidence bands (Low, Medium, High) are always shown beside the evidence level "
    "(full or limited). Historical availability evidence is sparse, so forecasts are "
    "produced on the reduced basis that the data actually supports. Predictions can "
    "be wrong, and the app makes no guarantee of correctness."
)

section(st, "Version and build")
identity = read_build_identity() or {}
render(
    st,
    definition_list(
        [
            ("Application", "football-prediction-app"),
            ("Build tag", BUILD_TAG),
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
            "No published build identity was found on this host; the build tag above "
            "is the runtime-reported one.",
            "warn",
        ),
    )

section(st, "Disclaimer")
st.markdown(
    "OpenFooty is provided for information. It is not financial or betting advice, "
    "and no forecast should be treated as a recommendation. Data may be incomplete "
    "or late, and the model is a research system, not a guarantee of outcomes."
)
