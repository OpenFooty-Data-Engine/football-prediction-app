"""Fetch and normalize API-Football v3 histories into the Layer 2 profile."""
from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any
from api_football import APIFootballClient
from tactical_indicators import analyze_tactics
from form_analyzer import analyze_form, venue_rating
from availability import summarize_injuries, summarize_lineups


def _fixture_kickoff_utc(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        # Naive provider timestamps have no verified timezone. Keep them out
        # of chronological history ordering rather than silently treating them
        # as UTC.
        return None
    return parsed.astimezone(timezone.utc)





def _api_football_fixture_id(value: Any) -> str | None:
    """Normalize a positive provider-native numeric fixture ID without coercion."""
    if isinstance(value, bool) or value is None:
        return None
    text = str(value).strip()
    if not text.isdigit():
        return None
    normalized = str(int(text))
    return normalized if int(normalized) > 0 else None


def _non_negative_whole_score(value: Any) -> int | None:
    """Accept only finite, non-negative whole-number football scores."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number) or number < 0 or not number.is_integer():
        return None
    return int(number)


def _stat_map_with_diagnostics(
    rows: list[dict], team_id: int
) -> tuple[dict[str, Any], list[str], list[dict[str, Any]]]:
    """Keep unambiguous team statistics and retain source-native evidence."""
    observed: dict[str, Any] = {}
    conflicts: set[str] = set()
    provenance: list[dict[str, Any]] = []
    for row in rows or []:
        team = row.get("team") or {}
        if team.get("id") != team_id:
            continue
        for statistic in row.get("statistics") or []:
            if not isinstance(statistic, dict):
                continue
            name = statistic.get("type")
            if not isinstance(name, str) or not name.strip():
                continue
            name = name.strip()
            value = statistic.get("value")
            provenance.append({
                "provider": "api_football",
                "team_id": team_id,
                "statistic_type_raw": name,
                "raw_value": value,
            })
            if name in observed and observed[name] != value:
                conflicts.add(name)
            else:
                observed[name] = value
    for name in conflicts:
        observed.pop(name, None)
    return observed, sorted(conflicts), provenance


def _stat_map(rows: list[dict], team_id: int) -> dict[str, Any]:
    """Compatibility wrapper; conflicting duplicate metrics are excluded."""
    return _stat_map_with_diagnostics(rows, team_id)[0]


def _standings_rank_map(rows: list[dict]) -> dict[int, float]:
    """Convert API-Football's nested standings response to team-id -> normalized strength."""
    ranks: dict[int, float] = {}
    for league_row in rows or []:
        league = league_row.get("league") or {}
        for group in league.get("standings") or []:
            for entry in group:
                team_id = (entry.get("team") or {}).get("id")
                rank = entry.get("rank")
                if team_id is not None and rank is not None:
                    ranks[int(team_id)] = float(rank)
    if not ranks:
        return {}
    # Higher score means stronger table position; ranks are comparable only
    # within the single competition/season passed to this collector.
    maximum = max(ranks.values())
    return {team_id: (maximum - rank + 1) / maximum * 100 for team_id, rank in ranks.items()}


def collect_team_profile(client: APIFootballClient, team: dict, league_id: int, season: int,
                         standings: list[dict] | dict[int, float], include_match_statistics: bool = True) -> dict[str, Any]:
    team_id = int(team["id"])
    strength_map = standings if isinstance(standings, dict) else _standings_rank_map(standings)
    # API-Football supports at most 20 recent fixtures. Fetch a wider candidate
    # window so invalid/non-final rows do not prematurely shorten the latest-ten
    # eligible history. Select the ten valid results before requesting statistics.
    fixtures = client.last_fixtures(team_id, season, last=20, league_id=league_id)
    fixture_id_counts: dict[str, int] = {}
    invalid_fixture_id_count = 0
    for candidate in fixtures:
        candidate_info = candidate.get("fixture") or {}
        candidate_id = _api_football_fixture_id(candidate_info.get("id"))
        if candidate_id is None:
            invalid_fixture_id_count += 1
        else:
            fixture_id_counts[candidate_id] = fixture_id_counts.get(candidate_id, 0) + 1
    duplicate_fixture_ids = sorted(
        fixture_id for fixture_id, count in fixture_id_counts.items() if count > 1
    )
    duplicate_fixture_row_count = sum(fixture_id_counts[value] for value in duplicate_fixture_ids)

    matches = []
    invalid_score_fixture_ids: list[str] = []
    for fixture in fixtures:
        fixture_info = fixture.get("fixture") or {}
        fixture_id = _api_football_fixture_id(fixture_info.get("id"))
        if fixture_id is None or fixture_id in duplicate_fixture_ids:
            continue
        # Provider-native history must have an explicit timezone. A naive or
        # malformed kickoff cannot be safely ordered into the latest-ten window.
        if _fixture_kickoff_utc(fixture_info.get("date")) is None:
            continue
        # Keep completed competitive outcomes only; postponed, abandoned and
        # scheduled fixtures must never enter form or goals calculations.
        status = (fixture_info.get("status") or {}).get("short")
        if status not in {"FT", "AET", "PEN"}:
            continue
        teams = fixture.get("teams") or {}
        goals = fixture.get("goals") or {}
        home = teams.get("home") or {}
        away = teams.get("away") or {}
        if home.get("id") == team_id:
            is_home, opponent = True, away
        elif away.get("id") == team_id:
            is_home, opponent = False, home
        else:
            continue
        home_goals = _non_negative_whole_score(goals.get("home"))
        away_goals = _non_negative_whole_score(goals.get("away"))
        if home_goals is None or away_goals is None:
            fixture_id = fixture_info.get("id")
            invalid_score_fixture_ids.append(str(fixture_id) if fixture_id is not None else "")
            continue
        team_goals = home_goals if is_home else away_goals
        opponent_goals = away_goals if is_home else home_goals
        opponent_id = opponent.get("id")
        match = {
            "fixture_id": int(fixture_id),
            "date": fixture_info.get("date"),
            "venue": "home" if is_home else "away",
            "opponent_id": opponent_id,
            "opponent_name": opponent.get("name"),
            "goals_for": team_goals,
            "goals_against": opponent_goals,
            "opponent_strength": strength_map.get(int(opponent_id)) if opponent_id is not None else None,
            "statistics": {},
            "statistics_conflicts": [],
            "statistics_provenance": [],
        }
        matches.append(match)

    matches.sort(
        key=lambda row: _fixture_kickoff_utc(row.get("date")) or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )
    recent = matches[:10]
    if include_match_statistics:
        for match in recent:
            fixture_id = match.get("fixture_id")
            if fixture_id is None:
                continue
            stat_rows = client.fixture_statistics(int(fixture_id))
            (
                match["statistics"],
                match["statistics_conflicts"],
                match["statistics_provenance"],
            ) = _stat_map_with_diagnostics(stat_rows, team_id)
    form = analyze_form(recent)
    tactics = analyze_tactics(recent)
    try:
        injury_rows = client.injuries(team_id, season)
    except Exception:
        injury_rows = []
    availability = summarize_injuries(injury_rows)
    try:
        upcoming = client.next_fixture(team_id, season, league_id=league_id)
        upcoming_id = ((upcoming or {}).get("fixture") or {}).get("id")
        lineup_rows = client.fixture_lineups(int(upcoming_id)) if upcoming_id else []
    except Exception:
        upcoming_id, lineup_rows = None, []
    lineups = summarize_lineups(lineup_rows)
    return {
        "id": team_id,
        "name": team.get("name", f"Team {team_id}"),
        "logo": team.get("logo"),
        "matches": recent,
        "home_rating": venue_rating(recent, "home"),
        "away_rating": venue_rating(recent, "away"),
        "player_availability": availability["player_availability"],
        "playing_style": tactics["playing_style"],
        "defensive_structure": tactics["defensive_structure"],
        "attacking_approach": tactics["attacking_approach"],
        "tactical_compatibility": None,
        "form_summary": form,
        "tactical_summary": tactics,
        "availability": availability,
        "lineups": lineups,
        "upcoming_fixture_id": upcoming_id,
        "data_quality": {
            "season_id": int(season),
            "matches_returned": len(recent),
            "history_candidate_window": 20,
            "history_candidate_window_exhausted": len(fixtures) >= 20,
            "history_shortfall": max(0, 10 - len(recent)),
            "invalid_score_count": len(invalid_score_fixture_ids),
            "invalid_score_fixture_ids": invalid_score_fixture_ids,
            "invalid_fixture_id_count": invalid_fixture_id_count,
            "duplicate_fixture_ids": duplicate_fixture_ids,
            "duplicate_fixture_row_count": duplicate_fixture_row_count,
            "goals_complete": len(recent) >= 5,
            "opponent_strength_matches": sum(m.get("opponent_strength") is not None for m in recent),
            "statistics_matches": sum(bool(m.get("statistics")) for m in recent),
            "statistics_conflict_count": sum(
                len(m.get("statistics_conflicts") or []) for m in recent
            ),
            "statistics_provenance_observations": sum(
                len(m.get("statistics_provenance") or []) for m in recent
            ),
        },
    }
