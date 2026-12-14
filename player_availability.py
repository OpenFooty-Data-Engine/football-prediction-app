"""Fail-closed, evidence-based player availability scoring.

Availability is scored only when the current squad, player importance and
fixture-specific sidelined feed are all evidenced. Partial feeds stay unknown.
"""
from __future__ import annotations

from datetime import datetime
import math
from typing import Any


def assess_player_availability(evidence: dict[str, Any] | None) -> dict[str, Any]:
    """Calculate importance-weighted availability (0-100), or preserve unknown.

    Expected evidence:
      roster_complete: bool explicitly asserted by the source
      squad_players: complete list of {player_id, status, importance}
      source: provenance label
      fixture_id: exact fixture identity
    """
    evidence = evidence if isinstance(evidence, dict) else {}
    players = evidence.get("squad_players")
    if evidence.get("roster_complete") is not True:
        return {
            "score": None,
            "status": "unknown",
            "reason": evidence.get("reason") or "The provider has not confirmed a complete squad roster.",
            "source": evidence.get("source"),
            "fixture_id": evidence.get("fixture_id"),
            "players_assessed": 0,
        }
    if not isinstance(players, list) or not players:
        return {
            "score": None,
            "status": "unknown",
            "reason": "A complete, non-empty player list was not supplied.",
            "source": evidence.get("source"),
            "fixture_id": evidence.get("fixture_id"),
            "players_assessed": 0,
        }

    seen: set[str] = set()
    weighted_available = 0.0
    total_importance = 0.0
    for player in players:
        if not isinstance(player, dict):
            return _unknown(evidence, "A player record is malformed.", len(seen))
        player_id = player.get("player_id")
        if player_id is None or str(player_id).strip() == "":
            return _unknown(evidence, "A player record has no stable player ID.", len(seen))
        player_id = str(player_id)
        if player_id in seen:
            return _unknown(evidence, "Duplicate player IDs make the roster ambiguous.", len(seen))
        seen.add(player_id)

        status = player.get("status")
        if status not in {"available", "unavailable"}:
            return _unknown(evidence, "At least one player's availability status is unknown.", len(seen))
        importance = player.get("importance")
        if isinstance(importance, bool) or not isinstance(importance, (int, float)):
            return _unknown(evidence, "At least one player lacks an evidenced importance weight.", len(seen))
        importance = float(importance)
        if not 0.0 <= importance <= 100.0:
            return _unknown(evidence, "Player importance weights must be between 0 and 100.", len(seen))
        total_importance += importance
        if status == "available":
            weighted_available += importance

    if total_importance <= 0:
        return _unknown(evidence, "Total player-importance weight must be greater than zero.", len(seen))

    return {
        "score": round(weighted_available / total_importance * 100.0, 1),
        "status": "scored",
        "reason": "Calculated from a complete roster, known player statuses and evidenced importance weights.",
        "source": evidence.get("source"),
        "fixture_id": evidence.get("fixture_id"),
        "players_assessed": len(seen),
        "importance_weight_total": round(total_importance, 2),
        "formula": "100 × available-player importance / total squad importance",
    }


def _unknown(evidence: dict[str, Any], reason: str, count: int) -> dict[str, Any]:
    return {
        "score": None,
        "status": "unknown",
        "reason": reason,
        "source": evidence.get("source"),
        "fixture_id": evidence.get("fixture_id"),
        "players_assessed": count,
    }


