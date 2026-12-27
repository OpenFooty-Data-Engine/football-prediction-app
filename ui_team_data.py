"""Team, competition and head-to-head derivations from verified results.

Everything here is arithmetic over rows the read-only views already expose:
catalogue rows (fixtures) and ``openfooty.v_prediction_results`` rows. Nothing is
stored, and nothing is estimated. A match only enters a record, a form strip or a
comparison when a verified scoreline exists for it, so a scheduled fixture never
counts as a 0-0.

``opponent_strength`` deliberately returns no number: strength of schedule is an
Engine contract that the app does not expose, and a locally invented rating would
be a prediction the model never produced.
"""
from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime
from typing import Any, Iterable, Mapping, Sequence

from utc_time import as_utc

HOME = "home"
AWAY = "away"
DRAW = "draw"
WIN = "win"
LOSS = "loss"
OUTCOMES = (WIN, DRAW, LOSS)

STRENGTH_OF_SCHEDULE_REASON = (
    "Strength of schedule is not exposed by the read-only views. The app does not "
    "substitute a locally computed rating for an Engine contract."
)


def _text(value: Any) -> str:
    return str(value or "").strip()


def _rows(rows: Iterable[Any] | None) -> list[dict[str, Any]]:
    return [row for row in (rows or []) if isinstance(row, Mapping)]


def _kickoff(row: Mapping[str, Any]):
    return as_utc(row.get("kickoff_utc"))


_EPOCH = datetime.min.replace(tzinfo=UTC)


def _entry_kickoff(entry: Mapping[str, Any]) -> datetime:
    return entry.get("kickoff") or _EPOCH


def team_name(row: Mapping[str, Any], side: str) -> str:
    return _text(row.get(f"{side}_team"))


def team_id(row: Mapping[str, Any], side: str) -> str:
    return _text(row.get(f"{side}_team_id"))


def side_of(row: Mapping[str, Any], team: str) -> str | None:
    """Which end of the fixture a team plays, or ``None`` when it is not involved."""
    if team_name(row, HOME) == team:
        return HOME
    if team_name(row, AWAY) == team:
        return AWAY
    return None


def opponent(row: Mapping[str, Any], team: str) -> str:
    side = side_of(row, team)
    if side is None:
        return ""
    return team_name(row, AWAY if side == HOME else HOME)


def all_teams(rows: Iterable[Any]) -> list[str]:
    names: set[str] = set()
    for row in _rows(rows):
        for side in (HOME, AWAY):
            name = team_name(row, side)
            if name:
                names.add(name)
    return sorted(names)


def team_fixtures(rows: Iterable[Any], team: str) -> list[dict[str, Any]]:
    """Every catalogue fixture a team appears in, dated first, then undated."""
    found = [row for row in _rows(rows) if side_of(row, team)]
    dated = sorted((row for row in found if _kickoff(row)), key=_kickoff)
    undated = [row for row in found if not _kickoff(row)]
    return dated + undated


def team_competitions(rows: Iterable[Any], team: str) -> list[str]:
    names = {
        _text(row.get("competition_name"))
        for row in team_fixtures(rows, team)
        if _text(row.get("competition_name"))
    }
    return sorted(names)


def team_seasons(rows: Iterable[Any], team: str) -> list[str]:
    names = {
        _text(row.get("season_name") or row.get("season_key"))
        for row in team_fixtures(rows, team)
        if _text(row.get("season_name") or row.get("season_key"))
    }
    return sorted(names, reverse=True)


def verified_score(result: Mapping[str, Any] | None) -> tuple[int, int] | None:
    """A scoreline only when both goals were recorded as integers."""
    if not isinstance(result, Mapping):
        return None
    home, away = result.get("home_score"), result.get("away_score")
    if home is None or away is None:
        return None
    try:
        return int(home), int(away)
    except (TypeError, ValueError):
        return None


def results_by_fixture(results: Iterable[Any]) -> dict[str, dict[str, Any]]:
    """The newest result row per fixture; the SQL already orders recorded_at DESC."""
    newest: dict[str, dict[str, Any]] = {}
    for row in _rows(results):
        fixture_id = _text(row.get("fixture_id"))
        if fixture_id and fixture_id not in newest:
            newest[fixture_id] = row
    return newest


