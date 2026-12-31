"""Read-only consumer for the OpenFooty prediction views (Neon-era module naming retained historically).

This module intentionally queries only the versioned v_prediction_* views.
It never reads canonical base tables, writes to the database, scores a fixture, or
creates a prediction.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

import psycopg
from psycopg.rows import dict_row

from database_connection import connect as connect_database


class OpenFootyNeonReadError(RuntimeError):
    """A read-only Neon query could not be completed safely."""

    def __init__(self, message: str, *, diagnostics: dict[str, str] | None = None):
        super().__init__(message)
        self.diagnostics = diagnostics or {}


_SQLSTATE_GUIDANCE = {
    "3F000": (
        "schema_missing",
        ("The Neon login connected, but the openfooty schema is not present on "
        "this branch. Point OPENFOOTY_APP_READONLY_DATABASE_URL at the branch "
        "where the OpenFooty migrations were applied."),
    ),
    "42P01": (
        "view_missing",
        ("The openfooty prediction views are missing. Apply migrations 007-010 "
        "on the target Neon branch."),
    ),
    "42703": (
        "schema_drift",
        ("The prediction views do not match the app's query contract. Apply the "
        "latest OpenFooty migrations on the target Neon branch."),
    ),
    "42501": (
        "permission_denied",
        ("The Neon login connected but cannot SELECT the prediction views. Grant "
        "it membership in openfooty_app_readonly."),
    ),
    "28P01": (
        "login_failed",
        "Neon rejected the login. Rotate OPENFOOTY_APP_READONLY_DATABASE_URL.",
    ),
    "28000": (
        "login_failed",
        ("Neon rejected the login or role. Use a LOGIN role that inherits "
        "openfooty_app_readonly."),
    ),
    "08001": (
        "connection_failed",
        ("The Neon endpoint could not be reached. Check that the branch exists "
        "and is not suspended."),
    ),
    "08006": (
        "connection_failed",
        "The Neon connection closed unexpectedly. Check branch availability.",
    ),
    "57014": (
        "query_timeout",
        ("The prediction-view query exceeded its timeout. Check branch load and "
        "the view's query plan."),
    ),
}


def _safe_diagnostics(database_url: str, error: Exception, stage: str) -> dict[str, str]:
    """Return useful failure metadata without exposing DSNs or driver messages."""
    host = ""
    role = "not parsed"
    database = "not parsed"
    password = ""
    try:
        parts = urlsplit(database_url)
        host = parts.hostname or ""
        role = parts.username or "not set"
        database = (parts.path or "").lstrip("/") or "not set"
        password = parts.password or ""
    except ValueError:
        pass
    sqlstate = str(getattr(error, "sqlstate", None) or "")
    cause, action = _SQLSTATE_GUIDANCE.get(
        sqlstate,
        (
            "query_failed",
            ("The Neon query failed. Use the stage, SQLSTATE and object fields to "
            "identify the failing view or connection."),
        ),
    )
    diagnostics = {
        "cause": cause,
        "stage": stage,
        "exception_type": type(error).__name__,
        "sqlstate": sqlstate or "not provided",
        "host": host or "not parsed",
        "database": database,
        "role": role,
        "action": action,
    }
    detail = str(error)
    if password:
        detail = detail.replace(password, "***")
    detail = re.sub(r"postgres(?:ql)?://\S+", "postgresql://***", detail)
    detail = re.sub(r"(?i)password\s*=\s*\S+", "password=***", detail)
    if detail:
        diagnostics["detail"] = detail[:400]
    diag = getattr(error, "diag", None)
    for field in ("schema_name", "table_name", "column_name"):
        value = getattr(diag, field, None)
        if value:
            diagnostics[field] = str(value)
    return diagnostics


_FIXTURE_CATALOGUE_SQL = """
WITH scoped_fixtures AS (
    SELECT
        f.*,
        DENSE_RANK() OVER (
            PARTITION BY f.competition_id
            ORDER BY f.season_key DESC NULLS LAST, f.season_name DESC NULLS LAST
        ) AS season_rank
    FROM openfooty.v_prediction_fixtures AS f
    WHERE f.competition_key NOT ILIKE 'test-%%'
      AND f.home_team NOT ILIKE 'test %%'
      AND f.away_team NOT ILIKE 'test %%'
),
latest_season AS (
    SELECT * FROM scoped_fixtures WHERE season_rank = 1
),
bounded_cohorts AS (
    -- One ascending slice of the next kickoffs and one descending slice of the
    -- most recent ones. A single ascending LIMIT filled the whole catalogue with
    -- the oldest fixtures of the season, so the Upcoming filter was always empty.
    SELECT
        l.*,
        ROW_NUMBER() OVER (
            PARTITION BY (l.kickoff_utc IS NOT NULL AND l.kickoff_utc >= now())
            ORDER BY
                CASE WHEN l.kickoff_utc IS NOT NULL AND l.kickoff_utc >= now()
                     THEN l.kickoff_utc END ASC,
                CASE WHEN l.kickoff_utc IS NULL OR l.kickoff_utc < now()
                     THEN l.kickoff_utc END DESC NULLS LAST
        ) AS cohort_rank
    FROM latest_season AS l
)
SELECT
    f.fixture_id::text AS fixture_id,
    f.competition_id::text AS competition_id,
    f.competition_key,
    f.competition_name,
    f.season_id::text AS season_id,
    f.season_key,
    f.season_name,
    f.home_team_id::text AS home_team_id,
    f.home_team,
    f.away_team_id::text AS away_team_id,
    f.away_team,
    f.kickoff_utc,
    f.lifecycle_status,
    f.schedule_status,
    r.has_exact_kickoff,
    f.schedule_observed_at,
    f.schedule_evidence_id::text AS schedule_evidence_id,
    r.has_accepted_result,
    r.team_statistic_count,
    r.player_statistic_count,
    r.home_tactical_profile_present,
    r.away_tactical_profile_present,
    r.core_input_status,
    NULLIF(to_jsonb(r)->>'home_last10_result_matches','')::bigint AS home_last10_result_matches,
    NULLIF(to_jsonb(r)->>'home_last10_stat_matches','')::bigint AS home_last10_stat_matches,
    NULLIF(to_jsonb(r)->>'away_last10_result_matches','')::bigint AS away_last10_result_matches,
    NULLIF(to_jsonb(r)->>'away_last10_stat_matches','')::bigint AS away_last10_stat_matches