def _strict_positive_id(value: Any) -> int | None:
    """Parse provider identity without accepting booleans or fractional coercion."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, str) and value.strip().isdigit():
        parsed = int(value.strip())
        return parsed if parsed > 0 else None
    return None


def _availability_date(value: Any):
    if value is None or str(value).strip() == "":
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date()
    except (TypeError, ValueError):
        return None


def _minutes_value(value: Any) -> float | None:
    if isinstance(value, dict):
        for key in ("total", "minutes", "value"):
            if key in value:
                value = value[key]
                break
    if isinstance(value, bool):
        return None
    try:
        minutes = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(minutes) or minutes < 0:
        return None
    return minutes


def build_sportmonks_availability_evidence(
    *,
    squad_rows: Any,
    sidelined_rows: Any,
    sidelined_feed_available: bool,
    team_id: int,
    season_id: int,
    fixture_id: int | str,
    kickoff: Any,
) -> dict[str, Any]:
    """Build evidence from the current extended squad and season player statistics.

    The extended squad endpoint supplies an explicit in_squad flag. Its nested
    season statistics provide minutes played (type_id 119), used as the
    importance proxy. Fixture-specific sidelined records determine status.
    Incomplete, conflicting or out-of-season data remains unknown.
    """
    parsed_team_id = _strict_positive_id(team_id)
    parsed_season_id = _strict_positive_id(season_id)
    base = {
        "source": "sportmonks",
        "fixture_id": fixture_id,
        "team_id": parsed_team_id,
        "season_id": parsed_season_id,
        "roster_complete": False,
        "sidelined_feed_available": bool(sidelined_feed_available),
        "injury_data_available": bool(sidelined_feed_available),
        "reported_sidelined": list(sidelined_rows) if sidelined_feed_available and isinstance(sidelined_rows, list) else None,
        "reported_unavailable_count": len(sidelined_rows) if sidelined_feed_available and isinstance(sidelined_rows, list) else None,
        "squad_rows_received": len(squad_rows) if isinstance(squad_rows, list) else 0,
        "reported_sidelined_count": len(sidelined_rows) if sidelined_feed_available and isinstance(sidelined_rows, list) else None,
    }

    diagnostics: dict[str, Any] = {
        "current_squad_rows_seen": 0,
        "not_current_squad_rows_seen": 0,
        "not_current_squad_players": [],
        "matching_team_season_statistics_rows": 0,
        "players_without_season_statistics": [],
        "players_with_multiple_season_statistics_rows": [],
        "players_with_minutes_detail": 0,
        "players_with_zero_minutes_inferred": [],
        "players_missing_minutes_detail": [],
        "player_statistic_values": [],
        "minutes_type_ids_seen": [],
        "sample_detail_shapes": [],
    }

    def unknown(reason: str, **extra: Any) -> dict[str, Any]:
        return {**base, **diagnostics, "reason": reason, **extra}

    if parsed_team_id is None or parsed_season_id is None:
        return unknown("The requested team or season ID is invalid.")
    if not isinstance(squad_rows, list) or not squad_rows:
        return unknown("The extended squad endpoint returned no player list.")
    for squad_row in squad_rows:
        if not isinstance(squad_row, dict) or not isinstance(squad_row.get("in_squad"), bool):
            return unknown("An extended squad row is missing its explicit in_squad status.")
        if squad_row["in_squad"]:
            diagnostics["current_squad_rows_seen"] += 1
            squad_stats = squad_row.get("statistics")
            if isinstance(squad_stats, dict):
                squad_stats = squad_stats.get("data")
            matching_rows = []
            if isinstance(squad_stats, list):
                for squad_stat in squad_stats:
                    if not isinstance(squad_stat, dict):
                        continue
                    try:
                        matches_team = _strict_positive_id(squad_stat.get("team_id")) == parsed_team_id
                        matches_season = _strict_positive_id(squad_stat.get("season_id")) == parsed_season_id
                    except (TypeError, ValueError):
                        continue
                    if matches_team and matches_season:
                        matching_rows.append(squad_stat)
            diagnostics["matching_team_season_statistics_rows"] += len(matching_rows)
            player_identity = {
                "player_id": squad_row.get("id"),
                "player_name": squad_row.get("display_name") or squad_row.get("name") or squad_row.get("common_name"),
            }
            if not matching_rows:
                diagnostics["players_without_season_statistics"].append(player_identity)
            elif len(matching_rows) > 1:
                diagnostics["players_with_multiple_season_statistics_rows"].append({
                    **player_identity, "matching_rows": len(matching_rows)
                })
        else:
            diagnostics["not_current_squad_rows_seen"] += 1
            diagnostics["not_current_squad_players"].append({
                "player_id": squad_row.get("id"),
                "player_name": squad_row.get("display_name") or squad_row.get("name") or squad_row.get("common_name"),
            })
    if not sidelined_feed_available:
        return unknown("The exact fixture response did not confirm that the sidelined feed was supplied.")
    if not isinstance(sidelined_rows, list):
        return unknown("The fixture sidelined response was not a verifiable list.")

    kickoff_date = _availability_date(kickoff)
    if kickoff_date is None:
        return unknown("The selected fixture kickoff date is missing or invalid.")

    current_players: dict[str, dict[str, Any]] = {}
    for row in squad_rows:
        if not isinstance(row, dict) or not isinstance(row.get("in_squad"), bool):
            return unknown("An extended squad row is missing its explicit in_squad status.")
        if row["in_squad"] is False:
            continue
        parsed_player_id = _strict_positive_id(row.get("id"))
        if parsed_player_id is None:
            return unknown("A current-squad player has no valid player ID.")
        player_id = str(parsed_player_id)
        if player_id in current_players:
            return unknown("Duplicate player IDs make the current squad ambiguous.")

        statistics = row.get("statistics")
        if isinstance(statistics, dict):
            statistics = statistics.get("data")
        if not isinstance(statistics, list):
            return unknown("Season player statistics are missing for a current-squad player.")
        matching_statistics = []
        for statistic in statistics:
            if not isinstance(statistic, dict):
                continue
            try:
                statistic_team_id = _strict_positive_id(statistic.get("team_id"))
                statistic_season_id = _strict_positive_id(statistic.get("season_id"))
            except (TypeError, ValueError):
                continue
            if statistic_team_id == parsed_team_id and statistic_season_id == parsed_season_id:
                matching_statistics.append(statistic)
        if len(matching_statistics) != 1:
            return unknown("A current-squad player does not have exactly one matching team-season statistic row.")
        statistic = matching_statistics[0]
        if statistic.get("player_id") is None:
            return unknown("A team-season statistic row has no player ID.")
        statistic_player_id = _strict_positive_id(statistic.get("player_id"))
        if statistic_player_id is None:
            return unknown("A player-statistic row has an invalid player ID.")
        if statistic_player_id != parsed_player_id:
            return unknown("A player-statistic row belongs to a different player.")
        if statistic.get("has_values") is False:
            # Sportmonks explicitly marks a player statistic row with
            # has_values=false when the player has no statistics for the
            # selected season. This is direct evidence of zero minutes.
            player_name = row.get("display_name") or row.get("name") or row.get("common_name")
            diagnostics["players_with_zero_minutes_inferred"].append({
                "player_id": int(player_id),
                "player_name": player_name,
                "minutes_evidence_method": "sportmonks_has_values_false_no_season_statistics",
                "appearances_total": 0,
                "bench_appearances_total": None,
            })
            current_players[player_id] = {
                "player_id": int(player_id),
                "player_name": player_name,
                "minutes_played": 0.0,
                "minutes_evidence_method": "sportmonks_has_values_false_no_season_statistics",
            }
            continue

        details = statistic.get("details")
        if isinstance(details, dict):
            details = details.get("data")
        if not isinstance(details, list):
            return unknown("Season player-statistic details are missing.")
        minutes_detail = None
        appearances_detail = None
        bench_detail = None
        player_type_ids = []
        for detail in details:
            if not isinstance(detail, dict):
                continue
            detail_type_id = detail.get("type_id")
            if detail_type_id is None and isinstance(detail.get("type"), dict):
                detail_type_id = detail["type"].get("id")
            if len(diagnostics["sample_detail_shapes"]) < 5:
                diagnostics["sample_detail_shapes"].append({
                    "keys": sorted(detail.keys()),
                    "type_id": detail_type_id,
                    "value_type": type(detail.get("value")).__name__,
                })
            try:
                parsed_type_id = int(detail_type_id)
                if parsed_type_id in {119, 321, 322, 323}:
                    diagnostics["player_statistic_values"].append({
                        "player_id": int(player_id),
                        "type_id": parsed_type_id,
                        "value": detail.get("value"),
                    })
                if parsed_type_id not in diagnostics["minutes_type_ids_seen"]:
                    diagnostics["minutes_type_ids_seen"].append(parsed_type_id)
                player_type_ids.append(parsed_type_id)
                if parsed_type_id == 119:
                    minutes_detail = detail
                elif parsed_type_id == 321:
                    appearances_detail = detail
                elif parsed_type_id == 323:
                    bench_detail = detail
            except (TypeError, ValueError):
                continue
        minutes_evidence_method = "sportmonks_minutes_played_type_119"
        if minutes_detail is not None:
            diagnostics["players_with_minutes_detail"] += 1
            minutes = _minutes_value(minutes_detail.get("value"))
            if minutes is None:
                return unknown("A player's minutes-played value is invalid.")
        else:
            appearances = _minutes_value(appearances_detail.get("value")) if appearances_detail is not None else None
            bench_appearances = _minutes_value(bench_detail.get("value")) if bench_detail is not None else None
            if appearances_detail is not None and appearances == 0:
                minutes = 0.0
                minutes_evidence_method = "zero_appearances_type_321"
            elif appearances_detail is None and bench_appearances is not None and bench_appearances > 0:
                # Sportmonks exposes appearances (321) and bench starts (323)
                # as separate season totals. A player with recorded bench
                # appearances but no appearance record has not entered play.
                minutes = 0.0
                minutes_evidence_method = "bench_appearances_without_playing_appearances"
            else:
                diagnostics["players_missing_minutes_detail"].append({
                    "player_id": int(player_id),
                    "player_name": row.get("display_name") or row.get("name") or row.get("common_name"),
                    "detail_type_ids": player_type_ids[:20],
                    "appearances_total": appearances,
                    "bench_appearances_total": bench_appearances,
                })
                return unknown("Minutes-played evidence is missing and zero appearances cannot be established.")
            diagnostics["players_with_zero_minutes_inferred"].append({
                "player_id": int(player_id),
                "player_name": row.get("display_name") or row.get("name") or row.get("common_name"),
                "minutes_evidence_method": minutes_evidence_method,
                "appearances_total": appearances,
                "bench_appearances_total": bench_appearances,
            })
        current_players[player_id] = {
            "player_id": int(player_id),
            "player_name": row.get("display_name") or row.get("name") or row.get("common_name"),
            "minutes_played": minutes,
            "minutes_evidence_method": minutes_evidence_method,
        }

    if not current_players:
        return unknown("The extended squad response contains no players marked in_squad.")

    max_minutes = max((row["minutes_played"] for row in current_players.values()), default=0.0)
    if max_minutes <= 0:
        return unknown("No positive season minutes are available to establish player importance.")

    unavailable_ids: set[str] = set()
    for row in sidelined_rows:
        if not isinstance(row, dict):
            return unknown("A sidelined record is malformed.")
        player_id_value = row.get("player_id")
        if player_id_value is None:
            return unknown("A sidelined record has no stable player ID.")
        parsed_sidelined_player_id = _strict_positive_id(player_id_value)
        if parsed_sidelined_player_id is None:
            return unknown("A sidelined record has an invalid player ID.")
        player_id = str(parsed_sidelined_player_id)
        if player_id not in current_players:
            return unknown("A sidelined player is absent from the current squad.")
        row_fixture_id = row.get("fixture_id")
        if row_fixture_id is not None and str(row_fixture_id) != str(fixture_id):
            return unknown("A sidelined record belongs to a different fixture.")
        row_season_id = row.get("season_id")
        if row_season_id is not None:
            parsed_row_season_id = _strict_positive_id(row_season_id)
            if parsed_row_season_id is None:
                return unknown("A sidelined record has an invalid season ID.")
            if parsed_row_season_id != parsed_season_id:
                return unknown("A sidelined record belongs to a different season.")
        row_team = row.get("team_id")
        if row_team is not None:
            parsed_row_team_id = _strict_positive_id(row_team)
            if parsed_row_team_id is None:
                return unknown("A sidelined record has an invalid team ID.")
            if parsed_row_team_id != parsed_team_id:
                return unknown("A sidelined record belongs to a different team.")

        start_date = _availability_date(row.get("start_date"))
        if start_date is None:
            return unknown("A sidelined record has no valid absence start date.")
        if start_date > kickoff_date:
            continue

        completed_value = row.get("completed")
        if isinstance(completed_value, bool):
            completed = completed_value
        elif str(completed_value).strip().casefold() in {"true", "1", "yes"}:
            completed = True
        elif str(completed_value).strip().casefold() in {"false", "0", "no"}:
            completed = False
        else:
            return unknown("A sidelined record has no verifiable completed status.")

        end_raw = row.get("end_date")
        end_date = _availability_date(end_raw) if end_raw not in (None, "") else None
        if end_raw not in (None, "") and end_date is None:
            return unknown("A sidelined record has an invalid absence end date.")

        if completed:
            if end_date is None:
                return unknown("A completed sidelined record is missing its return date.")
            if end_date >= kickoff_date:
                unavailable_ids.add(player_id)
        else:
            if end_date is not None and end_date < kickoff_date:
                return unknown("A pending absence has an expected end date before kickoff; return status is uncertain.")
            unavailable_ids.add(player_id)

    squad_players = []
    for player_id, row in current_players.items():
        minutes = row["minutes_played"]
        squad_players.append({
            "player_id": row["player_id"],
            "player_name": row["player_name"],
            "status": "unavailable" if player_id in unavailable_ids else "available",
            "importance": round(minutes / max_minutes * 100.0, 2),
            "minutes_played": minutes,
            "minutes_evidence_method": row["minutes_evidence_method"],
        })

    return {
        **base,
        "roster_complete": True,
        "squad_players": squad_players,
        **diagnostics,
        "players_assessed": len(squad_players),
        "current_squad_players": len(current_players),
        "importance_method": "current_squad_season_minutes_played_relative_to_squad_max",
        "reason": "Current extended squad, matching team-season minutes and exact-fixture sidelined feed passed identity and date checks.",
    }


def build_squad_fetch_diagnostics(
    existing: dict[str, Any] | None,
    evidence: dict[str, Any] | None,
    assessment: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return a final squad diagnostic synchronized with scored evidence."""
    result = dict(existing) if isinstance(existing, dict) else {}
    evidence = evidence if isinstance(evidence, dict) else {}
    assessment = assessment if isinstance(assessment, dict) else {}
    fields = (
        "roster_complete",
        "current_squad_rows_seen",
        "not_current_squad_rows_seen",
        "not_current_squad_players",
        "players_assessed",
        "matching_team_season_statistics_rows",
        "players_without_season_statistics",
        "players_with_multiple_season_statistics_rows",
        "players_with_minutes_detail",
        "players_with_zero_minutes_inferred",
        "minutes_type_ids_seen",
        "players_missing_minutes_detail",
        "player_statistic_values",
        "sample_detail_shapes",
        "importance_method",
        "sidelined_feed_available",
        "reported_sidelined_count",
        "reason",
    )
    for field in fields:
        if field in evidence:
            output_field = "current_squad_players" if field == "current_squad_rows_seen" else field
            result[output_field] = evidence[field]
    result["availability_score"] = assessment.get("score")
    result["availability_status"] = assessment.get("status", "unknown")
    return result


