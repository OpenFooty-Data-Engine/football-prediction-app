"""Discover and persist upcoming Sportmonks fixtures for the rolling seven-day window.

This collector is intentionally independent of the prediction engine. It only
stores provider-confirmed scheduled fixtures and never fabricates missing data.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping

from sportmonks import SportmonksClient
from provider_routing import default_provider_registry


WINDOW_DAYS = 7
FIXTURE_INCLUDE = "league;season;participants;state;venue;scores"

# Explicit name-based tiers avoid reliance on provider-specific numeric league IDs.
MAJOR_COMPETITION_TIERS = {
    1: (
        "premier league", "english premier league", "epl", "la liga", "laliga",
        "serie a", "bundesliga", "ligue 1", "champions league",
        "uefa champions league", "europa league", "uefa europa league",
    ),
    2: (
        "championship", "english championship", "eredivisie", "primeira liga",
        "liga portugal", "scottish premiership", "mls", "major league soccer",
        "brasileirao", "serie a brazil", "copa libertadores",
        "africa cup of nations", "afcon", "caf champions league",
        "african champions league", "asian champions league",
        "afc champions league", "world cup", "fifa world cup",
        "uefa conference league", "conference league",
    ),
}


def _competition_priority(fixture: Mapping[str, Any]) -> int:
    """Return a lower-is-better tier for recognized major competitions."""
    league = fixture.get("league") if isinstance(fixture.get("league"), dict) else {}
    name = str(league.get("name") or fixture.get("league_name") or "").strip().casefold()
    normalized = " ".join(name.replace("_", " ").replace("-", " ").split())
    for tier, aliases in MAJOR_COMPETITION_TIERS.items():
        if normalized in aliases:
            return tier
    return 3


def select_highlighted_fixtures(
    fixtures: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Rank and retain every fixture; highlighting never truncates the catalogue."""
    ranked = []
    for fixture in fixtures:
        if not isinstance(fixture, dict):
            continue
        row = dict(fixture)
        row["highlight_priority"] = _competition_priority(row)
        row["is_highlighted"] = True
        ranked.append(row)
    ranked.sort(
        key=lambda row: (
            row["highlight_priority"],
            row.get("starting_at_timestamp", 0),
            int(row.get("id", 0)) if str(row.get("id", "")).isdigit() else 0,
        )
    )
    return ranked


