"""Global search over destinations, fixtures, teams, competitions and records.

Pure functions over plain rows so the ranking is unit-tested without a runtime.
The page renders the results; this module decides what matches, what it is called
and where it goes. Every result carries a human description: a bare list of team
names is not a search result a reader can choose between.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any
from urllib.parse import quote_plus

from navigation_registry import PAGES, PageSpec

RESULT_LIMIT = 40
PER_KIND_LIMIT = 10


def _text(value: object) -> str:
    return str(value or "").strip()


def _terms(query: str) -> list[str]:
    return [term for term in _text(query).casefold().split() if term]


def _score(haystack: str, terms: Sequence[str]) -> int:
    """Every term must appear; prefix and word-start matches rank higher."""
    text = haystack.casefold()
    words = text.replace("/", " ").replace("-", " ").split()
    score = 0
    for term in terms:
        if text.startswith(term):
            score += 5
        elif any(word.startswith(term) for word in words):
            score += 3
        elif term in text:
            score += 1
        else:
            return 0
    return score


def _result(kind: str, title: str, description: str, href: str, *, meta: str = "", score: int = 0) -> dict:
    return {
        "kind": kind,
        "title": title,
        "description": description,
        "href": href,
        "meta": meta,
        "score": score,
    }


def search_pages(query: str, *, pages: Iterable[PageSpec] = PAGES) -> list[dict]:
    terms = _terms(query)
    if not terms:
        return []
    results = []
    for page in pages:
        haystack = " ".join((page.title, page.workspace, page.description, *page.keywords))
        score = _score(haystack, terms)
        if score:
            results.append(
                _result("Page", page.title, page.description, page.href, meta=page.workspace, score=score)
            )
    return sorted(results, key=lambda item: (-item["score"], item["title"]))


def _fixture_href(fixture_id: str) -> str:
    return f"/Match_Centre?fixture={quote_plus(fixture_id)}"


def fixture_description(row: Mapping[str, Any]) -> str:
    home = _text(row.get("home_team")) or "Home team unknown"
    away = _text(row.get("away_team")) or "Away team unknown"
    competition = _text(row.get("competition_name")) or "Competition unknown"
    kickoff = _text(row.get("kickoff_utc")) or "kick-off unknown"
    status = _text(row.get("core_input_status"))
    readiness = {
        "core_inputs_present": "core inputs present",
        "core_inputs_missing": "core inputs missing",
    }.get(status, "readiness unknown")
    return f"{home} vs {away} · {competition} · {kickoff} · {readiness}"


def search_fixtures(
    query: str, rows: Iterable[Mapping[str, Any]] | None, *, limit: int = PER_KIND_LIMIT
) -> list[dict]:
    terms = _terms(query)
    if not terms:
        return []
    results = []
    for row in rows or []:
        if not isinstance(row, Mapping):
            continue
        home = _text(row.get("home_team"))
        away = _text(row.get("away_team"))
        competition = _text(row.get("competition_name"))
        fixture_id = _text(row.get("fixture_id"))
        haystack = " ".join((home, away, competition, fixture_id))
        score = _score(haystack, terms)
        if not score:
            continue
        title = f"{home or 'Unknown'} vs {away or 'Unknown'}"
        results.append(
            _result(
                "Fixture",
                title,
                fixture_description(row),
                _fixture_href(fixture_id) if fixture_id else "/Upcoming_Fixtures",
                meta=_text(row.get("kickoff_utc"))[:16],
                score=score,
            )
        )
    results.sort(key=lambda item: (-item["score"], item["meta"] or "~", item["title"]))
    return results[:limit]


def _team_rows(rows: Iterable[Mapping[str, Any]] | None) -> dict[str, dict[str, Any]]:
    teams: dict[str, dict[str, Any]] = {}
    for row in rows or []:
        if not isinstance(row, Mapping):
            continue
        for side in ("home", "away"):
            name = _text(row.get(f"{side}_team"))
            if not name:
                continue
            entry = teams.setdefault(
                name,
                {
                    "name": name,
                    "team_id": _text(row.get(f"{side}_team_id")),
                    "fixtures": 0,
                    "competitions": set(),
                },
            )
            entry["fixtures"] += 1
            competition = _text(row.get("competition_name"))
            if competition:
                entry["competitions"].add(competition)
    return teams


def search_teams(
    query: str, rows: Iterable[Mapping[str, Any]] | None, *, limit: int = PER_KIND_LIMIT
) -> list[dict]:
    terms = _terms(query)
    if not terms:
        return []
    results = []
    for team in _team_rows(rows).values():
        competitions = sorted(team["competitions"])
        haystack = " ".join((team["name"], *competitions))
        score = _score(haystack, terms)
        if not score:
            continue
        fixture_count = team["fixtures"]
        description = (
            f"{fixture_count} fixture{'s' if fixture_count != 1 else ''} in this "
            f"catalogue · {', '.join(competitions) or 'competition unknown'}"
        )
        results.append(
            _result(
                "Team",
                team["name"],
                description,
                f"/Teams?team={quote_plus(team['name'])}",
                meta="Team profile",
                score=score,
            )
        )
    results.sort(key=lambda item: (-item["score"], item["title"]))
    return results[:limit]


def competition_rows(rows: Iterable[Mapping[str, Any]] | None) -> dict[str, dict[str, Any]]:
    competitions: dict[str, dict[str, Any]] = {}
    for row in rows or []:
        if not isinstance(row, Mapping):
            continue
        name = _text(row.get("competition_name"))
        if not name:
            continue
        entry = competitions.setdefault(
            name,
            {
                "name": name,
                "competition_id": _text(row.get("competition_id")),
                "competition_key": _text(row.get("competition_key")),
                "seasons": set(),
                "fixtures": 0,
                "teams": set(),
            },
        )
        entry["fixtures"] += 1
        season = _text(row.get("season_name")) or _text(row.get("season_key"))
        if season:
            entry["seasons"].add(season)
        for side in ("home", "away"):
            team = _text(row.get(f"{side}_team"))
            if team:
                entry["teams"].add(team)
    return competitions


def search_competitions(
    query: str, rows: Iterable[Mapping[str, Any]] | None, *, limit: int = PER_KIND_LIMIT
) -> list[dict]:
    terms = _terms(query)
    if not terms:
        return []
    results = []
    for competition in competition_rows(rows).values():
        seasons = sorted(competition["seasons"], reverse=True)
        haystack = " ".join((competition["name"], *seasons))
        score = _score(haystack, terms)
        if not score:
            continue
        description = (
            f"{competition['fixtures']} fixtures · "
            f"{len(competition['teams'])} teams · "
            f"{seasons[0] if seasons else 'season unknown'}"
        )
        results.append(
            _result(
                "Competition",
                competition["name"],
                description,
                f"/Competitions?competition={quote_plus(competition['name'])}",
                meta="Competition hub",
                score=score,
            )
        )
    results.sort(key=lambda item: (-item["score"], item["title"]))
    return results[:limit]


def _record_label(record: Mapping[str, Any]) -> str:
    home = _text(record.get("home_team") or record.get("home_team_name"))
    away = _text(record.get("away_team") or record.get("away_team_name"))
    if home or away:
        return f"{home or 'Unknown'} vs {away or 'Unknown'}"
    return _text(record.get("fixture_id")) or "Unknown fixture"


def search_predictions(
    query: str,
    records: Iterable[Mapping[str, Any]] | None,
    *,
    limit: int = PER_KIND_LIMIT,
) -> list[dict]:
    terms = _terms(query)
    if not terms:
        return []
    seen: set[str] = set()
    results = []
    for record in records or []:
        if not isinstance(record, Mapping):
            continue
        fixture_id = _text(record.get("fixture_id"))
        if not fixture_id or fixture_id in seen:
            continue
        label = _record_label(record)
        competition = _text(record.get("competition_name") or record.get("competition"))
        stage = _text(record.get("stage"))
        predicted = _text(record.get("predicted_at_utc"))
        haystack = " ".join((label, competition, fixture_id, stage))
        score = _score(haystack, terms)
        if not score:
            continue
        seen.add(fixture_id)
        description = " · ".join(
            part
            for part in (
                competition,
                f"latest stage {stage}" if stage else "",
                f"predicted {predicted}" if predicted else "",
            )
            if part
        ) or "Stored forecast stage"
        results.append(
            _result(
                "Prediction",
                label,
                description,
                f"/Prediction_Lab?fixture={quote_plus(fixture_id)}",
                meta="Stored forecast",
                score=score,
            )
        )
    results.sort(key=lambda item: (-item["score"], item["title"]))
    return results[:limit]


def search_all(
    query: str,
    *,
    fixtures: Iterable[Mapping[str, Any]] | None = None,
    records: Iterable[Mapping[str, Any]] | None = None,
    limit: int = RESULT_LIMIT,
) -> list[dict]:
    """Pages first (cheap), then teams, competitions, fixtures and predictions."""
    if not _terms(query):
        return []
    results: list[dict] = []
    results.extend(search_pages(query))
    results.extend(search_teams(query, fixtures))
    results.extend(search_competitions(query, fixtures))
    results.extend(search_fixtures(query, fixtures))
    results.extend(search_predictions(query, records))
    return results[:limit]


def group_results(results: Iterable[Mapping[str, Any]]) -> dict[str, list[dict]]:
    """Group results by kind in a stable presentation order."""
    order = ("Page", "Team", "Competition", "Fixture", "Prediction")
    grouped: dict[str, list[dict]] = {kind: [] for kind in order}
    for result in results:
        grouped.setdefault(str(result.get("kind") or "Other"), []).append(dict(result))
    return {kind: items for kind, items in grouped.items() if items}


def describe_result(result: Mapping[str, Any]) -> str:
    """One line for a result row: kind, description and optional meta."""
    kind = _text(result.get("kind")) or "Result"
    description = _text(result.get("description"))
    meta = _text(result.get("meta"))
    return f"{kind} · {description}" + (f" · {meta}" if meta else "")