def conflicting_result_fixtures(results: Iterable[Any]) -> list[str]:
    """Fixtures whose result rows disagree about the scoreline."""
    scores: dict[str, set[tuple[int, int]]] = {}
    for row in _rows(results):
        fixture_id = _text(row.get("fixture_id"))
        score = verified_score(row)
        if fixture_id and score is not None:
            scores.setdefault(fixture_id, set()).add(score)
    return sorted(fixture_id for fixture_id, found in scores.items() if len(found) > 1)


def match_entry(
    row: Mapping[str, Any],
    result: Mapping[str, Any] | None,
    team: str,
) -> dict[str, Any] | None:
    """One team's view of a fixture, only when the scoreline is verified."""
    side = side_of(row, team)
    score = verified_score(result)
    if side is None or score is None:
        return None
    goals_for, goals_against = (score if side == HOME else (score[1], score[0]))
    outcome = (
        WIN if goals_for > goals_against else LOSS if goals_for < goals_against else DRAW
    )
    return {
        "fixture_id": _text(row.get("fixture_id")),
        "kickoff": _kickoff(row),
        "competition": _text(row.get("competition_name")),
        "opponent": opponent(row, team),
        "venue": side,
        "goals_for": goals_for,
        "goals_against": goals_against,
        "outcome": outcome,
        "result_basis": _text((result or {}).get("result_basis")),
        "source_url": _text((result or {}).get("source_url")),
        "observed_at": (result or {}).get("observed_at"),
    }


def team_matches(
    rows: Iterable[Any], results: Iterable[Any], team: str
) -> list[dict[str, Any]]:
    """Verified matches for a team, newest first."""
    by_fixture = results_by_fixture(results)
    entries = [
        entry
        for row in team_fixtures(rows, team)
        if (entry := match_entry(row, by_fixture.get(_text(row.get("fixture_id"))), team))
    ]
    return sorted(entries, key=_entry_kickoff, reverse=True)


def form(matches: Sequence[Mapping[str, Any]], limit: int = 5) -> list[str]:
    return [str(match.get("outcome")) for match in list(matches)[:limit]]


