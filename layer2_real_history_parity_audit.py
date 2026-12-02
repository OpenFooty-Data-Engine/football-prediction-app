"""Read-only comparison of both Layer 2 profile builders over one CockroachDB snapshot."""
from __future__ import annotations

import json
from math import isfinite
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from football_repository import get_repository_seasons, get_repository_season_snapshot
from provider_neutral_profiles import build_repository_team_profiles, _canonical_standings_strength
from sportmonks_layer2 import collect_repository_team_profiles


def _id(value: Any) -> str:
    """Preserve the complete identifier, including its source namespace."""
    return str(value or "").strip()


def _date(value: Any) -> str | None:
    """Normalize only explicitly timezone-aware timestamps."""
    if value is None or value == "":
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return None
        return parsed.astimezone(timezone.utc).isoformat()
    except (TypeError, ValueError):
        return None


def _timestamp_evidence(value: Any) -> dict[str, Any]:
    raw = None if value is None else str(value)
    normalized = _date(value)
    return {
        "raw": raw,
        "timezone_status": "verified_aware" if normalized else (
            "missing" if raw is None else "timezone_unverified_or_invalid"
        ),
        "normalized_utc": normalized,
    }


def _same_number(left: Any, right: Any) -> bool:
    if left is None or right is None:
        return left is right
    # Boolean flags are not numeric match/statistic observations, even though
    # Python would coerce True/False to 1/0 during float conversion.
    if isinstance(left, bool) or isinstance(right, bool):
        return False
    try:
        left_number = float(left)
        right_number = float(right)
    except (TypeError, ValueError, OverflowError):
        return False
    return (
        isfinite(left_number)
        and __import__("math").isfinite(right_number)
        and abs(left_number - right_number) <= 1e-9
    )


def _duplicate_fixture_ids(profile: dict[str, Any]) -> list[str]:
    counts: dict[str, int] = {}
    for match in profile.get("matches") or []:
        key = _id(match.get("fixture_id"))
        if key:
            counts[key] = counts.get(key, 0) + 1
    return sorted(key for key, count in counts.items() if count > 1)


def _match_index(profile: dict[str, Any]) -> dict[str, dict[str, Any]]:
    # Ambiguous duplicate identities must not be resolved by input ordering.
    duplicates = set(_duplicate_fixture_ids(profile))
    result = {}
    for match in profile.get("matches") or []:
        key = _id(match.get("fixture_id"))
        if key and key not in duplicates:
            result[key] = match
    return result


