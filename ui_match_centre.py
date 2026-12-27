"""Presentation logic for one fixture: section states, scorelines and tactics.

The Match Centre shows ten sections, and every one of them has to be able to say
why it is empty. This module owns that judgement so the page stays product copy:
it never draws a chart for evidence that does not exist, never turns an unreadable
source into a zero, and only draws a formation when the stored profile carries a
formation and in-pitch positions.
"""
from __future__ import annotations

import json
from typing import Any, Mapping

from ui_data_state import (
    AVAILABLE,
    CONFLICTING,
    MISSING,
    PARTIAL,
    UNKNOWN,
    classify_freshness,
    classify_rows,
    state_label,
    worst,
)
from ui_team_data import conflicting_result_fixtures, verified_score

SECTIONS: tuple[tuple[str, str], ...] = (
    ("overview", "Overview"),
    ("form", "Team form"),
    ("statistics", "Match statistics"),
    ("comparison", "Home/away comparison"),
    ("head_to_head", "Head-to-head"),
    ("availability", "Player availability"),
    ("tactics", "Tactical analysis"),
    ("prediction", "Prediction"),
    ("history", "Prediction history"),
    ("evidence", "Evidence and provenance"),
)
SECTION_LABELS = dict(SECTIONS)
MAX_POSITIONS = 11


def _rows(value: Any) -> list[dict[str, Any]]:
    return [row for row in (value or []) if isinstance(row, Mapping)]


def _text(value: Any) -> str:
    return str(value or "").strip()


def scoreline(detail: Mapping[str, Any] | None) -> dict[str, Any]:
    """The newest verified scoreline, or the reason there is none."""
    results = _rows((detail or {}).get("results"))
    if not results:
        return {
            "state": MISSING,
            "home": None,
            "away": None,
            "reason": "No result row is stored for this fixture.",
        }
    if conflicting_result_fixtures(results):
        return {
            "state": CONFLICTING,
            "home": None,
            "away": None,
            "reason": "Two result rows disagree about the scoreline, so none is shown.",
        }
    newest = results[0]  # the view orders recorded_at DESC
    scores = verified_score(newest)
    if scores is None:
        return {
            "state": MISSING,
            "home": None,
            "away": None,
            "reason": "A result row exists but carries no verified scoreline.",
        }
    return {
        "state": AVAILABLE,
        "home": scores[0],
        "away": scores[1],
        "source_url": _text(newest.get("source_url")),
        "observed_at": newest.get("observed_at"),
        "result_basis": _text(newest.get("result_basis")),
    }


def section_states(
    detail: Mapping[str, Any] | None,
    *,
    verified_home: int = 0,
    verified_away: int = 0,
    meetings: int = 0,
    stages: int = 0,
    prediction_state: str = MISSING,
    now=None,
) -> dict[str, dict[str, str]]:
    """One state and one sentence for every section of the page."""
    detail = detail or {}
    statistics = classify_rows(_rows(detail.get("team_statistics")))
    availability = classify_rows(_rows(detail.get("availability")))
    profiles = _rows(detail.get("tactical_profiles"))
    tactical = classify_rows(profiles)
    evidence_rows = _rows(detail.get("results")) + _rows(detail.get("team_statistics"))
    evidence = classify_rows(evidence_rows)

    if verified_home and verified_away:
        form = AVAILABLE
        form_reason = f"{verified_home} and {verified_away} verified matches."
    elif verified_home or verified_away:
        form = PARTIAL
        form_reason = "Only one team has verified matches in this catalogue."
    else:
        form = MISSING
        form_reason = "Neither team has a verified result in this catalogue yet."

    states = {
        "overview": {
            "state": AVAILABLE if detail.get("fixture") else UNKNOWN,
            "reason": "Fixture identity from the catalogue." if detail.get("fixture") else "The fixture could not be read.",
        },
        "form": {"state": form, "reason": form_reason},
        "statistics": {
            "state": statistics,
            "reason": _rows_reason(statistics, "team statistics", len(_rows(detail.get("team_statistics")))),
        },
        "comparison": {"state": form, "reason": form_reason},
        "head_to_head": {
            "state": AVAILABLE if meetings else MISSING,
            "reason": f"{meetings} verified meeting{'s' if meetings != 1 else ''}."
            if meetings
            else "No verified meeting between these teams is stored.",
        },
        "availability": {
            "state": availability,
            "reason": _rows_reason(availability, "availability events", len(_rows(detail.get("availability")))),
        },
        "tactics": {
            "state": tactical,
            "reason": _rows_reason(tactical, "tactical profiles", len(profiles)),
        },
        "prediction": {
            "state": prediction_state,
            "reason": {
                AVAILABLE: "A stored forecast is available for this fixture.",
                PARTIAL: "A stored forecast is available, but part of its evidence is missing.",
                MISSING: "No stored forecast exists for this fixture yet.",
                CONFLICTING: "The stored forecast rows disagree, so none is shown as current.",
                UNKNOWN: "The prediction store could not be read.",
            }.get(prediction_state, "The prediction store could not be read."),
        },
        "history": {
            "state": AVAILABLE if stages else MISSING,
            "reason": f"{stages} stored stage{'s' if stages != 1 else ''}."
            if stages
            else "No stage has been stored for this fixture.",
        },
        "evidence": {
            "state": evidence,
            "reason": _rows_reason(evidence, "evidence rows", len(evidence_rows)),
        },
    }
    for key, _label in SECTIONS:
        states[key]["label"] = SECTION_LABELS[key]
        states[key]["state_label"] = state_label(states[key]["state"])
    return states


