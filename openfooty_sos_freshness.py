"""ADP-01 freshness assessment for SoS and selected fixture evidence."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping

MAX_AGE_HOURS = 24


class OpenFootySoSFreshnessError(ValueError):
    """Freshness evidence is malformed or cannot be assessed safely."""


def _parse_utc(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip() or not value.endswith("Z"):
        raise OpenFootySoSFreshnessError(f"{field} must be an explicit UTC timestamp ending in Z")
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as error:
        raise OpenFootySoSFreshnessError(f"{field} must be ISO-8601 UTC") from error
    if parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise OpenFootySoSFreshnessError(f"{field} must be UTC")
    return parsed.astimezone(timezone.utc)


def assess_openfooty_sos_freshness(
    *,
    sos_feature: Mapping[str, Any],
    selected_fixture: Mapping[str, Any],
    assessment_time_utc: str,
) -> dict[str, Any]:
    """Recompute ages for source-fixture and schedule observations under ADP-01.

    Every required timestamp is taken from retained provenance. Precomputed
    freshness flags are not trusted as a substitute for age recomputation.
    """
    assessed_at = _parse_utc(assessment_time_utc, "assessment_time_utc")
    observations: list[tuple[str, Any]] = []

    selected_provenance = selected_fixture.get("provenance")
    if isinstance(selected_provenance, Mapping):
        observations.append(("selected_fixture_source", selected_provenance.get("retrieved_at_utc")))
    else:
        observations.append(("selected_fixture_source", None))

    schedule = selected_fixture.get("schedule_evidence")
    if isinstance(schedule, Mapping):
        observations.append(("selected_fixture_schedule", schedule.get("retrieved_at_utc")))
    else:
        observations.append(("selected_fixture_schedule", None))

    target = sos_feature.get("target_fixture")
    if isinstance(target, Mapping):
        observations.append(("sos_target_fixture_source", target.get("retrieved_at_utc")))
    else:
        observations.append(("sos_target_fixture_source", None))

    provenance_count = 0
    for side in ("home_team", "away_team"):
        team = sos_feature.get(side)
        rows = team.get("provenance") if isinstance(team, Mapping) else None
        if not isinstance(rows, list) or not rows:
            observations.append((f"{side}_history_provenance", None))
            continue
        for index, row in enumerate(rows):
            provenance_count += 1
            value = row.get("retrieved_at_utc") if isinstance(row, Mapping) else None
            observations.append((f"{side}_history_provenance[{index}]", value))
        opponents = team.get("opponents", [])
        if not isinstance(opponents, list):
            observations.append((f"{side}_opponent_provenance", None))
            continue
        for opponent_index, opponent in enumerate(opponents):
            rating = opponent.get("opponent_strength") if isinstance(opponent, Mapping) else None
            rating_rows = rating.get("provenance") if isinstance(rating, Mapping) else None
            if not isinstance(rating_rows, list) or not rating_rows:
                observations.append((f"{side}_opponent_provenance[{opponent_index}]", None))
                continue
            for record_index, row in enumerate(rating_rows):
                value = row.get("retrieved_at_utc") if isinstance(row, Mapping) else None
                observations.append((
                    f"{side}_opponent_provenance[{opponent_index}][{record_index}]",
                    value,
                ))

    missing: list[str] = []
    future: list[str] = []
    stale: list[dict[str, Any]] = []
    ages: list[float] = []
    checked = 0
    for label, raw_timestamp in observations:
        if raw_timestamp is None:
            missing.append(label)
            continue
        try:
            retrieved_at = _parse_utc(raw_timestamp, label)
        except OpenFootySoSFreshnessError:
            missing.append(label)
            continue
        age_hours = (assessed_at - retrieved_at).total_seconds() / 3600
        checked += 1
        if age_hours < 0:
            future.append(label)
        else:
            ages.append(age_hours)
            if age_hours > MAX_AGE_HOURS:
                stale.append({"observation": label, "age_hours": round(age_hours, 6)})

    if future:
        status = "future_timestamp"
    elif missing:
        status = "unknown"
    elif stale:
        status = "stale"
    else:
        status = "fresh"

    return {
        "policy": "ADP-01",
        "status": status,
        "assessment_time_utc": assessed_at.isoformat().replace("+00:00", "Z"),
        "limit_hours": MAX_AGE_HOURS,
        "observations_required": len(observations),
        "observations_checked": checked,
        "history_provenance_rows_checked": provenance_count,
        "missing_observations": missing,
        "future_observations": future,
        "stale_observations": stale,
        "maximum_observed_age_hours": round(max(ages), 6) if ages else None,
        "freshness_assessed": True,
        "feature_eligible": False,
        "writes_performed": 0,
    }
