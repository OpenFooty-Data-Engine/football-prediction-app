"""Read-only consumer for OpenFooty strength-of-schedule feature v1."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

from jsonschema import Draft202012Validator, FormatChecker


class OpenFootyStrengthOfScheduleError(ValueError):
    """A strength-of-schedule feature fails contract or fixture identity checks."""


_SCHEMA_PATH = (
    Path(__file__).resolve().parent
    / "contracts"
    / "strength-of-schedule-feature.v1.schema.json"
)


def _instant(value: object, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        raise OpenFootyStrengthOfScheduleError(
            f"{field} must be a timezone-aware timestamp."
        ) from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise OpenFootyStrengthOfScheduleError(
            f"{field} must be a timezone-aware timestamp."
        )
    return parsed


def _rating_coverage_status(count: int) -> str:
    if count >= 38:
        return "full"
    if count >= 10:
        return "limited"
    return "insufficient"


def _validate_rating(
    rating: Mapping[str, Any], expected_opponent: str, rated_kickoff: str
) -> None:
    if rating["opponent_team_id"] != expected_opponent:
        raise OpenFootyStrengthOfScheduleError("Opponent rating team identity mismatch.")
    if rating["as_of_kickoff_utc"] != rated_kickoff:
        raise OpenFootyStrengthOfScheduleError("Opponent rating as-of kickoff mismatch.")
    count = rating["used_match_count"]
    if rating["required_matches"] != 10:
        raise OpenFootyStrengthOfScheduleError(
            "Opponent rating required_matches must equal the PPG38 minimum."
        )
    status = _rating_coverage_status(count)
    if rating["coverage_status"] != status:
        raise OpenFootyStrengthOfScheduleError(
            "Opponent rating coverage status contradicts its match count."
        )
    rated = count >= 10
    if rating["coverage_complete"] is not rated:
        raise OpenFootyStrengthOfScheduleError(
            "Opponent rating completeness contradicts its match count."
        )
    if len(rating["history_match_ids"]) != count or len(rating["provenance"]) != count:
        raise OpenFootyStrengthOfScheduleError(
            "Opponent rating history/provenance count mismatch."
        )
    if len(set(rating["history_match_ids"])) != count:
        raise OpenFootyStrengthOfScheduleError(
            "Opponent rating contains duplicate history match IDs."
        )
    if rated != (rating["weighted_points_rate"] is not None):
        raise OpenFootyStrengthOfScheduleError(
            "Opponent rating value must be present only for rated history."
        )
    if rating["rating_basis"] != "ppg38_x100" or rating["rating_window"] != 38:
        raise OpenFootyStrengthOfScheduleError(
            "Opponent rating basis/window must be ppg38_x100 over 38 matches."
        )
    if rated:
        ppg = rating["points_per_game"]
        if ppg is None or rating["ppg_x100"] is None:
            raise OpenFootyStrengthOfScheduleError(
                "Rated opponent must carry a points-per-game value."
            )
        if abs(rating["ppg_x100"] - round(100 * ppg / 3, 6)) > 1e-9:
            raise OpenFootyStrengthOfScheduleError(
                "Opponent ppg_x100 does not match its points per game."
            )
        if abs(rating["weighted_points_rate"] - round(ppg / 3, 6)) > 1e-9:
            raise OpenFootyStrengthOfScheduleError(
                "Opponent points rate does not match its points per game."
            )
    elif rating["points_per_game"] is not None or rating["ppg_x100"] is not None:
        raise OpenFootyStrengthOfScheduleError(
            "Unrated opponent must not carry a points-per-game value."
        )
    as_of = _instant(rated_kickoff, "Opponent as-of kickoff")
    for row in rating["provenance"]:
        if _instant(row["kickoff_utc"], "Opponent history kickoff") >= as_of:
            raise OpenFootyStrengthOfScheduleError(
                "Opponent history includes same-time or future match."
            )
        if _instant(row["retrieved_at_utc"], "Opponent history retrieval") >= as_of:
            raise OpenFootyStrengthOfScheduleError(
                "Opponent history includes late-retrieved evidence."
            )


def validate_openfooty_strength_of_schedule_feature(
    payload: Mapping[str, Any],
) -> dict[str, Any]:
    """Validate schema and temporal/completeness invariants without rewriting evidence."""
    if not isinstance(payload, Mapping):
        raise OpenFootyStrengthOfScheduleError("Feature must be a JSON object.")
    detached = json.loads(json.dumps(dict(payload), allow_nan=False))
    schema = json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))
    errors = sorted(
        Draft202012Validator(
            schema, format_checker=FormatChecker()
        ).iter_errors(detached),
        key=lambda error: (
            list(map(str, error.absolute_path)),
            error.message,
        ),
    )
    if errors:
        error = errors[0]
        path = ".".join(str(part) for part in error.absolute_path) or "<root>"
        raise OpenFootyStrengthOfScheduleError(
            f"Schema validation failed at {path}: {error.message}"
        )

    target = detached["target_fixture"]
    policy = detached["history_policy"]
    if policy["current_season_id"] == policy["previous_season_id"]:
        raise OpenFootyStrengthOfScheduleError(
            "Current and previous season IDs must differ."
        )
    if policy["active_season_ids"] != [
        policy["current_season_id"],
        policy["previous_season_id"],
    ]:
        raise OpenFootyStrengthOfScheduleError(
            "Active season IDs do not match the declared two-season scope."
        )
    target_kickoff = _instant(target["kickoff_utc"], "Target kickoff")
    if detached["as_of_kickoff_utc"] != target["kickoff_utc"]:
        raise OpenFootyStrengthOfScheduleError(
            "Feature as-of kickoff does not match target fixture."
        )
    if _instant(target["retrieved_at_utc"], "Target retrieval") >= target_kickoff:
        raise OpenFootyStrengthOfScheduleError(
            "Target fixture was not retrieved before kickoff."
        )

    for side, role in (("home_team", "home"), ("away_team", "away")):
        team = detached[side]
        if team["target_role"] != role:
            raise OpenFootyStrengthOfScheduleError(f"{side} target role mismatch.")
        count = team["used_match_count"]
        complete_team = count == 10
        if team["team_history_complete"] is not complete_team:
            raise OpenFootyStrengthOfScheduleError(
                f"{side} team history completeness contradicts its match count."
            )
        if (
            len(team["history_match_ids"]) != count
            or len(team["provenance"]) != count
        ):
            raise OpenFootyStrengthOfScheduleError(
                f"{side} team history/provenance count mismatch."
            )
        if len(set(team["history_match_ids"])) != count:
            raise OpenFootyStrengthOfScheduleError(
                f"{side} team history contains duplicate match IDs."
            )
        if len(team["opponents"]) != count:
            raise OpenFootyStrengthOfScheduleError(
                f"{side} opponent count does not match selected team history."
            )
        all_ratings_complete = complete_team and all(
            item["opponent_strength"]["coverage_complete"]
            for item in team["opponents"]
        )
        if team["opponent_ratings_complete"] is not all_ratings_complete:
            raise OpenFootyStrengthOfScheduleError(
                f"{side} opponent rating completeness is inconsistent."
            )
        if all_ratings_complete != (
            team["weighted_strength_of_schedule"] is not None
        ):
            raise OpenFootyStrengthOfScheduleError(
                f"{side} schedule-strength value contradicts evidence completeness."
            )
        for item in team["opponents"]:
            if item["team_match_id"] not in team["history_match_ids"]:
                raise OpenFootyStrengthOfScheduleError(
                    f"{side} opponent row is not linked to selected team history."
                )
            if (
                _instant(item["team_match_kickoff_utc"], "Team match kickoff")
                >= target_kickoff
            ):
                raise OpenFootyStrengthOfScheduleError(
                    f"{side} team history includes same-time or future match."
                )
            _validate_rating(
                item["opponent_strength"],
                item["opponent_team_id"],
                item["team_match_kickoff_utc"],
            )
    if detached["home_team"]["team_id"] == detached["away_team"]["team_id"]:
        raise OpenFootyStrengthOfScheduleError(
            "Home and away team identities must differ."
        )
    return detached


def adapt_openfooty_strength_of_schedule_feature(
    payload: Mapping[str, Any],
    *,
    expected_fixture_id: str,
    expected_competition_id: str,
    expected_season_id: str,
    expected_kickoff_utc: str,
    expected_home_team_id: str,
    expected_away_team_id: str,
) -> dict[str, Any]:
    """Expose validated SOS evidence only when all requested identities match exactly.

    Team IDs are compared literally. This adapter does not resolve names, aliases,
    provider namespaces, or canonical identity links.
    """
    if not all(
        isinstance(value, str) and value.strip()
        for value in (
            expected_fixture_id,
            expected_competition_id,
            expected_season_id,
            expected_kickoff_utc,
            expected_home_team_id,
            expected_away_team_id,
        )
    ):
        raise OpenFootyStrengthOfScheduleError(
            "All expected fixture and team identity fields are required."
        )
    feature = validate_openfooty_strength_of_schedule_feature(payload)
    target = feature["target_fixture"]
    expected = (
        expected_fixture_id,
        expected_competition_id,
        expected_season_id,
        expected_kickoff_utc,
    )
    actual = (
        target["fixture_id"],
        target["competition_id"],
        target["season_id"],
        target["kickoff_utc"],
    )
    if actual != expected:
        raise OpenFootyStrengthOfScheduleError(
            "Strength-of-schedule target fixture does not match selected fixture."
        )
    if (
        feature["home_team"]["team_id"] != expected_home_team_id
        or feature["away_team"]["team_id"] != expected_away_team_id
    ):
        raise OpenFootyStrengthOfScheduleError(
            "Strength-of-schedule team IDs do not match selected fixture sides."
        )
    complete = all(
        feature[side]["opponent_ratings_complete"]
        and feature[side]["weighted_strength_of_schedule"] is not None
        for side in ("home_team", "away_team")
    )
    return {
        "feature_version": feature["feature_version"],
        "target_fixture": dict(target),
        "history_policy": dict(feature["history_policy"]),
        "status": "complete" if complete else "incomplete",
        "complete": complete,
        "home": dict(feature["home_team"]),
        "away": dict(feature["away_team"]),
        "raw_feature": feature,
        "prediction_score": None,
        "prediction_probabilities": None,
        "prediction_execution_enabled": False,
        "missing_data_imputed": False,
        "weights_redistributed": False,
    }