def _compare_team(team_id: str, team_name: str, sport: dict, neutral: dict) -> dict:
    sport_duplicate_ids = _duplicate_fixture_ids(sport)
    neutral_duplicate_ids = _duplicate_fixture_ids(neutral)
    sport_matches = _match_index(sport)
    neutral_matches = _match_index(neutral)
    sport_ids, neutral_ids = set(sport_matches), set(neutral_matches)
    common = sorted(sport_ids & neutral_ids)
    field_checks = {
        "kickoff": lambda a, b: _date(a.get("date")) is not None and _date(b.get("date")) is not None and _date(a.get("date")) == _date(b.get("date")),
        "venue": lambda a, b: a.get("venue") == b.get("venue"),
        "opponent": lambda a, b: _id(a.get("opponent_id")) == _id(b.get("opponent_id")),
        "goals_for": lambda a, b: _same_number(a.get("goals_for"), b.get("goals_for")),
        "goals_against": lambda a, b: _same_number(a.get("goals_against"), b.get("goals_against")),
        "opponent_strength": lambda a, b: _same_number(a.get("opponent_strength"), b.get("opponent_strength")),
    }
    checks = {name: {"compared": 0, "matched": 0, "mismatched_fixture_ids": []} for name in field_checks}
    statistic_checks = {
        "compared": 0, "matched": 0, "mismatched": [],
        "missing_from_sportmonks": [], "missing_from_canonical": [],
    }
    for fixture_id in common:
        left, right = sport_matches[fixture_id], neutral_matches[fixture_id]
        for name, compare in field_checks.items():
            checks[name]["compared"] += 1
            if compare(left, right):
                checks[name]["matched"] += 1
            else:
                checks[name]["mismatched_fixture_ids"].append(fixture_id)
        left_stats = left.get("statistics") or {}
        right_stats = right.get("statistics") or {}
        for metric in sorted(set(left_stats) | set(right_stats)):
            statistic_checks["compared"] += 1
            if metric not in left_stats:
                statistic_checks["missing_from_sportmonks"].append({
                    "fixture_id": fixture_id, "metric": metric,
                })
            elif metric not in right_stats:
                statistic_checks["missing_from_canonical"].append({
                    "fixture_id": fixture_id, "metric": metric,
                })
            elif _same_number(left_stats[metric], right_stats[metric]):
                statistic_checks["matched"] += 1
            else:
                statistic_checks["mismatched"].append({
                    "fixture_id": fixture_id, "metric": metric,
                    "sportmonks_value": left_stats[metric],
                    "canonical_value": right_stats[metric],
                })
    return {
        "team_id": team_id,
        "team": team_name,
        "sportmonks_history_count": len(sport_matches),
        "canonical_history_count": len(neutral_matches),
        "common_fixture_count": len(common),
        "sportmonks_only_fixture_ids": sorted(sport_ids - neutral_ids),
        "canonical_only_fixture_ids": sorted(neutral_ids - sport_ids),
        "common_fixture_ids": common,
        "duplicate_fixture_ids": {
            "sportmonks": sport_duplicate_ids,
            "canonical": neutral_duplicate_ids,
        },
        "shared_match_fields": checks,
        "shared_statistics": statistic_checks,
        "sportmonks_history_diagnostics": sport.get("data_quality", {}),
        "canonical_history_diagnostics": neutral.get("data_quality", {}),
        "sportmonks_tactical_summary": sport.get("tactical_summary", {}),
        "canonical_tactical_summary": neutral.get("tactical_summary", {}),
        "sportmonks_tactical_evidence": sport.get("tactical_evidence", {}),
        "canonical_tactical_evidence": neutral.get("tactical_evidence", {}),
        "lineups_available_sportmonks": (sport.get("lineups") or {}).get("available"),
        "lineups_available_canonical": (neutral.get("lineups") or {}).get("available"),
    }



