"""How a forecast is presented, shared by the Lab, History and Performance.

Three surfaces show the same record, so the wording lives here once. The rules:

- A stored forecast is a forecast for a stage, produced at a moment, by a named
  model and mapping. All four are shown together, or the reader cannot tell what
  they are looking at.
- An absent probability is a dash with a state, never ``0``. A real ``0.0%`` is
  a measurement and keeps its number.
- A blocked fixture is never presented as an available one: the blocker is named
  next to the forecast, not hidden behind it.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

import ui_theme
from prediction_lab_view import percent, pp_delta

AVAILABLE = "available"
BLOCKED = "blocked"
MISSING = "missing"

PROBABILITY_LABELS = ("Home", "Draw", "Away")

# Three labels share one tab bar that must fit a 390-pixel screen.
LAB_TABS = ("Prediction", "History", "Readiness")


def _probabilities(record: Mapping[str, Any] | None) -> dict[str, Any]:
    values = (record or {}).get("probabilities") or {}
    return {key: values.get(key.lower()) for key in PROBABILITY_LABELS}


def probability_cell(value: Any) -> str:
    """A probability as a percentage, or a dash when the value is absent."""
    if value is None or isinstance(value, bool):
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    return percent(number)


def forecast_state(record: Mapping[str, Any] | None) -> str:
    """Available, blocked or missing — the distinction the tiles used to lose."""
    if not record:
        return MISSING
    probabilities = _probabilities(record)
    if all(value is not None for value in probabilities.values()):
        return AVAILABLE
    return BLOCKED


def forecast_pill(record: Mapping[str, Any] | None) -> str:
    """One pill that says whether this record is a forecast or a block."""
    state = forecast_state(record)
    if state == AVAILABLE:
        return ui_theme.status_pill("Forecast available", "ok")
    if state == BLOCKED:
        return ui_theme.status_pill("No forecast", "err")
    return ui_theme.status_pill("No stored forecast", "unknown")


def stage_pill(record: Mapping[str, Any] | None) -> str:
    """The forecast stage, or a dash when nothing is stored."""
    stage = str((record or {}).get("stage") or "").strip()
    if not stage:
        return ui_theme.status_pill("Stage unknown", "unknown")
    return ui_theme.status_pill(f"{stage.title()} stage", "info")


def forecast_card(record: Mapping[str, Any] | None) -> str:
    """The forecast as one block: what it is, when, by which model, and the odds.

    A probability is a model estimate, so the card says so in its own words
    rather than leaving the reader to infer it from the tile styling.
    """
    record = record or {}
    state = forecast_state(record)
    probabilities = _probabilities(record)
    cells = "".join(
        (
            '<div class="of-fixture__foot" style="flex-direction:column;gap:0.15rem">'
            f'<span class="of-muted">{ui_theme.esc(label)}</span>'
            f'<span style="font-size:1.35rem;font-variant-numeric:tabular-nums">'
            f"{ui_theme.esc(probability_cell(value))}</span></div>"
        )
        for label, value in probabilities.items()
    )
    bars = ""
    if state == AVAILABLE:
        try:
            triple = (float(probabilities["Home"]), float(probabilities["Draw"]), float(probabilities["Away"]))
        except (TypeError, ValueError, KeyError):
            triple = ()
        if triple and sum(triple) > 0:
            bars = ui_theme.probability_bars(home=triple[0], draw=triple[1], away=triple[2])
    provenance = " · ".join(
        part
        for part in (
            str(record.get("stage") or "").title() or None,
            str(record.get("predicted_at_utc") or "") or None,
            str(record.get("model_version") or "") or None,
            str(record.get("mapping_id") or record.get("mapping_version") or "") or None,
        )
        if part
    )
    if state == AVAILABLE:
        body = (
            '<div class="of-panel__title">Model estimate</div>'
            '<p class="of-panel__body">Probabilities for this fixture at this stage. '
            "They are estimates, not guarantees, and they are not a recommendation.</p>"
        )
    elif state == BLOCKED:
        body = (
            '<div class="of-panel__title">No forecast for this fixture</div>'
            '<p class="of-panel__body">A stage record exists but carries no complete '
            "probability triple, so no forecast is shown. Missing inputs are not "
            "imputed and weights are not redistributed.</p>"
        )
    else:
        body = (
            '<div class="of-panel__title">No stored forecast</div>'
            '<p class="of-panel__body">No stage record exists for this fixture in the '
            "Prediction Lab store, so there is nothing to display.</p>"
        )
    meta = (
        f'<p class="of-muted" style="margin:0.6rem 0 0 0">{ui_theme.esc(provenance)}</p>'
        if provenance
        else ""
    )
    return (
        '<div class="of-panel">'
        f"{body}"
        f'<div style="display:flex;gap:1.4rem;flex-wrap:wrap;margin-top:0.6rem">{cells}</div>'
        f"{bars}"
        f"{meta}</div>"
    )


def readiness_state(readiness: Mapping[str, Any] | None) -> str:
    """Blocked, limited or ready, from the readiness summary the Lab computes."""
    readiness = readiness or {}
    if readiness.get("blockers"):
        return BLOCKED
    if readiness.get("flags"):
        return "limited"
    return AVAILABLE


def readiness_pill(readiness: Mapping[str, Any] | None) -> str:
    state = readiness_state(readiness)
    if state == BLOCKED:
        return ui_theme.status_pill("Prediction blocked", "err")
    if state == "limited":
        return ui_theme.status_pill("Limited evidence", "warn")
    return ui_theme.status_pill("Evidence complete", "ok")


def gate_rows(preflight: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """Readiness gates as rows, with the status spelled out."""
    gates = (preflight or {}).get("gates") or []
    return [
        {
            "Gate": gate.get("gate"),
            "Status": str(gate.get("status") or "unknown").replace("_", " "),
            "Reason": gate.get("reason"),
        }
        for gate in gates
    ]


def history_rows(history: Sequence[Mapping[str, Any]] | None) -> list[dict[str, Any]]:
    """Stage history as rows, one per stored stage, oldest first."""
    rows: list[dict[str, Any]] = []
    for item in history or []:
        probabilities = item.get("probabilities") or {}
        rows.append(
            {
                "Stage": str(item.get("stage") or "—").title(),
                "Predicted": item.get("predicted_at_utc"),
                "Status": item.get("status"),
                "Home": probability_cell(probabilities.get("home")),
                "Draw": probability_cell(probabilities.get("draw")),
                "Away": probability_cell(probabilities.get("away")),
                "Mapping": item.get("mapping_id") or item.get("mapping_version"),
                "Evidence IDs": ", ".join(item.get("evidence_ids") or []),
            }
        )
    return rows


def change_rows(changes: Sequence[Mapping[str, Any]] | None) -> list[dict[str, Any]]:
    """Probability movement between stages, in percentage points."""
    rows: list[dict[str, Any]] = []
    for change in changes or []:
        rows.append(
            {
                "From": change.get("from_stage"),
                "To": change.get("to_stage"),
                "Home Δ (pp)": pp_delta(change.get("home")),
                "Draw Δ (pp)": pp_delta(change.get("draw")),
                "Away Δ (pp)": pp_delta(change.get("away")),
            }
        )
    return rows