FROM bounded_cohorts AS f
JOIN openfooty.v_prediction_data_readiness AS r USING (fixture_id)
WHERE f.cohort_rank <= GREATEST(1, CEIL(%s::numeric / 2.0))
ORDER BY f.kickoff_utc ASC
"""

_FIXTURE_DETAIL_SQL = """
SELECT
    f.fixture_id::text AS fixture_id,
    f.competition_id::text AS competition_id,
    f.competition_key,
    f.competition_name,
    f.season_id::text AS season_id,
    f.season_key,
    f.season_name,
    f.home_team_id::text AS home_team_id,
    f.home_team,
    f.away_team_id::text AS away_team_id,
    f.away_team,
    f.kickoff_utc,
    f.lifecycle_status,
    f.schedule_status,
    r.has_exact_kickoff,
    f.schedule_observed_at,
    f.schedule_evidence_id::text AS schedule_evidence_id,
    r.has_accepted_result,
    r.team_statistic_count,
    r.player_statistic_count,
    r.home_tactical_profile_present,
    r.away_tactical_profile_present,
    r.core_input_status,
    NULLIF(to_jsonb(r)->>'home_last10_result_matches','')::bigint AS home_last10_result_matches,
    NULLIF(to_jsonb(r)->>'home_last10_stat_matches','')::bigint AS home_last10_stat_matches,
    NULLIF(to_jsonb(r)->>'away_last10_result_matches','')::bigint AS away_last10_result_matches,
    NULLIF(to_jsonb(r)->>'away_last10_stat_matches','')::bigint AS away_last10_stat_matches
FROM openfooty.v_prediction_fixtures AS f
JOIN openfooty.v_prediction_data_readiness AS r USING (fixture_id)
WHERE f.fixture_id = %s
LIMIT 1
"""

_RESULT_SQL = """
SELECT fixture_id::text AS fixture_id, home_score, away_score, result_basis,
       valid_at, recorded_at, evidence_id::text AS evidence_id, source_url, observed_at
FROM openfooty.v_prediction_results
WHERE fixture_id = %s
ORDER BY recorded_at DESC
LIMIT 10
"""

_RESULTS_BY_FIXTURES_SQL = """
SELECT fixture_id::text AS fixture_id, home_score, away_score, result_basis,
       valid_at, recorded_at, evidence_id::text AS evidence_id, source_url, observed_at