# --- Three-branch availability rule (D3-D6) ---------------------------------

P_MISS = {
    "suspended": 1.0,
    "ruled_out": 1.0,
    "starter_out_of_squad": 1.0,
    "doubtful": 0.5,
    "probable": 0.25,
    "starter_on_bench": 0.25,
    "in_xi": 0.0,
    "available": 0.0,
    "unverified_rumour": 0.0,
}
P_MISS_VERSION = "unfitted_default"
IMPORTANCE_MATCHES = 10
FRESHNESS_HOURS = 72
LEAGUE_AVERAGE_AVAILABILITY = 90.0
GOALKEEPER_MULTIPLIER = 1.5
KEY_PLAYER_MULTIPLIER = 1.25
MAX_KEY_PLAYERS = 3


def availability_from_sums(miss_weighted: float, importance_sum: float) -> float:
    """100 × (1 - Σ importance·p_miss / Σ importance), rounded to one decimal."""
    if not math.isfinite(importance_sum) or importance_sum <= 0:
        raise ValueError("total player importance must be greater than zero")
    if not math.isfinite(miss_weighted) or miss_weighted < 0:
        raise ValueError("weighted miss probability must be a non-negative number")
    return round(100.0 * (1.0 - miss_weighted / importance_sum), 1)


def player_importance(minutes_last_ten: Any, *, matches: int = IMPORTANCE_MATCHES) -> float:
    """Share of available minutes: minutes / (90 × matches)."""
    try:
        minutes = float(minutes_last_ten)
    except (TypeError, ValueError):
        raise ValueError("minutes_last_ten must be a number") from None
    if not math.isfinite(minutes) or minutes < 0 or minutes > 90 * matches:
        raise ValueError("minutes_last_ten must be between 0 and 90 × matches")
    return minutes / (90.0 * matches)