def _rows_reason(state: str, noun: str, count: int) -> str:
    if state == AVAILABLE:
        return f"{count} {noun} available."
    if state == PARTIAL:
        return f"{count} {noun} available, and some parts are missing."
    if state == MISSING:
        return f"No {noun} are stored for this fixture."
    return f"The {noun} could not be read."


def overall_state(states: Mapping[str, Mapping[str, str]]) -> str:
    return worst([states[key]["state"] for key, _label in SECTIONS])


def formation(profile: Any) -> dict[str, Any] | None:
    """A formation only when the profile carries one with in-pitch positions."""
    value = profile
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            return None
    if not isinstance(value, Mapping):
        return None
    name = value.get("formation")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 12:
        return None
    positions: list[dict[str, Any]] = []
    for item in value.get("positions") or []:
        if not isinstance(item, Mapping):
            continue
        try:
            x, y = float(item.get("x")), float(item.get("y"))
        except (TypeError, ValueError):
            continue
        if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
            continue
        label = item.get("label") or item.get("role") or ""
        positions.append({"x": x, "y": y, "label": str(label)[:24]})
        if len(positions) == MAX_POSITIONS:
            break
    if not positions:
        return None
    return {"formation": name.strip(), "positions": positions}


def tactical_summary(detail: Mapping[str, Any] | None) -> dict[str, Any]:
    """The newest profile per team, its formation, confidence and assessments."""
    detail = detail or {}
    fixture = detail.get("fixture") or {}
    teams = {
        _text(fixture.get("home_team_id")): {"side": "home", "name": _text(fixture.get("home_team"))},
        _text(fixture.get("away_team_id")): {"side": "away", "name": _text(fixture.get("away_team"))},
    }
    newest: dict[str, dict[str, Any]] = {}
    for row in _rows(detail.get("tactical_profiles")):
        team_id = _text(row.get("team_id"))
        if team_id and team_id not in newest:
            newest[team_id] = row
    summary: dict[str, Any] = {}
    for team_id, meta in teams.items():
        row = newest.get(team_id)
        summary[meta["side"]] = {
            "team": meta["name"] or _text((row or {}).get("team_name")),
            "present": row is not None,
            "formation": formation((row or {}).get("profile")),
            "confidence": (row or {}).get("confidence"),
            "profile_version": _text((row or {}).get("profile_version")),
            "observed_at": (row or {}).get("observed_at"),
            "state": AVAILABLE if row is not None else MISSING,
        }
    assessments = [
        {
            "team_id": _text(row.get("team_id")),
            "dimension": _text(row.get("dimension_name") or row.get("dimension_key")),
            "value": row.get("assessment_value"),
            "confidence": row.get("confidence"),
            "assessor": _text(row.get("assessor")),
            "method_version": _text(row.get("method_version")),
        }
        for row in _rows(detail.get("tactical_assessments"))
    ]
    summary["assessments"] = assessments
    return summary