FROM openfooty.v_prediction_results
WHERE fixture_id::text = ANY(%s)
ORDER BY fixture_id, recorded_at DESC
LIMIT 5000
"""

_FIXTURES_BY_IDS_SQL = """
SELECT
    fixture_id::text AS fixture_id,
    competition_id::text AS competition_id,
    competition_key,
    competition_name,
    season_id::text AS season_id,
    season_key,
    season_name,
    home_team_id::text AS home_team_id,
    home_team,
    away_team_id::text AS away_team_id,
    away_team,
    kickoff_utc
FROM openfooty.v_prediction_fixtures
WHERE fixture_id::text = ANY(%s)
LIMIT 5000
"""


_TEAM_STATS_SQL = """
SELECT fixture_id::text AS fixture_id, team_id::text AS team_id, team_name,
       metric_key, metric_name, value_type, unit, semantics, numeric_value,
       valid_at, recorded_at, evidence_id::text AS evidence_id, source_url, observed_at
FROM openfooty.v_prediction_team_statistics
WHERE fixture_id = %s
ORDER BY team_name, metric_key
LIMIT 250
"""

_PLAYER_STATS_SQL = """
SELECT fixture_id::text AS fixture_id, player_id::text AS player_id, player_name,
       team_id::text AS team_id, team_name, metric_key, metric_name, value_type,
       unit, semantics, numeric_value, recorded_at,
       evidence_id::text AS evidence_id, source_url, observed_at
FROM openfooty.v_prediction_player_statistics
WHERE fixture_id = %s
ORDER BY team_name, player_name, metric_key
LIMIT 500
"""

_AVAILABILITY_SQL = """
SELECT availability_event_id::text AS availability_event_id,
       player_id::text AS player_id, player_name, team_id::text AS team_id,
       team_name, event_type, availability_status, reason, expected_return_from,
       expected_return_to, valid_from, valid_to, recorded_at,
       evidence_id::text AS evidence_id, source_url, observed_at
FROM openfooty.v_prediction_availability
WHERE team_id = %s OR team_id = %s
ORDER BY recorded_at DESC
LIMIT 250
"""

_TACTICAL_PROFILES_SQL = """
SELECT profile_id::text AS profile_id, team_id::text AS team_id, team_name,
       season_id::text AS season_id, season_key, profile_version, profile,
       confidence, valid_from, valid_to, recorded_at,
       evidence_id::text AS evidence_id, source_url, observed_at
FROM openfooty.v_prediction_tactical_profiles
WHERE team_id = %s OR team_id = %s
ORDER BY recorded_at DESC
LIMIT 50
"""

_TACTICAL_ASSESSMENTS_SQL = """
SELECT assessment_id::text AS assessment_id, team_id::text AS team_id,
       team_name, fixture_id::text AS fixture_id, dimension_key, dimension_name,
       assessment_value, confidence, method_version, assessor, valid_from, valid_to,
       recorded_at, evidence_id::text AS evidence_id, source_url, observed_at
FROM openfooty.v_prediction_tactical_assessments
WHERE fixture_id = %s
   OR (fixture_id IS NULL AND (team_id = %s OR team_id = %s))
