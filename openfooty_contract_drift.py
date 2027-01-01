"""Read-only contract drift check for the OpenFooty prediction views.

The app depends on a small, explicit column set. A missing expected column or a
type change is a hard failure; an extra column is a warning because it does not
break the current query contract.
"""
from __future__ import annotations

import json
import os
from collections.abc import Mapping
from typing import Any

EXPECTED_VIEWS: dict[str, dict[str, str]] = {
    "v_prediction_fixtures": {
        "fixture_id": "uuid",
        "competition_id": "uuid",
        "competition_key": "text",
        "competition_name": "text",
        "season_id": "uuid",
        "season_key": "text",
        "season_name": "text",
        "stage_id": "uuid",
        "round_label": "text",
        "home_team_id": "uuid",
        "home_team": "text",
        "away_team_id": "uuid",
        "away_team": "text",
        "venue_id": "uuid",
        "neutral_venue": "boolean",
        "local_kickoff": "timestamp without time zone",
        "timezone_name": "text",
        "kickoff_utc": "timestamp with time zone",
        "lifecycle_status": "text",
        "schedule_status": "text",
        "schedule_observed_at": "timestamp with time zone",
        "schedule_evidence_id": "uuid",
        "home_canonical_team_id": "uuid",
        "home_canonical_team_name": "text",
        "away_canonical_team_id": "uuid",
        "away_canonical_team_name": "text",
    },
    "v_prediction_data_readiness": {
        "fixture_id": "uuid",
        "competition_key": "text",
        "competition_name": "text",
        "season_key": "text",
        "home_team_id": "uuid",
        "home_team": "text",
        "away_team_id": "uuid",
        "away_team": "text",
        "lifecycle_status": "text",
        "kickoff_utc": "timestamp with time zone",
        "schedule_status": "text",
        "has_exact_kickoff": "boolean",
        "has_accepted_result": "boolean",
        "team_statistic_count": "bigint",
        "player_statistic_count": "bigint",
        "home_tactical_profile_present": "boolean",
        "away_tactical_profile_present": "boolean",
        "core_input_status": "text",
        "home_last10_result_matches": "bigint",
        "home_last10_stat_matches": "bigint",
        "away_last10_result_matches": "bigint",
        "away_last10_stat_matches": "bigint",
    },
    "v_prediction_results": {
        "result_id": "uuid",
        "fixture_id": "uuid",
        "home_score": "smallint",
        "away_score": "smallint",
        "result_basis": "text",
        "valid_at": "timestamp with time zone",
        "recorded_at": "timestamp with time zone",
        "evidence_id": "uuid",
        "source_url": "text",
        "observed_at": "timestamp with time zone",
    },
    "v_prediction_team_statistics": {
        "team_stat_id": "uuid",
        "fixture_id": "uuid",
        "team_id": "uuid",
        "team_name": "text",
        "metric_key": "text",
        "metric_name": "text",
        "value_type": "text",
        "unit": "text",
        "semantics": "text",
        "numeric_value": "numeric",
        "valid_at": "timestamp with time zone",
        "recorded_at": "timestamp with time zone",
        "evidence_id": "uuid",
        "source_url": "text",
        "observed_at": "timestamp with time zone",
        "canonical_team_id": "uuid",
        "canonical_team_name": "text",
    },
    "v_prediction_player_statistics": {
        "player_stat_id": "uuid",
        "fixture_id": "uuid",
        "player_id": "uuid",
        "player_name": "text",
        "team_id": "uuid",
        "team_name": "text",
        "metric_key": "text",
        "metric_name": "text",
        "value_type": "text",
        "unit": "text",
        "semantics": "text",
        "numeric_value": "numeric",
        "recorded_at": "timestamp with time zone",
        "evidence_id": "uuid",
        "source_url": "text",
        "observed_at": "timestamp with time zone",
    },
    "v_prediction_availability": {
        "availability_event_id": "uuid",
        "player_id": "uuid",
        "player_name": "text",
        "team_id": "uuid",
        "team_name": "text",
        "event_type": "text",
        "availability_status": "text",
        "reason": "text",
        "expected_return_from": "date",
        "expected_return_to": "date",
        "valid_from": "timestamp with time zone",
        "valid_to": "timestamp with time zone",
        "recorded_at": "timestamp with time zone",
        "evidence_id": "uuid",
        "source_url": "text",
        "observed_at": "timestamp with time zone",
    },
    "v_prediction_tactical_profiles": {
        "profile_id": "uuid",
        "team_id": "uuid",
        "team_name": "text",
        "season_id": "uuid",
        "season_key": "text",
        "profile_version": "text",
        "profile": "jsonb",
        "confidence": "numeric",
        "valid_from": "timestamp with time zone",
        "valid_to": "timestamp with time zone",
        "recorded_at": "timestamp with time zone",
        "evidence_id": "uuid",
        "source_url": "text",
        "observed_at": "timestamp with time zone",
        "canonical_team_id": "uuid",
        "canonical_team_name": "text",
    },
    "v_prediction_tactical_assessments": {
        "assessment_id": "uuid",
        "team_id": "uuid",
        "team_name": "text",
        "fixture_id": "uuid",
        "dimension_key": "text",
        "dimension_name": "text",
        "assessment_value": "jsonb",
        "confidence": "numeric",
        "method_version": "text",
        "assessor": "text",
        "valid_from": "timestamp with time zone",
        "valid_to": "timestamp with time zone",
        "recorded_at": "timestamp with time zone",
        "evidence_id": "uuid",
        "source_url": "text",
        "observed_at": "timestamp with time zone",
        "canonical_team_id": "uuid",
        "canonical_team_name": "text",
        "season_id": "uuid",
        "season_key": "text",
    },
}