def evidence_rows(detail: Mapping[str, Any] | None, *, now=None) -> list[dict[str, Any]]:
    """Provenance lines for every evidence row the fixture bundle carries."""
    detail = detail or {}
    lines: list[dict[str, Any]] = []
    for kind, key in (
        ("Result", "results"),
        ("Team statistics", "team_statistics"),
        ("Player statistics", "player_statistics"),
        ("Availability", "availability"),
        ("Tactical profile", "tactical_profiles"),
        ("Tactical assessment", "tactical_assessments"),
    ):
        for row in _rows(detail.get(key)):
            observed = row.get("observed_at")
            lines.append(
                {
                    "kind": kind,
                    "source_url": _text(row.get("source_url")),
                    "evidence_id": _text(row.get("evidence_id")),
                    "observed_at": observed,
                    "freshness": classify_freshness(observed, now=now),
                }
            )
    return lines


def conflicts(detail: Mapping[str, Any] | None) -> list[str]:
    """Contradictions the page must show rather than silently resolve."""
    detail = detail or {}
    notes: list[str] = []
    results = _rows(detail.get("results"))
    if conflicting_result_fixtures(results):
        notes.append("Two result rows disagree about the scoreline.")
    profiles = _rows(detail.get("tactical_profiles"))
    versions: dict[str, set[str]] = {}
    for row in profiles:
        team_id = _text(row.get("team_id"))
        version = _text(row.get("profile_version"))
        if team_id and version:
            versions.setdefault(team_id, set()).add(version)
    for team_id, found in versions.items():
        if len(found) > 1:
            name = next(
                (_text(row.get("team_name")) for row in profiles if _text(row.get("team_id")) == team_id),
                team_id,
            )
            notes.append(
                f"{name or team_id} has {len(found)} tactical profile versions; the newest is shown."
            )
    return notes


def statistics_by_team(detail: Mapping[str, Any] | None) -> dict[str, list[dict[str, Any]]]:
    """Team statistics split by side, newest row first."""
    fixture = (detail or {}).get("fixture") or {}
    home_id = _text(fixture.get("home_team_id"))
    away_id = _text(fixture.get("away_team_id"))
    split: dict[str, list[dict[str, Any]]] = {"home": [], "away": [], "other": []}
    for row in _rows((detail or {}).get("team_statistics")):
        team_id = _text(row.get("team_id"))
        side = "home" if team_id == home_id else "away" if team_id == away_id else "other"
        split[side].append(row)
    return split


def statistics_pairs(detail: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """Home and away values for the same statistic key, when both exist."""
    split = statistics_by_team(detail)
    home = {_text(row.get("statistic_key") or row.get("statistic_name")): row for row in split["home"]}
    away = {_text(row.get("statistic_key") or row.get("statistic_name")): row for row in split["away"]}
    pairs: list[dict[str, Any]] = []
    for key in sorted(set(home) | set(away)):
        if not key:
            continue
        left, right = home.get(key), away.get(key)
        pairs.append(
            {
                "label": _text((left or right or {}).get("statistic_name")) or key,
                "home": _statistic_value(left),
                "away": _statistic_value(right),
                "home_unknown": left is None,
                "away_unknown": right is None,
            }
        )
    return pairs


def _statistic_value(row: Mapping[str, Any] | None) -> Any:
    if not row:
        return None
    for key in ("statistic_value", "value", "total"):
        if row.get(key) is not None:
            return row.get(key)
    return None


def availability_rows(detail: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """Availability events with the side they belong to, newest first."""
    fixture = (detail or {}).get("fixture") or {}
    home_id = _text(fixture.get("home_team_id"))
    away_id = _text(fixture.get("away_team_id"))
    rows: list[dict[str, Any]] = []
    for row in _rows((detail or {}).get("availability")):
        team_id = _text(row.get("team_id"))
        rows.append(
            {
                **dict(row),
                "side": "home" if team_id == home_id else "away" if team_id == away_id else "other",
            }
        )
    return rows
