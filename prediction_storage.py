"""Neon/PostgreSQL persistence for the prediction ledger.

The database stores each complete, auditable ledger row as JSONB. Stable
record IDs prevent duplicate inserts, and blank CSV/editor values never erase
previously saved non-empty fields.
"""
from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from database_connection import connect as connect_database
from prediction_evaluation import merge_prediction_records
from schema_migrations import (
    PREDICTION_LEDGER_DDL,
    mark_schema_ensured,
    schema_already_ensured,
)

CREATE_TABLE_SQL = PREDICTION_LEDGER_DDL

SELECT_ALL_SQL = """
SELECT record_id, payload
FROM prediction_ledger
ORDER BY created_at ASC, record_id ASC
"""

UPSERT_SQL = """
INSERT INTO prediction_ledger (record_id, payload)
VALUES (%s, %s)
ON CONFLICT (record_id) DO UPDATE
SET payload = EXCLUDED.payload,
    updated_at = NOW()
"""


def _connect(database_url: str, *, read_only: bool = False):
    return connect_database(database_url, read_only=read_only, connector=psycopg.connect)


def _read_connect(database_url: str):
    return _connect(database_url, read_only=True)


def _utc(value: Any) -> datetime | None:
    if isinstance(value, bool) or value in (None, ""):
        return None
    try:
        parsed = datetime.fromisoformat(str(value).strip())
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(UTC)


def forecast_key(record: Mapping[str, Any]) -> tuple[str, str] | None:
    """Return the stable ``(fixture_id, stage)`` forecast key when present."""
    fixture_id = str(record.get("fixture_id") or "").strip()
    stage = str(record.get("stage") or record.get("forecast_stage") or "").strip()
    if not fixture_id or not stage:
        return None
    return fixture_id, stage


def _forecast_kickoff(record: Mapping[str, Any]) -> datetime | None:
    return _utc(record.get("kickoff_at_utc") or record.get("kickoff_at"))


def _forecast_predicted_at(record: Mapping[str, Any]) -> datetime | None:
    return _utc(record.get("predicted_at_utc") or record.get("predicted_at"))


def _is_superseded(record: Mapping[str, Any]) -> bool:
    return bool(
        str(record.get("superseded_by_record_id") or "").strip()
        or str(record.get("superseded_at_utc") or "").strip()
    )


def _validate_forecast_record(
    record: Mapping[str, Any],
    existing_by_key: Mapping[tuple[str, str], Mapping[str, Any]],
) -> None:
    """Fail closed on duplicate forecasts and post-kickoff writes."""
    if _is_superseded(record):
        return
    key = forecast_key(record)
    if key is None:
        return
    predicted_at = _forecast_predicted_at(record)
    kickoff_at = _forecast_kickoff(record)
    if predicted_at is None:
        raise ValueError(
            f"Forecast for {key[0]} {key[1]!r} must include a timezone-aware predicted_at timestamp."
        )
    if kickoff_at is None:
        raise ValueError(
            f"Forecast for {key[0]} {key[1]!r} must include a timezone-aware kickoff_at timestamp."
        )
    if (
        predicted_at >= kickoff_at
        and not str(record.get("post_kickoff_exception") or "").strip()
    ):
        raise ValueError(
            f"Forecast for {key[0]} {key[1]!r} was written at or after kickoff; "
            "set post_kickoff_exception to record an approved exception."
        )

    existing = existing_by_key.get(key)
    if not isinstance(existing, Mapping) or _is_superseded(existing):
        return
    existing_id = str(existing.get("record_id") or "").strip()
    if not existing_id:
        raise ValueError("An existing forecast row is missing its record_id.")
    incoming_id = str(record.get("record_id") or "").strip()
    if existing_id and incoming_id == existing_id:
        return
    if str(record.get("superseded_by_record_id") or "").strip():
        return
    supersedes = str(record.get("supersedes_record_id") or "").strip()
    if supersedes != existing_id:
        raise ValueError(
            f"Forecast {key[0]} {key[1]!r} already exists as {existing_id!r}; "
            "a replacement must set supersedes_record_id to that record_id."
        )
    existing_predicted_at = _forecast_predicted_at(existing)
    if predicted_at is None or existing_predicted_at is None:
        raise ValueError("A superseding forecast must include a comparable predicted_at.")
    if predicted_at <= existing_predicted_at:
        raise ValueError("A superseding forecast must be predicted after the record it replaces.")