def _audit_season(database_url: str, season: dict[str, Any]) -> dict[str, Any]:
    """Audit one catalogue season; raise on incomplete or inconsistent processing."""
    season_id = str(season.get("season_id") or "").strip()
    if not season_id:
        raise ValueError("Catalogue season has no season_id.")
    snapshot = get_repository_season_snapshot(
        database_url, season_id, fixture_limit=None
    )
    team_rows = {
        str(row.get("team_id")): row
        for row in snapshot.get("teams", [])
        if row.get("team_id") is not None
    }
    team_ids = sorted(team_rows)
    fixtures = snapshot.get("fixtures") or []
    if not team_ids or not fixtures:
        raise ValueError(
            "Season snapshot must contain at least one team and one fixture."
        )

    canonical_snapshot = {
        "season_id": season_id,
        "teams": snapshot.get("teams") or [],
        "fixtures": fixtures,
        "statistics": snapshot.get("statistics") or [],
    }
    derived_strength = _canonical_standings_strength(fixtures, season_id)
    ranked_strength_ids = sorted(
        derived_strength, key=lambda value: (-derived_strength[value], value)
    )
    standings = [
        {"participant_id": _id(team_id), "position": position}
        for position, team_id in enumerate(ranked_strength_ids, start=1)
    ]
    sport_profiles = collect_repository_team_profiles(
        database_url, team_ids, season_id,
        standings=standings, season_snapshot=canonical_snapshot,
    )
    neutral_profiles = build_repository_team_profiles(
        canonical_snapshot, team_ids, season_id,
    )
    missing_sport = sorted(set(team_ids) - set(sport_profiles or {}))
    missing_neutral = sorted(set(team_ids) - set(neutral_profiles or {}))
    if missing_sport or missing_neutral:
        raise ValueError(
            "Profile builders omitted teams: "
            f"sportmonks={len(missing_sport)}, canonical={len(missing_neutral)}."
        )
    teams = [
        _compare_team(
            team_id, team_rows[team_id].get("name") or team_id,
            sport_profiles[team_id], neutral_profiles[team_id],
        )
        for team_id in team_ids
    ]
    totals = {
        "teams_compared": len(teams),
        "teams_with_ten_common_fixtures": sum(
            row["common_fixture_count"] >= 10 for row in teams
        ),
        "common_fixtures": sum(row["common_fixture_count"] for row in teams),
        "shared_match_fields_compared": sum(
            item["compared"]
            for row in teams for item in row["shared_match_fields"].values()
        ),
        "shared_match_field_matches": sum(
            item["matched"]
            for row in teams for item in row["shared_match_fields"].values()
        ),
        "shared_statistic_values_compared": sum(
            row["shared_statistics"]["compared"] for row in teams
        ),
        "shared_statistic_values_matched": sum(
            row["shared_statistics"]["matched"] for row in teams
        ),
        "teams_with_fixture_set_differences": sum(
            bool(row["sportmonks_only_fixture_ids"] or row["canonical_only_fixture_ids"])
            for row in teams
        ),
        "teams_with_shared_field_mismatches": sum(
            any(item["mismatched_fixture_ids"]
                for item in row["shared_match_fields"].values())
            for row in teams
        ),
    }
    return {
        "season": {
            "season_id": season_id,
            "season_name": season.get("name"),
            "league_id": season.get("league_id"),
            "team_rows": len(snapshot.get("teams") or []),
            "fixture_rows": len(fixtures),
            "statistics_rows": len(snapshot.get("statistics") or []),
            "fixtures_with_archived_raw_payload": sum(
                isinstance(row.get("raw_payload"), dict) for row in fixtures
            ),
        },
        "totals": totals,
        "teams": teams,
        "status": "completed",
    }


def _empty_totals() -> dict[str, int]:
    return {
        "teams_compared": 0,
        "teams_with_ten_common_fixtures": 0,
        "common_fixtures": 0,
        "shared_match_fields_compared": 0,
        "shared_match_field_matches": 0,
        "shared_statistic_values_compared": 0,
        "shared_statistic_values_matched": 0,
        "teams_with_fixture_set_differences": 0,
        "teams_with_shared_field_mismatches": 0,
    }


def _sum_totals(season_results: list[dict[str, Any]]) -> dict[str, int]:
    totals = _empty_totals()
    for result in season_results:
        for key, value in result["totals"].items():
            totals[key] += int(value)
    return totals