def score_availability(
    players: Any, *, version: str = "V1", key_players: Any = ()
) -> dict[str, Any]:
    """Importance-weighted availability for one side, with the D5 multipliers."""
    if version not in {"V1", "V2"}:
        raise ValueError("availability version must be V1 or V2")
    if not isinstance(players, list) or not players:
        raise ValueError("players must be a non-empty list")
    key_ids = [str(player) for player in (key_players or ())][:MAX_KEY_PLAYERS]
    total = 0.0
    miss_weighted = 0.0
    flags: list[str] = []
    for player in players:
        if not isinstance(player, dict):
            raise ValueError("a player record is malformed")
        status = player.get("status")
        if status not in P_MISS:
            raise ValueError(f"unsupported availability status: {status!r}")
        importance = player_importance(player.get("minutes_last_ten"))
        if version == "V2":
            if player.get("is_goalkeeper"):
                importance *= GOALKEEPER_MULTIPLIER
            if str(player.get("player_id")) in key_ids:
                importance *= KEY_PLAYER_MULTIPLIER
        if status == "unverified_rumour":
            flags.append(f"UNVERIFIED_RUMOUR:{player.get('player_id')}")
        total += importance
        miss_weighted += importance * P_MISS[status]
    return {
        "availability": availability_from_sums(miss_weighted, total),
        "importance_sum": round(total, 6),
        "miss_weighted": round(miss_weighted, 6),
        "players": len(players),
        "version": version,
        "p_miss_version": P_MISS_VERSION,
        "flags": flags,
    }