def _rows(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return [row for row in value if isinstance(row, dict)]
    if isinstance(value, dict):
        data = value.get("data")
        if isinstance(data, list):
            return [row for row in data if isinstance(row, dict)]
        if isinstance(data, dict):
            return [data]
    return []


def _positive_id(value: Any) -> str | None:
    if isinstance(value, bool) or value is None:
        return None
    text = str(value).strip()
    return text if text.isdigit() and int(text) > 0 else None


def _kickoff_timestamp(fixture: Mapping[str, Any]) -> int | None:
    raw_timestamp = fixture.get("starting_at_timestamp")
    if raw_timestamp is not None:
        try:
            value = float(raw_timestamp)
            if value > 100_000_000_000:
                value /= 1000
            if value > 0:
                return int(value)
        except (TypeError, ValueError, OverflowError):
            pass
    raw_date = fixture.get("starting_at")
    if not raw_date:
        return None
    try:
        parsed = datetime.fromisoformat(str(raw_date).strip().replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return int(parsed.astimezone(timezone.utc).timestamp())
    except (TypeError, ValueError, OverflowError):
        return None


def _scheduled(fixture: Mapping[str, Any]) -> bool:
    state_id = fixture.get("state_id")
    try:
        if int(state_id) == 1:
            return True
    except (TypeError, ValueError):
        pass
    state = fixture.get("state") or fixture.get("status") or {}
    if isinstance(state, dict):
        label = state.get("short_name") or state.get("name") or state.get("short") or ""
    else:
        label = state
    return str(label).strip().casefold() in {
        "ns", "not started", "scheduled", "to be played",
        "fixture not started", "not played", "tbd",
    }


def _postponed(fixture: Mapping[str, Any]) -> bool:
    """Accept postponed fixtures only when the provider supplies a new kickoff."""
    state = fixture.get("state") or fixture.get("status") or {}
    if isinstance(state, dict):
        label = state.get("short_name") or state.get("name") or state.get("short") or ""
    else:
        label = state
    return str(label).strip().casefold() in {
        "postponed", "postponed fixture", "pst", "ppd",
    }


def _participants(fixture: Mapping[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    home = away = None
    for participant in _rows(fixture.get("participants")):
        meta = participant.get("meta") if isinstance(participant.get("meta"), dict) else {}
        location = str(meta.get("location") or participant.get("location") or "").casefold()
        if location == "home":
            home = participant
        elif location == "away":
            away = participant
    return home, away


def normalize_upcoming_fixtures(
    fixtures: list[dict[str, Any]],
    *,
    now: datetime | None = None,
    window_days: int = WINDOW_DAYS,
) -> dict[str, Any]:
    """Validate, deduplicate and sort provider fixtures inside a strict time window."""
    if isinstance(window_days, bool) or not isinstance(window_days, int) or not 1 <= window_days <= 7:
        raise ValueError("window_days must be an integer from 1 through 7.")
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    current = current.astimezone(timezone.utc)
    start_ts = current.timestamp()
    end_ts = (current + timedelta(days=window_days)).timestamp()

    accepted: dict[str, dict[str, Any]] = {}
    excluded = {
        "missing_fixture_id": 0,
        "missing_or_invalid_kickoff": 0,
        "outside_window": 0,
        "not_scheduled": 0,
        "missing_competition_or_season": 0,
        "missing_home_or_away": 0,
        "duplicate_fixture_id": 0,
    }

    for source in fixtures:
        if not isinstance(source, dict):
            continue
        fixture = dict(source)
        fixture_id = _positive_id(fixture.get("id"))
        if fixture_id is None:
            excluded["missing_fixture_id"] += 1
            continue
        kickoff = _kickoff_timestamp(fixture)
        if kickoff is None:
            excluded["missing_or_invalid_kickoff"] += 1
            continue
        if not start_ts < kickoff <= end_ts:
            excluded["outside_window"] += 1
            continue
        if not _scheduled(fixture) and not _postponed(fixture):
            excluded["not_scheduled"] += 1
            continue

        league = fixture.get("league") if isinstance(fixture.get("league"), dict) else {}
        season = fixture.get("season") if isinstance(fixture.get("season"), dict) else {}
        league_id = _positive_id(fixture.get("league_id") or league.get("id"))
        season_id = _positive_id(fixture.get("season_id") or season.get("id"))
        if league_id is None or season_id is None:
            excluded["missing_competition_or_season"] += 1
            continue

        home, away = _participants(fixture)
        if (
            not home or not away
            or _positive_id(home.get("id")) is None
            or _positive_id(away.get("id")) is None
            or not str(home.get("name") or "").strip()
            or not str(away.get("name") or "").strip()
            or str(home.get("id")) == str(away.get("id"))
        ):
            excluded["missing_home_or_away"] += 1
            continue

        if fixture_id in accepted:
            excluded["duplicate_fixture_id"] += 1
            continue

        fixture["id"] = fixture_id
        fixture["league_id"] = league_id
        fixture["season_id"] = season_id
        fixture["starting_at_timestamp"] = kickoff
        fixture["_collector_kickoff_utc"] = datetime.fromtimestamp(
            kickoff, timezone.utc
        ).isoformat()
        accepted[fixture_id] = fixture

    rows = sorted(
        accepted.values(),
        key=lambda row: (row["starting_at_timestamp"], int(row["id"])),
    )
    highlighted = select_highlighted_fixtures(rows)
    for row in rows:
        row["is_highlighted"] = True
        row["highlight_priority"] = _competition_priority(row)
    competition_keys = {
        (str(row["league_id"]), str(row["season_id"])) for row in rows
    }
    window_dates = []
    date_cursor = current.date()
    final_date = (current + timedelta(days=window_days)).date()
    while date_cursor <= final_date:
        window_dates.append(date_cursor.isoformat())
        date_cursor += timedelta(days=1)
    daily_fixture_counts = {day: 0 for day in window_dates}
    for row in rows:
        kickoff_date = datetime.fromtimestamp(
            row["starting_at_timestamp"], timezone.utc
        ).date().isoformat()
        if kickoff_date in daily_fixture_counts:
            daily_fixture_counts[kickoff_date] += 1
    partial_boundary_dates = [window_dates[0], *window_dates[window_days:]]
    return {
        "fixtures": rows,
        "highlighted_fixtures": highlighted,
        "highlighted_count": len(highlighted),
        "major_competition_fixture_count": sum(
            1 for row in rows if row["highlight_priority"] < 3
        ),
        "fixtures_found": len(rows),
        "competitions_found": len(competition_keys),
        "window_start_utc": current.isoformat(),
        "window_end_utc": (current + timedelta(days=window_days)).isoformat(),
        "window_days": window_days,
        "daily_fixture_counts_utc": daily_fixture_counts,
        "partial_boundary_days_utc": {
            day: daily_fixture_counts[day] for day in partial_boundary_dates
        },
        "calendar_dates_in_window": len(window_dates),
        "excluded": excluded,
    }


def collect_upcoming_fixtures(
    *,
    client: Any | None = None,
    now: datetime | None = None,
    window_days: int = WINDOW_DAYS,
    database_url: str | None = None,
    temporary_database_url: str | None = None,
) -> dict[str, Any]:
    """Fetch the rolling seven-day window and persist canonical plus temporary rows."""
    if isinstance(window_days, bool) or not isinstance(window_days, int) or not 1 <= window_days <= 7:
        raise ValueError("window_days must be an integer from 1 through 7.")
    routed_sources = default_provider_registry().primary_sources("future_fixtures")
    # This legacy collector is retired: it only knows how to call Sportmonks.
    # Future fixtures are now collected by free_fixture_provider_refresh.py.
    if "sportmonks" not in routed_sources:
        raise RuntimeError(
            "Sportmonks is not an approved future-fixture discovery source; "
            "use free_fixture_provider_refresh.py for LiveScore Football and OpenLigaDB."
        )
    raise RuntimeError(
        "The Sportmonks-only future-fixture collector is retired; "
        "use free_fixture_provider_refresh.py."
    )
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    current = current.astimezone(timezone.utc)
    end = current + timedelta(days=window_days)
    owns_client = client is None
    api = client or SportmonksClient()
    try:
        raw = api.fixtures_between_all_pages(
            current.date().isoformat(),
            end.date().isoformat(),
            include=FIXTURE_INCLUDE,
        )
    finally:
        if owns_client:
            close = getattr(api, "close", None)
            if callable(close):
                close()

    result = normalize_upcoming_fixtures(raw, now=current, window_days=window_days)
    result["provider"] = "sportmonks"
    result["future_fixture_sources"] = routed_sources
    result["provider_request"] = {
        "start_date": current.date().isoformat(),
        "end_date": end.date().isoformat(),
        "include": FIXTURE_INCLUDE,
    }
    result["persisted"] = False
    result["fixtures_upserted"] = 0

    if database_url:
        from football_repository import upsert_discovered_fixtures

        saved = upsert_discovered_fixtures(database_url, result["fixtures"])
        result["persisted"] = True
        result["fixtures_upserted"] = saved.get("fixtures_upserted", 0)
        result["competitions_upserted"] = saved.get("competitions_upserted", 0)
        result["teams_upserted"] = saved.get("teams_upserted", 0)

    result["temporary_persisted"] = False
    result["temporary_fixtures_active"] = 0
    if temporary_database_url:
        from temporary_fixture_store import sync_temporary_upcoming_fixtures

        staged = sync_temporary_upcoming_fixtures(
            temporary_database_url, result["fixtures"]
        )
        result["temporary_persisted"] = True
        result["temporary_fixtures_active"] = staged["active_fixtures"]
        result["temporary_fixtures_removed"] = staged["fixtures_removed"]
        result["prediction_ledger_modified"] = False
    return result


def build_safe_collection_report(result: dict[str, Any]) -> dict[str, Any]:
    """Summarize fixture coverage by competition without exposing fixture/team rows."""
    summaries: dict[tuple[str, str], dict[str, Any]] = {}
    for fixture in result.get("fixtures", []):
        if not isinstance(fixture, dict):
            continue
        league = fixture.get("league") if isinstance(fixture.get("league"), dict) else {}
        season = fixture.get("season") if isinstance(fixture.get("season"), dict) else {}
        league_id = fixture.get("league_id") or league.get("id")
        season_id = fixture.get("season_id") or season.get("id")
        if league_id is None or season_id is None:
            continue
        key = (str(league_id), str(season_id))
        country_value = league.get("country") or fixture.get("country")
        if isinstance(country_value, dict):
            country_value = country_value.get("name") or country_value.get("display_name")
        summary = summaries.setdefault(key, {
            "league_id": str(league_id),
            "season_id": str(season_id),
            "competition_name": (
                league.get("name") or fixture.get("league_name")
                or fixture.get("competition_name") or str(league_id)
            ),
            "country": str(country_value) if country_value else None,
            "season_name": season.get("name") or fixture.get("season_name") or str(season_id),
            "fixtures_found": 0,
            "daily_counts_utc": {},
        })
        summary["fixtures_found"] += 1
        kickoff = fixture.get("_collector_kickoff_utc")
        if isinstance(kickoff, str) and len(kickoff) >= 10:
            day = kickoff[:10]
            summary["daily_counts_utc"][day] = summary["daily_counts_utc"].get(day, 0) + 1

    safe_report = {
        key: value for key, value in result.items()
        if key not in {"fixtures", "highlighted_fixtures"}
    }
    safe_report["competition_summary"] = sorted(
        summaries.values(),
        key=lambda row: (-row["fixtures_found"], row["competition_name"].casefold(), row["league_id"]),
    )
    return safe_report


def main() -> int:
    database_url = os.getenv("PROVIDER_DATABASE_URL", "").strip()
    temporary_database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise SystemExit("PROVIDER_DATABASE_URL is not configured.")
    if not temporary_database_url:
        raise SystemExit("DATABASE_URL is required for temporary Neon fixture staging.")
    result = collect_upcoming_fixtures(
        database_url=database_url,
        temporary_database_url=temporary_database_url,
    )
    safe_report = build_safe_collection_report(result)
    print(json.dumps(safe_report, default=str, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
