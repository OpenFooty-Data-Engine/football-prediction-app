"""Read-only consumer for OpenFooty home/away performance evidence v1."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

from jsonschema import Draft202012Validator, FormatChecker


class OpenFootyHomeAwayEvidenceError(ValueError):
    """A home/away evidence artifact fails its contract or identity checks."""


_SCHEMA_PATH = (
    Path(__file__).resolve().parent
    / "contracts"
    / "home-away-performance-evidence.v1.schema.json"
)


def _instant(value: object, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        raise OpenFootyHomeAwayEvidenceError(
            f"{field} must be a timezone-aware timestamp."
        ) from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise OpenFootyHomeAwayEvidenceError(
            f"{field} must be a timezone-aware timestamp."
        )
    return parsed


def _summary(matches: list[dict[str, Any]]) -> dict[str, Any]:
    count = len(matches)
    points = sum(row["points"] for row in matches)
    goals_for = sum(row["goals_for"] for row in matches)
    goals_against = sum(row["goals_against"] for row in matches)
    return {
        "match_count": count,
        "points": points,
        "points_rate": round(points / (3 * count), 6) if count else None,
        "goals_for": goals_for,
        "goals_against": goals_against,
        "goal_difference": goals_for - goals_against,
    }


def validate_openfooty_home_away_evidence(
    payload: Mapping[str, Any],
) -> dict[str, Any]:
    """Validate schema, identities, chronology, provenance and venue aggregates."""
    if not isinstance(payload, Mapping):
        raise OpenFootyHomeAwayEvidenceError("Evidence must be a JSON object.")
    detached = json.loads(json.dumps(dict(payload), allow_nan=False))
    schema = json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))
    errors = sorted(
        Draft202012Validator(
            schema, format_checker=FormatChecker()
        ).iter_errors(detached),
        key=lambda error: (list(map(str, error.absolute_path)), error.message),
    )
    if errors:
        error = errors[0]
        path = ".".join(str(part) for part in error.absolute_path) or "<root>"
        raise OpenFootyHomeAwayEvidenceError(
            f"Schema validation failed at {path}: {error.message}"
        )

    target = detached["target_fixture"]
    target_kickoff = _instant(target["kickoff_at_utc"], "Target kickoff")
    if _instant(target["retrieved_at_utc"], "Target retrieval") >= target_kickoff:
        raise OpenFootyHomeAwayEvidenceError(
            "Target fixture retrieval must predate kickoff."
        )
    for side, role, team_id in (
        ("home_team", "home", target["canonical_home_team_id"]),
        ("away_team", "away", target["canonical_away_team_id"]),
    ):
        team = detached[side]
        if team["target_role"] != role or team["canonical_team_id"] != team_id:
            raise OpenFootyHomeAwayEvidenceError(
                f"{side} identity/role does not match target fixture."
            )
        seen: set[str] = set()
        previous: datetime | None = None
        for match in team["matches"]:
            fixture_id = match["source_fixture_id"]
            if fixture_id in seen:
                raise OpenFootyHomeAwayEvidenceError(
                    f"{side} history contains duplicate fixture IDs."
                )
            seen.add(fixture_id)
            kickoff = _instant(match["kickoff_at_utc"], "History kickoff")
            if kickoff >= target_kickoff:
                raise OpenFootyHomeAwayEvidenceError(
                    f"{side} history contains same-time or future match."
                )
            if previous is not None and kickoff <= previous:
                raise OpenFootyHomeAwayEvidenceError(
                    f"{side} history is not strictly chronological."
                )
            previous = kickoff
            points = (
                3 if match["goals_for"] > match["goals_against"]
                else 1 if match["goals_for"] == match["goals_against"] else 0
            )
            outcome = "W" if points == 3 else "D" if points == 1 else "L"
            if match["points"] != points or match["outcome"] != outcome:
                raise OpenFootyHomeAwayEvidenceError(
                    f"{side} match outcome/points contradict its score."
                )
            roles = [row["evidence_role"] for row in match["source_provenance"]]
            if roles[:2] != ["fixture", "result"]:
                raise OpenFootyHomeAwayEvidenceError(
                    f"{side} match must preserve fixture and result provenance."
                )
            for row in match["source_provenance"]:
                if _instant(row["retrieved_at_utc"], "Evidence retrieval") >= target_kickoff:
                    raise OpenFootyHomeAwayEvidenceError(
                        f"{side} evidence was retrieved at or after target kickoff."
                    )
        if team["history_match_count"] != len(team["matches"]):
            raise OpenFootyHomeAwayEvidenceError(
                f"{side} history count does not match serialized matches."
            )
        if team["history_complete"] is not (len(team["matches"]) == 10):
            raise OpenFootyHomeAwayEvidenceError(
                f"{side} history completeness contradicts match count."
            )
        for venue in ("home_venue", "away_venue"):
            venue_name = venue.removesuffix("_venue")
            rows = [row for row in team["matches"] if row["venue"] == venue_name]
            if team[venue] != _summary(rows):
                raise OpenFootyHomeAwayEvidenceError(
                    f"{side} {venue} summary contradicts match evidence."
                )
    return detached


def adapt_openfooty_home_away_evidence(
    payload: Mapping[str, Any],
    *,
    expected_fixture_id: str,
    expected_competition_id: str,
    expected_season_id: str,
    expected_kickoff_utc: str,
    expected_home_team_id: str,
    expected_away_team_id: str,
) -> dict[str, Any]:
    """Return raw home/away evidence only for an exact canonical fixture match."""
    expected_values = (
        expected_fixture_id, expected_competition_id, expected_season_id,
        expected_kickoff_utc, expected_home_team_id, expected_away_team_id,
    )
    if not all(isinstance(value, str) and value.strip() for value in expected_values):
        raise OpenFootyHomeAwayEvidenceError(
            "All expected fixture and team identity fields are required."
        )
    evidence = validate_openfooty_home_away_evidence(payload)
    target = evidence["target_fixture"]
    if (
        target["canonical_fixture_id"] != expected_fixture_id
        or target["competition_id"] != expected_competition_id
        or target["season_id"] != expected_season_id
        or target["kickoff_at_utc"] != expected_kickoff_utc
    ):
        raise OpenFootyHomeAwayEvidenceError(
            "Home/away evidence does not match the selected canonical fixture."
        )
    if (
        target["canonical_home_team_id"] != expected_home_team_id
        or target["canonical_away_team_id"] != expected_away_team_id
    ):
        raise OpenFootyHomeAwayEvidenceError(
            "Home/away evidence team IDs do not match selected fixture sides."
        )
    complete = all(
        evidence[side]["history_complete"] for side in ("home_team", "away_team")
    )
    return {
        "feature_version": evidence["feature_version"],
        "status": "complete" if complete else "incomplete",
        "complete": complete,
        "target_fixture": dict(target),
        "history_policy": dict(evidence["history_policy"]),
        "home": dict(evidence["home_team"]),
        "away": dict(evidence["away_team"]),
        "raw_evidence": evidence,
        "home_away_model_score": None,
        "prediction_score": None,
        "prediction_probabilities": None,
        "prediction_execution_enabled": False,
        "missing_data_imputed": False,
        "weights_redistributed": False,
    }