def record(matches: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    played = len(matches)
    wins = sum(1 for match in matches if match.get("outcome") == WIN)
    draws = sum(1 for match in matches if match.get("outcome") == DRAW)
    losses = sum(1 for match in matches if match.get("outcome") == LOSS)
    goals_for = sum(int(match.get("goals_for") or 0) for match in matches)
    goals_against = sum(int(match.get("goals_against") or 0) for match in matches)
    return {
        "played": played,
        "wins": wins,
        "draws": draws,
        "losses": losses,
        "goals_for": goals_for,
        "goals_against": goals_against,
        "goal_difference": goals_for - goals_against,
        "goals_for_per_match": round(goals_for / played, 2) if played else None,
        "goals_against_per_match": round(goals_against / played, 2) if played else None,
        "win_share": round(wins / played, 3) if played else None,
    }


def split_home_away(matches: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        HOME: record([match for match in matches if match.get("venue") == HOME]),
        AWAY: record([match for match in matches if match.get("venue") == AWAY]),
    }


def head_to_head(
    rows: Iterable[Any],
    results: Iterable[Any],
    team_a: str,
    team_b: str,
) -> list[dict[str, Any]]:
    """Verified meetings between two teams, newest first, from either perspective."""
    if not team_a or not team_b or team_a == team_b:
        return []
    by_fixture = results_by_fixture(results)
    meetings: list[dict[str, Any]] = []
    for row in team_fixtures(rows, team_a):
        if opponent(row, team_a) != team_b:
            continue
        entry = match_entry(row, by_fixture.get(_text(row.get("fixture_id"))), team_a)
        if entry:
            meetings.append(entry)
    return sorted(meetings, key=_entry_kickoff, reverse=True)


def comparison_metrics(
    home_matches: Sequence[Mapping[str, Any]],
    away_matches: Sequence[Mapping[str, Any]],
    *,
    labels: tuple[tuple[str, str], ...] = (
        ("Played", "played"),
        ("Wins", "wins"),
        ("Draws", "draws"),
        ("Losses", "losses"),
        ("Goals for", "goals_for"),
        ("Goals against", "goals_against"),
        ("Goal difference", "goal_difference"),
        ("Goals per match", "goals_for_per_match"),
        ("Conceded per match", "goals_against_per_match"),
    ),
) -> list[dict[str, Any]]:
    """Side-by-side metrics; a side with no verified match reports ``None``."""
    home, away = record(home_matches), record(away_matches)
    # A side with no verified match has no record to compare: reporting zeros
    # would claim it played and scored nothing.
    if not home["played"]:
        home = {key: None for key in home}
    if not away["played"]:
        away = {key: None for key in away}
    rows: list[dict[str, Any]] = []
    for label, key in labels:
        left, right = home.get(key), away.get(key)
        rows.append(
            {
                "label": label,
                "home": left,
                "away": right,
                "home_unknown": left is None,
                "away_unknown": right is None,
                "comparable": left is not None and right is not None,
            }
        )
    return rows


def team_completeness(rows: Iterable[Any], team: str) -> dict[str, Any]:
    """What the catalogue holds for a team, as counts and explicit absences."""
    fixtures = team_fixtures(rows, team)
    total = len(fixtures)
    core = sum(1 for row in fixtures if row.get("core_input_status") == "core_inputs_present")
    team_stats = sum(int(row.get("team_statistic_count") or 0) > 0 for row in fixtures)
    player_stats = sum(int(row.get("player_statistic_count") or 0) > 0 for row in fixtures)
    tactics = sum(
        1
        for row in fixtures
        if (side := side_of(row, team))
        and row.get(f"{side}_tactical_profile_present")
    )
    return {
        "fixtures": total,
        "core_inputs": core,
        "team_statistics": team_stats,
        "player_statistics": player_stats,
        "tactical_profiles": tactics,
        "availability": None,  # the catalogue carries no per-team availability count
    }


def upcoming_for(
    rows: Iterable[Any],
    team: str,
    *,
    now=None,
) -> dict[str, Any]:
    """Future fixtures split into the shared 7-day window and everything later."""
    from fixture_windows import is_upcoming, split_by_kickoff

    fixtures = team_fixtures(rows, team)
    windows = split_by_kickoff(fixtures, now=now)
    return {
        "upcoming": [row for row in fixtures if is_upcoming(row, now=now)],
        "later": windows["later"],
        "undated": windows["undated"],
        "completed": windows["past"],
    }


def competition_hub(rows: Iterable[Any], competition: str) -> dict[str, Any]:
    """Fixtures, teams, seasons and coverage for one competition name."""
    fixtures = [
        row for row in _rows(rows) if _text(row.get("competition_name")) == competition
    ]
    fixtures.sort(key=lambda row: (_kickoff(row) is None, _kickoff(row) or 0))
    teams: set[str] = set()
    seasons: set[str] = set()
    for row in fixtures:
        for side in (HOME, AWAY):
            if team_name(row, side):
                teams.add(team_name(row, side))
        season = _text(row.get("season_name") or row.get("season_key"))
        if season:
            seasons.add(season)
    windows = split_windows(fixtures)
    return {
        "competition": competition,
        "fixtures": fixtures,
        "teams": sorted(teams),
        "seasons": sorted(seasons, reverse=True),
        "upcoming": windows["upcoming"],
        "later": windows["later"],
        "completed": windows["past"],
        "undated": windows["undated"],
        "core_ready": sum(
            1 for row in fixtures if row.get("core_input_status") == "core_inputs_present"
        ),
    }


def split_windows(fixtures: Sequence[Mapping[str, Any]], *, now=None) -> dict[str, list]:
    from fixture_windows import split_by_kickoff

    return split_by_kickoff(list(fixtures), now=now)


def competition_teams(rows: Iterable[Any], competition: str) -> list[str]:
    return competition_hub(rows, competition)["teams"]


def competition_options(rows: Iterable[Any]) -> list[str]:
    counts = Counter(
        _text(row.get("competition_name"))
        for row in _rows(rows)
        if _text(row.get("competition_name"))
    )
    return [name for name, _count in counts.most_common()]


def season_options(rows: Iterable[Any]) -> list[str]:
    names = {
        _text(row.get("season_name") or row.get("season_key"))
        for row in _rows(rows)
        if _text(row.get("season_name") or row.get("season_key"))
    }
    return sorted(names, reverse=True)


def opponent_strength() -> tuple[None, str]:
    """Strength of schedule is an Engine contract, not an app calculation."""
    return None, STRENGTH_OF_SCHEDULE_REASON
