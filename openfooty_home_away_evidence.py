"""Read-only consumer for OpenFooty home/away performance evidence v1."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

from jsonschema import Draft202012Validator, FormatChecker


class OpenFootyHomeAwayEvidenceError(ValueError):
    """A home/away evidence artifact fails its contract or identity checks."""


_SCHEMA_V1_PATH = Path(__file__).resolve().parent / "contracts" / "home-away-performance-evidence.v1.schema.json"
_SCHEMA_V2_PATH = Path(__file__).resolve().parent / "contracts" / "home-away-performance-evidence.v2.schema.json"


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


def _component(matches: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not matches:
        return None
    count = len(matches)
    points = sum(row["points"] for row in matches)
    goals_for = sum(row["goals_for"] for row in matches)
    goals_against = sum(row["goals_against"] for row in matches)
    return {
        "match_count": count,
        "form": "".join(row["outcome"] for row in matches),
        "points": points,
        "points_rate": round(points / (3 * count), 6),
        "goals_for": goals_for,
        "goals_against": goals_against,
        "goals_for_per_match": round(goals_for / count, 6),
        "goals_against_per_match": round(goals_against / count, 6),
        "goal_difference_per_match": round((goals_for - goals_against) / count, 6),
    }


def _form_evidence(matches: list[dict[str, Any]]) -> dict[str, Any]:
    latest = _component(matches[-5:])
    preceding = _component(matches[:-5][-5:])
    weighted = None
    if len(matches) == 10 and latest is not None and preceding is not None:
        weighted = {
            "latest_five_weight": 0.60,
            "preceding_five_weight": 0.40,
            "weighted_points_rate": round(0.60 * latest["points_rate"] + 0.40 * preceding["points_rate"], 6),
            "weighted_goals_for_per_match": round(0.60 * latest["goals_for_per_match"] + 0.40 * preceding["goals_for_per_match"], 6),
            "weighted_goals_against_per_match": round(0.60 * latest["goals_against_per_match"] + 0.40 * preceding["goals_against_per_match"], 6),
            "weighted_goal_difference_per_match": round(0.60 * latest["goal_difference_per_match"] + 0.40 * preceding["goal_difference_per_match"], 6),
        }
    return {
        "form_last_10": "".join(row["outcome"] for row in matches),
        "latest_five": latest,
        "preceding_five": preceding,
        "weighted_features": weighted,
    }


def validate_openfooty_home_away_evidence(
    payload: Mapping[str, Any],
) -> dict[str, Any]:
    """Validate schema, identities, chronology, provenance and venue aggregates."""
    if not isinstance(payload, Mapping):
        raise OpenFootyHomeAwayEvidenceError("Evidence must be a JSON object.")
    detached = json.loads(json.dumps(dict(payload), allow_nan=False))
    version = detached.get("feature_version")
    schema_path = _SCHEMA_V2_PATH if version == "home-away-performance-evidence-v2" else _SCHEMA_V1_PATH
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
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
    version = detached["feature_version"]
    target_kickoff = _instant(target["kickoff_at_utc"], "Target kickoff")
    active_seasons = None
    if version == "home-away-performance-evidence-v2":
        policy = detached["history_policy"]
        active_seasons = policy["history_season_ids"]
        expected_seasons = [target["season_id"]]
        if policy["previous_season_id"] is not None:
            expected_seasons.append(policy["previous_season_id"])
        if policy["current_season_id"] != target["season_id"] or active_seasons != expected_seasons:
            raise OpenFootyHomeAwayEvidenceError("History policy must contain only the current and immediately previous season IDs.")
    if _instant(target["retrieved_at_utc"], "Target retrieval") >= target_kickoff:
        raise OpenFootyHomeAwayEvidenceError(
            "Target fixture retrieval must predate kickoff."
        )
    if active_seasons is not None and target.get("source_updated_at_utc") and _instant(target["source_updated_at_utc"], "Target source update") >= target_kickoff:
        raise OpenFootyHomeAwayEvidenceError("Target fixture source was updated at or after kickoff.")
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
            if active_seasons is not None and (
                match["competition_id"] != target["competition_id"]
                or match["season_id"] not in active_seasons
            ):
                raise OpenFootyHomeAwayEvidenceError(
                    f"{side} history crosses the declared competition/season scope."
                )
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
            if any(row["source_id"] != target["source_id"] for row in match["source_provenance"]):
                raise OpenFootyHomeAwayEvidenceError(
                    f"{side} history cannot join fixture, result or model-feature evidence across providers."
                )
            if active_seasons is not None:
                roles = [row["evidence_role"] for row in match["source_provenance"]]
                if match["score_semantics"] == "After90Minutes" and "model_feature_score" not in roles:
                    raise OpenFootyHomeAwayEvidenceError("After90Minutes score semantics require model-feature score provenance.")
                if match["score_correction"] is not None:
                    if match["score_semantics"] != "After90Minutes":
                        raise OpenFootyHomeAwayEvidenceError("Score correction must explicitly resolve an After90Minutes score.")
                    if "model_feature_score" not in roles:
                        raise OpenFootyHomeAwayEvidenceError("Score correction requires model-feature score provenance.")
                    if _instant(match["score_correction"]["verified_at_utc"], "Score correction verification") >= target_kickoff:
                        raise OpenFootyHomeAwayEvidenceError("Score correction was verified at or after target kickoff.")
                    regulation_score = match["score_correction"].get("regulation_score")
                    if regulation_score is not None:
                        expected_pair = (regulation_score[0], regulation_score[1]) if match["venue"] == "home" else (regulation_score[1], regulation_score[0])
                        if expected_pair != (match["goals_for"], match["goals_against"]):
                            raise OpenFootyHomeAwayEvidenceError("Corrected regulation score orientation contradicts team-side goals.")
            if active_seasons is not None:
                for source in match["source_provenance"]:
                    if source["evidence_role"] == "model_feature_score" and source["validation_status"] not in {"MATCHED", "NOT_APPLICABLE"}:
                        raise OpenFootyHomeAwayEvidenceError("Model-feature score fixture identity is not verified.")
            for row in match["source_provenance"]:
                if _instant(row["retrieved_at_utc"], "Evidence retrieval") >= target_kickoff:
                    raise OpenFootyHomeAwayEvidenceError(
                        f"{side} evidence was retrieved at or after target kickoff."
                    )
                if active_seasons is not None and row.get("source_updated_at_utc") and _instant(row["source_updated_at_utc"], "Source update") >= target_kickoff:
                    raise OpenFootyHomeAwayEvidenceError(
                        f"{side} source evidence was updated at or after target kickoff."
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
        if active_seasons is not None:
            expected_form = _form_evidence(team["matches"])
            for field in ("form_last_10", "latest_five", "preceding_five", "weighted_features"):
                if team[field] != expected_form[field]:
                    raise OpenFootyHomeAwayEvidenceError(
                        f"{side} {field} contradicts the chronological match evidence."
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