TYPE_ALIASES = {
    "timestamp": "timestamp without time zone",
    "timestamptz": "timestamp with time zone",
    "varchar": "character varying",
    "float8": "double precision",
    "int8": "bigint",
    "int4": "integer",
    "int2": "smallint",
    "bool": "boolean",
    "decimal": "numeric",
}


def normalize_data_type(value: str) -> str:
    normalized = " ".join(str(value or "").strip().lower().split())
    return TYPE_ALIASES.get(normalized, normalized)


COLUMN_SQL = """
SELECT table_name, column_name, data_type, is_nullable
FROM information_schema.columns
WHERE table_schema = 'openfooty'
  AND table_name = ANY(%s)
ORDER BY table_name, ordinal_position
"""


def _connect_read_only(database_url: str):
    from database_connection import connect

    return connect(database_url, read_only=True)


def fetch_view_columns(database_url: str, *, connect=None) -> list[tuple[str, str, str, str]]:
    if not database_url:
        raise ValueError("OPENFOOTY_APP_READONLY_DATABASE_URL is required.")
    connector = connect or _connect_read_only
    with connector(database_url) as connection, connection.cursor() as cursor:
        # Same bound as openfooty_neon_reader: drift checking must not hang.
        connection.execute("SET LOCAL statement_timeout = '10s'")
        cursor.execute(COLUMN_SQL, (list(EXPECTED_VIEWS),))
        return [tuple(row) for row in cursor.fetchall()]


def check_contract_drift(database_url: str, *, connect=None) -> dict[str, Any]:
    try:
        rows = fetch_view_columns(database_url, connect=connect)
    except Exception as exc:  # noqa: BLE001 - report safe class only
        return {
            "status": "fail",
            "missing": [],
            "unexpected": [],
            "type_changed": [],
            "nullability_non_null": [],
            "error_type": type(exc).__name__,
            "views_checked": len(EXPECTED_VIEWS),
        }

    # A contract column keyed by (view, column) -> (data_type, is_nullable).
    actual: dict[str, dict[str, tuple[str, str]]] = {}
    for table_name, column_name, data_type, is_nullable in rows:
        actual.setdefault(str(table_name), {})[str(column_name)] = (
            str(data_type),
            str(is_nullable),
        )

    missing: list[dict[str, str]] = []
    unexpected: list[dict[str, str]] = []
    type_changed: list[dict[str, str]] = []
    nullability_non_null: list[dict[str, str]] = []
    for view, expected_columns in EXPECTED_VIEWS.items():
        found = actual.get(view, {})
        for column, expected_type in expected_columns.items():
            if column not in found:
                missing.append({"view": view, "column": column})
                continue
            actual_type, is_nullable = found[column]
            if normalize_data_type(actual_type) != normalize_data_type(expected_type):
                type_changed.append(
                    {
                        "view": view,
                        "column": column,
                        "expected": expected_type,
                        "actual": actual_type,
                    }
                )
            # OpenFooty read views are nullable by definition (PostgreSQL does
            # not propagate NOT NULL through joins/windows), and the app renders
            # NULLs safely. A deployed NOT NULL here is a real change worth
            # surfacing, so report it as a warning rather than silently ignoring.
            if is_nullable != "YES":
                nullability_non_null.append(
                    {"view": view, "column": column, "is_nullable": is_nullable}
                )
        for column in sorted(set(found) - set(expected_columns)):
            unexpected.append({"view": view, "column": column})

    status = (
        "fail"
        if missing or type_changed
        else "warn"
        if unexpected or nullability_non_null
        else "pass"
    )
    return {
        "status": status,
        "missing": missing,
        "unexpected": unexpected,
        "type_changed": type_changed,
        "nullability_non_null": nullability_non_null,
        "views_checked": len(EXPECTED_VIEWS),
    }


def drift_display_state(result: Mapping[str, Any]) -> tuple[str, str]:
    """How the app should present a drift result: a level and one sentence.

    The probe reports a failed connection as ``status: fail`` with the same shape
    as a real mismatch, so the page used to tell an operator that the Neon view
    columns had changed when the database was simply unreachable. The two need
    different fixes, so they get different messages.
    """
    status = str(result.get("status") or "")
    if status == "pass":
        return "pass", "Contract drift: pass"
    if status == "warn":
        return "warn", "Contract drift: warning — unexpected extra columns were found."
    error_type = str(result.get("error_type") or "").strip()
    if error_type:
        return (
            "probe_failed",
            "Contract drift could not be checked: the column probe failed "
            f"({error_type}). This is a connection or permission problem, not a "
            "schema mismatch.",
        )
    return "fail", (
        "Contract drift: fail — the Neon view columns do not match the app contract."
    )


def main(environ: Mapping[str, str] | None = None, *, connect=None) -> int:
    env = os.environ if environ is None else environ
    database_url = str(env.get("OPENFOOTY_APP_READONLY_DATABASE_URL") or "").strip()
    if not database_url:
        print(json.dumps({"status": "not_configured"}, indent=2, sort_keys=True))
        return 0
    result = check_contract_drift(database_url, connect=connect)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["status"] in {"pass", "warn"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