def _availability_instant(value: Any) -> datetime | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo is not None else None


def resolve_side_availability(
    side: Any, *, as_of_utc: Any, version: str = "V1"
) -> dict[str, Any]:
    """Resolve one side to computed availability, or to a missing/stale/invalid basis."""
    as_of = _availability_instant(as_of_utc)
    if as_of is None:
        raise ValueError("as_of_utc must be a timezone-aware timestamp")
    if not isinstance(side, dict):
        return {"availability": None, "basis": "missing", "flags": [], "reason": "no availability evidence"}
    published = _availability_instant(side.get("as_of_utc") or side.get("published_at"))
    players = side.get("players")
    if published is None or not players:
        return {"availability": None, "basis": "missing", "flags": [], "reason": "no timestamped player news"}
    age_hours = (as_of - published).total_seconds() / 3600.0
    if age_hours > FRESHNESS_HOURS:
        return {"availability": None, "basis": "stale", "flags": ["STALE"], "reason": f"news is {age_hours:.1f} h old"}
    try:
        scored = score_availability(players, version=version, key_players=side.get("key_players") or ())
    except (ValueError, TypeError, KeyError) as error:
        return {"availability": None, "basis": "invalid", "flags": ["INVALID_AVAILABILITY"], "reason": str(error)}
    return {"availability": scored["availability"], "basis": "computed", "flags": scored["flags"], "detail": scored}