ORDER BY recorded_at DESC
LIMIT 150
"""


def _apply_statement_timeout(connection: Any) -> None:
    connection.execute("SET LOCAL statement_timeout = '10s'")


def _read_rows(
    database_url: str,
    statement: str,
    params: tuple[Any, ...],
    *,
    connect: Callable[[str], Any] | None = None,
) -> list[dict[str, Any]]:
    if not isinstance(database_url, str) or not database_url.strip():
        raise OpenFootyNeonReadError(
            "OPENFOOTY_APP_READONLY_DATABASE_URL is not configured."
        )
    connector = connect or (lambda url: connect_database(url, read_only=True))
    connection = None
    stage = "connection"
    try:
        connection = connector(database_url)
        stage = "query execution"
        _apply_statement_timeout(connection)
        with connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(statement, params)
            return [dict(row) for row in cursor.fetchall()]
    except (psycopg.Error, OSError, TimeoutError) as error:
        raise OpenFootyNeonReadError(
            "The Neon read-only query failed. Use the diagnostic details below to "
            "identify the connection or query failure; credentials are never displayed.",
            diagnostics=_safe_diagnostics(database_url, error, stage),
        ) from error
    finally:
        if connection is not None:
            connection.close()


def load_fixture_catalogue(
    database_url: str,
    *,
    limit: int = 1000,
    connect: Callable[[str], Any] | None = None,
) -> list[dict[str, Any]]:
    """Load real fixture rows and their read-model readiness fields."""
    safe_limit = max(1, min(int(limit), 1000))
    return _read_rows(
        database_url, _FIXTURE_CATALOGUE_SQL, (safe_limit,), connect=connect
    )


def load_openfooty_results(
    database_url: str,
    fixture_ids: list[str] | tuple[str, ...],
    *,
    connect: Callable[[str], Any] | None = None,
) -> list[dict[str, Any]]:
    """Load result rows for canonical fixture UUIDs from the prediction view."""
    ids = [str(value) for value in fixture_ids if str(value).strip()]
    if not ids:
        return []
    return _read_rows(database_url, _RESULTS_BY_FIXTURES_SQL, (ids,), connect=connect)


def load_openfooty_fixtures(
    database_url: str,
    fixture_ids: list[str] | tuple[str, ...],
    *,
    connect: Callable[[str], Any] | None = None,
) -> list[dict[str, Any]]:
    """Load fixture identity rows for canonical fixture UUIDs."""
    ids = [str(value) for value in fixture_ids if str(value).strip()]
    if not ids:
        return []
    return _read_rows(database_url, _FIXTURES_BY_IDS_SQL, (ids,), connect=connect)



def _read_fixture_bundle(
    database_url: str,
    fixture_id: str,
    *,
    connect: Callable[[str], Any] | None = None,
) -> dict[str, Any]:
    if not isinstance(database_url, str) or not database_url.strip():
        raise OpenFootyNeonReadError(
            "OPENFOOTY_APP_READONLY_DATABASE_URL is not configured."
        )
    connector = connect or (lambda url: connect_database(url, read_only=True))
    connection = None
    stage = "connection"
    try:
        connection = connector(database_url)
        stage = "fixture detail query"
        _apply_statement_timeout(connection)
        with connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(_FIXTURE_DETAIL_SQL, (fixture_id,))
            fixture_rows = [dict(row) for row in cursor.fetchall()]
            if not fixture_rows:
                raise OpenFootyNeonReadError("The selected fixture is not present in Neon.")
            fixture = fixture_rows[0]
            home_id = fixture["home_team_id"]
            away_id = fixture["away_team_id"]
            statements = [
                (_RESULT_SQL, (fixture_id,)),
                (_TEAM_STATS_SQL, (fixture_id,)),
                (_PLAYER_STATS_SQL, (fixture_id,)),
                (_AVAILABILITY_SQL, (home_id, away_id)),
                (_TACTICAL_PROFILES_SQL, (home_id, away_id)),
                (_TACTICAL_ASSESSMENTS_SQL, (fixture_id, home_id, away_id)),
            ]
            values = []
            for statement, params in statements:
                stage = "fixture evidence query"
                cursor.execute(statement, params)
                values.append([dict(row) for row in cursor.fetchall()])
        return {
            "fixture": fixture,
            "results": values[0],
            "team_statistics": values[1],
            "player_statistics": values[2],
            "availability": values[3],
            "tactical_profiles": values[4],
            "tactical_assessments": values[5],
        }
    except OpenFootyNeonReadError:
        raise
    except (psycopg.Error, OSError, TimeoutError) as error:
        raise OpenFootyNeonReadError(
            "The Neon read-only query failed. Use the diagnostic details below to "
            "identify the connection or query failure; credentials are never displayed.",
            diagnostics=_safe_diagnostics(database_url, error, stage),
        ) from error
    finally:
        if connection is not None:
            connection.close()


def load_fixture_evidence(
    database_url: str,
    fixture_id: str,
    *,
    connect: Callable[[str], Any] | None = None,
) -> dict[str, Any]:
    """Load one fixture and its evidence from prediction views only."""
    if not isinstance(fixture_id, str) or not fixture_id.strip():
        raise OpenFootyNeonReadError("A canonical fixture ID is required.")
    return _read_fixture_bundle(database_url, fixture_id, connect=connect)
