"""PostgreSQL storage for immutable prediction stages.

Same invariants as the SQLite store: one row per fixture and stage, idempotent
re-saves, chronological lifecycle order, and no rewrites. Reads open a read-only
transaction; writes create the table on first use.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Mapping

import psycopg
from psycopg.types.json import Jsonb

from database_connection import connect as connect_database
from prediction_stage_store import (
    STAGES,
    ImmutableStageConflict,
    validate_stage_record,
    verify_stage_records,
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS prediction_stages (
    id BIGSERIAL PRIMARY KEY,
    fixture_id TEXT NOT NULL,
    stage TEXT NOT NULL,
    predicted_at_utc TEXT NOT NULL,
    model_version TEXT NOT NULL,
    mapping_version TEXT,
    status TEXT NOT NULL,
    record_sha256 TEXT NOT NULL,
    record_json JSONB NOT NULL,
    created_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (fixture_id, stage)
)
"""

SELECT_FIXTURE_SQL = """
SELECT record_json
FROM prediction_stages
WHERE fixture_id = %s
ORDER BY predicted_at_utc, id
"""

SELECT_ALL_SQL = """
SELECT record_json
FROM prediction_stages
ORDER BY predicted_at_utc, id
"""

SELECT_STAGE_SQL = """
SELECT record_sha256, record_json
FROM prediction_stages
WHERE fixture_id = %s AND stage = %s
"""

INSERT_SQL = """
INSERT INTO prediction_stages
    (fixture_id, stage, predicted_at_utc, model_version, mapping_version,
     status, record_sha256, record_json, created_at_utc)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
"""


def _as_record(value: Any) -> dict[str, Any]:
    if isinstance(value, Mapping):
        return dict(value)
    return json.loads(value)


def _connect_write(database_url: str):
    return connect_database(database_url)


def _connect_read(database_url: str):
    return connect_database(database_url, read_only=True)


def _evaluate_existing(
    rows: list[Any], record: Mapping[str, Any], digest: str
) -> dict[str, Any] | None:
    """Mirror the SQLite immutability rules before inserting."""
    existing_stage_indexes: list[int] = []
    existing_predicted: list[str] = []
    for row in rows:
        existing = _as_record(row[0])
        if existing.get("kickoff_at_utc") != record.get("kickoff_at_utc"):
            raise ImmutableStageConflict(
                "The fixture kickoff changed; a rescheduled fixture needs a new "
                "fixture identity and a new forecast."
            )
        if existing.get("stage") == record["stage"] and existing.get("record_sha256") == digest:
            return existing
        if existing.get("stage") in STAGES:
            existing_stage_indexes.append(STAGES.index(existing["stage"]))
        if existing.get("predicted_at_utc"):
            existing_predicted.append(existing["predicted_at_utc"])

    new_stage_index = STAGES.index(record["stage"])
    if existing_stage_indexes and new_stage_index < max(existing_stage_indexes):
        raise ImmutableStageConflict(
            "Stage records must be saved in lifecycle order; an earlier stage "
            "cannot be added after a later stage."
        )
    if existing_predicted and record["predicted_at_utc"] <= max(existing_predicted):
        raise ImmutableStageConflict(
            "A new stage must be predicted after every saved stage."
        )
    return None


def save_prediction_stage(
    database_url: str, record: Mapping[str, Any], *, connect=None
) -> dict[str, Any]:
    """Insert one immutable stage record; never update an existing row."""
    digest = validate_stage_record(record)
    created = datetime.now(timezone.utc)
    connector = connect or _connect_write
    connection = connector(database_url)
    try:
        cursor = connection.cursor()
        try:
            cursor.execute(SCHEMA_SQL)
            cursor.execute(SELECT_FIXTURE_SQL, (record["fixture_id"],))
            existing = _evaluate_existing(cursor.fetchall(), record, digest)
            if existing is not None:
                return existing
            try:
                cursor.execute(
                    INSERT_SQL,
                    (
                        record["fixture_id"],
                        record["stage"],
                        record["predicted_at_utc"],
                        record["model_version"],
                        record.get("mapping_version"),
                        record["status"],
                        digest,
                        Jsonb(dict(record)),
                        created,
                    ),
                )
                connection.commit()
            except psycopg.errors.UniqueViolation as error:
                connection.rollback()
                cursor.execute(
                    SELECT_STAGE_SQL, (record["fixture_id"], record["stage"])
                )
                stored = cursor.fetchone()
                if stored is not None and stored[0] == digest:
                    return _as_record(stored[1])
                raise ImmutableStageConflict(
                    "A different record already exists for this fixture and stage; "
                    "save a new stage instead of rewriting history."
                ) from error
        finally:
            cursor.close()
    finally:
        connection.close()
    return dict(record)


def load_prediction_stages(
    database_url: str, *, fixture_id: str | None = None, connect=None
) -> list[dict[str, Any]]:
    connector = connect or _connect_read
    connection = connector(database_url)
    try:
        cursor = connection.cursor()
        try:
            try:
                if fixture_id is None:
                    cursor.execute(SELECT_ALL_SQL)
                else:
                    cursor.execute(SELECT_FIXTURE_SQL, (fixture_id,))
                rows = cursor.fetchall()
            except psycopg.errors.UndefinedTable:
                connection.rollback()
                return []
        finally:
            cursor.close()
    finally:
        connection.close()
    return [_as_record(row[0]) for row in rows]


def verify_stage_chain(
    database_url: str, *, fixture_id: str, connect=None
) -> dict[str, Any]:
    return verify_stage_records(
        load_prediction_stages(database_url, fixture_id=fixture_id, connect=connect),
        fixture_id=fixture_id,
    )