def main() -> int:
    database_url = os.getenv("PROVIDER_DATABASE_URL", "")
    if not database_url:
        raise SystemExit("PROVIDER_DATABASE_URL secret is missing.")
    try:
        seasons = get_repository_seasons(database_url)
    except Exception as exc:
        report = {
            "report_version": 2,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "audit_mode": "read_only",
            "database_writes": False,
            "prediction_engine_modified": False,
            "live_prediction_route_modified": False,
            "audit_status": "incomplete",
            "catalogue_seasons": None,
            "completed_seasons": 0,
            "failed_seasons": 1,
            "season_errors": [],
            "catalogue_error_type": type(exc).__name__,
            "seasons": [],
            "totals": _empty_totals(),
            "coverage": {
                "all_catalogue_seasons_processed": False,
                "fixture_scope": "unbounded_per_season",
                "failed_season_ids": [],
            },
            "consumer_scope": {
                "profile_builders_compared": [
                    "sportmonks_layer2.collect_repository_team_profiles",
                    "provider_neutral_profiles.build_repository_team_profiles",
                ],
                "application_wide_consumer_inventory": "not_completed",
            },
            "interpretation": (
                "The catalogue could not be read, so no season coverage is asserted. "
                "The audit is incomplete and must not be treated as a successful parity result."
            ),
        }
        output = Path("reports/layer2_real_history_parity")
        output.mkdir(parents=True, exist_ok=True)
        (output / "latest.json").write_text(
            json.dumps(report, indent=2, sort_keys=True, default=str) + "\\n",
            encoding="utf-8",
        )
        print(json.dumps({
            "audit_status": "incomplete",
            "catalogue_error_type": report["catalogue_error_type"],
            "report_path": str(output / "latest.json"),
        }, indent=2))
        return 2

    seasons.sort(
        key=lambda row: (
            bool(row.get("is_current")),
            str(row.get("start_date") or ""),
            str(row.get("season_id") or ""),
        ),
        reverse=True,
    )

    season_results: list[dict[str, Any]] = []
    season_errors: list[dict[str, str]] = []
    seen_season_ids: set[str] = set()
    for season in seasons:
        season_id = str(season.get("season_id") or "").strip()
        if not season_id:
            season_errors.append({
                "season_id": "",
                "error_type": "MissingSeasonId",
            })
            continue
        if season_id in seen_season_ids:
            season_errors.append({
                "season_id": season_id,
                "error_type": "DuplicateCatalogueSeasonId",
            })
            continue
        seen_season_ids.add(season_id)
        try:
            season_results.append(_audit_season(database_url, season))
        except Exception as exc:  # retain safe type only; never expose DB credentials/details
            season_errors.append({
                "season_id": season_id,
                "error_type": type(exc).__name__,
            })

    completed_ids = {
        result["season"]["season_id"] for result in season_results
    }
    failed_ids = {row["season_id"] for row in season_errors if row["season_id"]}
    unprocessed_ids = sorted(seen_season_ids - completed_ids - failed_ids)
    if unprocessed_ids:
        season_errors.extend({
            "season_id": season_id,
            "error_type": "NotProcessed",
        } for season_id in unprocessed_ids)

    complete = bool(seasons) and not season_errors and len(season_results) == len(seasons)
    report = {
        "report_version": 2,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "audit_mode": "read_only",
        "database_writes": False,
        "prediction_engine_modified": False,
        "live_prediction_route_modified": False,
        "audit_status": "completed" if complete else "incomplete",
        "catalogue_seasons": len(seasons),
        "completed_seasons": len(season_results),
        "failed_seasons": len(season_errors),
        "season_errors": season_errors,
        "seasons": [
            {
                "season": result["season"],
                "status": result["status"],
                "totals": result["totals"],
                "teams": result["teams"],
            }
            for result in season_results
        ],
        "totals": _sum_totals(season_results),
        "coverage": {
            "all_catalogue_seasons_processed": complete,
            "fixture_scope": "unbounded_per_season",
            "failed_season_ids": sorted(failed_ids),
        },
        "consumer_scope": {
            "profile_builders_compared": [
                "sportmonks_layer2.collect_repository_team_profiles",
                "provider_neutral_profiles.build_repository_team_profiles",
            ],
            "application_wide_consumer_inventory": "not_completed",
        },
        "interpretation": (
            "Every catalogue season is attempted independently. Any missing, duplicate, "
            "or failed season makes the report incomplete. Fixture snapshots are unbounded; "
            "provider-specific coverage, provenance, tactical calculations and missing "
            "fields are not forced equal or imputed. This profile-builder comparison is "
            "not a complete inventory of every Layer 2 application consumer and does not "
            "authorize live-route promotion."
        ),
    }
    output = Path("reports/layer2_real_history_parity")
    output.mkdir(parents=True, exist_ok=True)
    (output / "latest.json").write_text(
        json.dumps(report, indent=2, sort_keys=True, default=str) + "\\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "audit_status": report["audit_status"],
        "catalogue_seasons": report["catalogue_seasons"],
        "completed_seasons": report["completed_seasons"],
        "failed_seasons": report["failed_seasons"],
        "totals": report["totals"],
        "report_path": str(output / "latest.json"),
    }, indent=2))
    return 0 if complete else 2


if __name__ == "__main__":
    raise SystemExit(main())