def _active_by_key(rows: Iterable[tuple[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    active: dict[tuple[str, str], dict[str, Any]] = {}
    for record_id, payload in rows:
        if not isinstance(payload, Mapping):
            continue
        candidate = dict(payload)
        candidate.setdefault("record_id", str(record_id))
        key = forecast_key(candidate)
        if key is None or _is_superseded(candidate):
            continue
        current = active.get(key)
        if current is None:
            active[key] = candidate
            continue
        current_at = _forecast_predicted_at(current)
        candidate_at = _forecast_predicted_at(candidate)
        if candidate_at is not None and (current_at is None or candidate_at > current_at):
            active[key] = candidate
    return active


def _clean_record(record: Mapping[str, Any]) -> dict[str, Any]:
    """Convert pandas/numpy-compatible values to strict JSON-safe values."""
    cleaned = json.loads(json.dumps(dict(record), ensure_ascii=False, default=str, allow_nan=False))
    record_id = str(cleaned.get("record_id") or "").strip()
    if not record_id:
        raise ValueError("Every prediction ledger row must have a stable record_id.")
    cleaned["record_id"] = record_id
    return cleaned


def _ensure_ledger_table(cursor: Any, database_url: str) -> None:
    """Create the ledger table once per process, not on every read and write."""
    if schema_already_ensured(database_url):
        return
    cursor.execute(CREATE_TABLE_SQL)
    mark_schema_ensured(database_url)


LEDGER_STATE_PRESENT = "present"
LEDGER_STATE_ABSENT = "absent"
LEDGER_STATE_UNAVAILABLE = "unavailable"
LEDGER_STATE_UNCONFIGURED = "unconfigured"

LEDGER_EXISTS_SQL = "SELECT to_regclass('prediction_ledger') IS NOT NULL"


def ledger_store_state(database_url: str, *, connect_fn=None) -> dict[str, Any]:
    """Whether the ledger table exists, without reading or creating anything.

    ``load_prediction_ledger`` returns an empty list for an absent table so a
    page render never fails. That makes "no ledger was ever provisioned" and
    "a ledger exists with no settled rows" the same value, and they need
    different fixes, so the caller asks this first.
    """
    if not str(database_url or "").strip():
        return {"state": LEDGER_STATE_UNCONFIGURED, "present": False, "error_type": None}
    opener = connect_fn or _read_connect
    try:
        with opener(database_url) as connection, connection.cursor() as cursor:
            cursor.execute(LEDGER_EXISTS_SQL)
            row = cursor.fetchone()
    except psycopg.errors.UndefinedTable:
        return {"state": LEDGER_STATE_ABSENT, "present": False, "error_type": None}
    except (psycopg.Error, OSError) as error:
        return {
            "state": LEDGER_STATE_UNAVAILABLE,
            "present": False,
            "error_type": type(error).__name__,
        }
    present = bool(row[0]) if row else False
    return {
        "state": LEDGER_STATE_PRESENT if present else LEDGER_STATE_ABSENT,
        "present": present,
        "error_type": None,
    }


def load_prediction_ledger(database_url: str) -> list[dict[str, Any]]:
    """Return saved prediction records without changing database schema."""
    if not database_url:
        raise ValueError("DATABASE_URL is required.")
    # Reads must never attempt schema creation. The deployed credential may hold
    # INSERT/UPDATE/DELETE grants for the writer scripts, so the transaction
    # itself is read-only and a page render cannot mutate the ledger.
    with _read_connect(database_url) as connection, connection.cursor() as cursor:
        try:
            cursor.execute(SELECT_ALL_SQL)
            rows = cursor.fetchall()
        except psycopg.errors.UndefinedTable:
            connection.rollback()
            return []
    records = []
    for row in rows:
        payload = row[1] if len(row) > 1 else row[0]
        if isinstance(payload, dict) and payload.get("record_id"):
            records.append(payload)
    return records


def save_prediction_records(
    database_url: str, records: Iterable[Mapping[str, Any]]
) -> int:
    """Batch ledger reads and writes while preserving stable-ID merge semantics."""
    if not database_url:
        raise ValueError("DATABASE_URL is required.")

    cleaned_records = [_clean_record(row) for row in records]
    with _connect(database_url) as connection, connection.cursor() as cursor:
        _ensure_ledger_table(cursor, database_url)

        if cleaned_records:
            record_ids = list(dict.fromkeys(row["record_id"] for row in cleaned_records))
            cursor.execute(SELECT_ALL_SQL)
            existing_rows = [
                (str(record_id), payload)
                for record_id, payload in cursor.fetchall()
                if isinstance(payload, dict)
            ]
            existing_by_id = dict(existing_rows)
            active_by_key = _active_by_key(existing_rows)

            merged_by_id = dict(existing_by_id)
            for incoming in cleaned_records:
                _validate_forecast_record(incoming, active_by_key)
                existing = merged_by_id.get(incoming["record_id"])
                merged = merge_prediction_records(
                    [existing] if isinstance(existing, dict) else [],
                    [incoming],
                )
                if merged:
                    merged_by_id[incoming["record_id"]] = merged[0]
                    key = forecast_key(merged[0])
                    if key is not None and not _is_superseded(merged[0]):
                        active_by_key[key] = merged[0]

            cursor.executemany(
                UPSERT_SQL,
                [
                    (record_id, Jsonb(merged_by_id[record_id]))
                    for record_id in record_ids
                    if record_id in merged_by_id
                ],
            )

        cursor.execute("SELECT COUNT(*) FROM prediction_ledger")
        count = cursor.fetchone()[0]
    return int(count)


def plan_duplicate_supersessions(records: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """Map earlier duplicate record IDs to the latest active forecast for the key."""
    groups: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
    for record in records:
        if _is_superseded(record):
            continue
        key = forecast_key(record)
        if key is None:
            continue
        groups.setdefault(key, []).append(record)
    plan: dict[str, str] = {}
    for rows in groups.values():
        if len(rows) < 2:
            continue
        ordered = sorted(
            rows,
            key=lambda row: _forecast_predicted_at(row) or datetime.min.replace(tzinfo=UTC),
        )
        latest = ordered[-1]
        latest_id = str(latest.get("record_id") or "").strip()
        if not latest_id:
            continue
        for row in ordered[:-1]:
            record_id = str(row.get("record_id") or "").strip()
            if record_id and record_id != latest_id:
                plan[record_id] = latest_id
    return plan


def supersede_ledger_rows(
    database_url: str,
    supersessions: Mapping[str, str],
    *,
    superseded_at_utc: str | None = None,
) -> int:
    """Mark earlier duplicate forecasts as superseded without deleting rows."""
    if not database_url:
        raise ValueError("DATABASE_URL is required.")
    if not supersessions:
        return 0
    records = load_prediction_ledger(database_url)
    marked = []
    timestamp = superseded_at_utc or datetime.now(UTC).isoformat()
    for record in records:
        record_id = str(record.get("record_id") or "")
        replacement_id = str(supersessions.get(record_id) or "").strip()
        if not replacement_id or record_id == replacement_id:
            continue
        updated = dict(record)
        updated["superseded_by_record_id"] = replacement_id
        updated["superseded_at_utc"] = timestamp
        marked.append(updated)
    if marked:
        save_prediction_records(database_url, marked)
    return len(marked)