def availability_difference(
    home: Any,
    away: Any,
    *,
    as_of_utc: Any,
    league_average: float = LEAGUE_AVERAGE_AVAILABILITY,
    version: str = "V1",
    weight: float = 0.05,
) -> dict[str, Any]:
    """The D3 three branches for the availability term (never redistributes the weight)."""
    home_side = resolve_side_availability(home, as_of_utc=as_of_utc, version=version)
    away_side = resolve_side_availability(away, as_of_utc=as_of_utc, version=version)
    flags = list(home_side["flags"]) + list(away_side["flags"])
    home_known = home_side["basis"] == "computed"
    away_known = away_side["basis"] == "computed"
    if not home_known and not away_known:
        return {
            "term": 0.0,
            "home": home_side,
            "away": away_side,
            "basis": "unknown_both",
            "flags": ["UNKNOWN_BOTH"],
            "availability_included": True,
        }
    if not home_known:
        home_side = {**home_side, "availability": league_average, "basis": "league_average"}
        flags.append("home:IMPUTED")
    if not away_known:
        away_side = {**away_side, "availability": league_average, "basis": "league_average"}
        flags.append("away:IMPUTED")
    return {
        "term": weight * (home_side["availability"] - away_side["availability"]),
        "home": home_side,
        "away": away_side,
        "basis": "computed" if (home_known and away_known) else "imputed",
        "flags": sorted(set(flags)),
        "availability_included": True,
    }
