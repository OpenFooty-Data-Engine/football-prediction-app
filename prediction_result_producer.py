"""Gap B runtime persistence: immutable result associations and snapshots.

Writes the append-only, versioned, idempotent rows for ``prediction_result_associations``
and ``evaluation_snapshots`` (Migrations 4 and 5) on PostgreSQL (production) or
SQLite (dev/lab). The association contract itself lives in
``prediction_result_association``; this producer is the persistence layer that
wires genuine stage forecasts and settled results into the immutable tables.

Invariants enforced here, on top of the contract:
* append-only rows keyed by ``(fixture_id, stage, result_version)`` — a re-run of
  the same inputs writes nothing new;
* a stage forecast at or after its kickoff is rejected before association
  (``POST_KICKOFF_FORECAST``);
* corrections append a new result version, never rewriting history;
* evaluation snapshots are digest-verified before a write and re-created
  deterministically, so an identical window is idempotent.

Nothing in this module fabricates or reconstructs historical predictions: it only
persists the associations elected from caller-supplied genuine stages and results.
"""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from prediction_result_association import (
    ResultAssociation,
    apply_result_correction,
    build_associations,
    verify_snapshot,
)
from schema_migrations import (
    EVALUATION_SNAPSHOTS_DDL,
    PREDICTION_RESULT_ASSOCIATIONS_DDL,
)

POST_KICKOFF_FORECAST = "POST_KICKOFF_FORECAST"

RESULT_ASSOCIATIONS_SQLITE_DDL = """
CREATE TABLE IF NOT EXISTS prediction_result_associations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fixture_id TEXT NOT NULL,
    stage TEXT NOT NULL,
    fixture_key TEXT NOT NULL,
    result_version INTEGER NOT NULL,
    actual_outcome TEXT NOT NULL,
    home_goals INTEGER NOT NULL,
    away_goals INTEGER NOT NULL,
    result_source_id TEXT NOT NULL,
    result_source_url TEXT NOT NULL,
    result_record_hash TEXT NOT NULL,
    result_observed_at_utc TEXT NOT NULL,
    associated_at_utc TEXT NOT NULL,
    UNIQUE (fixture_id, stage, result_version)
)
"""

EVALUATION_SNAPSHOTS_SQLITE_DDL = """
CREATE TABLE IF NOT EXISTS evaluation_snapshots (
    snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
    scorer_version TEXT NOT NULL,
    model_version TEXT NOT NULL,
    window_start_utc TEXT NOT NULL,
    window_end_utc TEXT NOT NULL,
    snapshot_sha256 TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at_utc TEXT NOT NULL
)
"""

ASSOCIATION_COLUMNS = (
    "fixture_id",
    "stage",
    "fixture_key",
    "result_version",
    "actual_outcome",
    "home_goals",
    "away_goals",
    "result_source_id",
    "result_source_url",
    "result_record_hash",
    "result_observed_at_utc",
    "associated_at_utc",
)

SNAPSHOT_COLUMNS = (
    "scorer_version",
    "model_version",
    "window_start_utc",
    "window_end_utc",
    "snapshot_sha256",
    "payload_json",
    "created_at_utc",
)


def _is_postgres_url(database: str) -> bool:
    return "://" in database


def _utc_now_text() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _connect_write(database: str | Path):
    target = str(database)
    if _is_postgres_url(target):
        return psycopg.connect(target, connect_timeout=15)
    return _sqlite_connect(target)


def _connect_read(database: str | Path):
    target = str(database)
    if _is_postgres_url(target):
        return psycopg.connect(target, connect_timeout=15, autocommit=True)
    return sqlite3.connect(f"file:{target}?mode=ro", uri=True)


def _sqlite_connect(target: str) -> sqlite3.Connection:
    connection = sqlite3.connect(target)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _write_connection(database: str | Path, connect: Callable | None):
    return _connect_write(database) if connect is None else connect(database)


def _read_connection(database: str | Path, connect: Callable | None):
    return _connect_read(database) if connect is None else connect(database)


def ensure_schema(database: str | Path) -> None:
    """Create the association/snapshot tables if missing; idempotent."""
    connection = _connect_write(database)
    try:
        if _is_postgres_url(str(database)):
            connection.execute(PREDICTION_RESULT_ASSOCIATIONS_DDL)
            connection.execute(EVALUATION_SNAPSHOTS_DDL)
        else:
            connection.execute(RESULT_ASSOCIATIONS_SQLITE_DDL)
            connection.execute(EVALUATION_SNAPSHOTS_SQLITE_DDL)
        connection.commit()
    finally:
        connection.close()


def _pre_kickoff_stages(
    stages: Iterable[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    """Reject forecasts made at or after kickoff before association."""
    kept: list[dict[str, Any]] = []
    exclusions: dict[str, list[str]] = {}
    for stage in stages:
        fixture_id = str(stage.get("fixture_id") or "").strip()
        predicted = str(stage.get("predicted_at_utc") or "").strip()
        kickoff = str(stage.get("kickoff_at_utc") or "").strip()
        if predicted and kickoff and predicted >= kickoff:
            exclusions.setdefault(fixture_id, []).append(POST_KICKOFF_FORECAST)
            continue
        kept.append(dict(stage))
    return kept, exclusions


def produce_result_associations(
    database: str | Path,
    stages: Iterable[Mapping[str, Any]],
    fixtures: Mapping[str, Mapping[str, Any]],
    results_by_fixture: Mapping[str, list[dict[str, Any]]],
    *,
    corrections: Iterable[Mapping[str, Any]] = (),
    connect: Callable | None = None,
) -> dict[str, Any]:
    """Elect and persist append-only result associations.

    ``corrections`` are mappings with ``fixture_id``, ``stage``, ``kickoff_at_utc``
    and ``result``; each appends a new result version without rewriting history.
    Returns a summary with the elected associations, exclusions, and write counts.
    """
    pre_kickoff, kickoff_exclusions = _pre_kickoff_stages(stages)
    associations, contract_exclusions = build_associations(
        pre_kickoff, fixtures, results_by_fixture
    )

    if corrections:
        for correction in corrections:
            associations = apply_result_correction(
                associations,
                fixture_id=correction["fixture_id"],
                stage=correction["stage"],
                result=correction["result"],
                kickoff_at_utc=correction.get("kickoff_at_utc"),
            )

    exclusions = {fixture: list(reasons) for fixture, reasons in contract_exclusions.items()}
    if kickoff_exclusions:
        for fixture_id, reasons in kickoff_exclusions.items():
            exclusions.setdefault(fixture_id, []).extend(reasons)

    written = persist_result_associations(database, associations, connect=connect)
    return {
        "associations": [association.as_dict() for association in associations],
        "exclusions": exclusions,
        "written": written,
        "corrections_applied": len(corrections),
    }


def persist_result_associations(
    database: str | Path,
    associations: Iterable[ResultAssociation],
    *,
    connect: Callable | None = None,
) -> int:
    """Insert association rows, skipping rows already present. Returns rows written.

    Rows are keyed by ``(fixture_id, stage, result_version)``; identical rows from
    a re-run are ignored, so the write is idempotent and append-only.
    """
    rows = [association.as_dict() for association in associations]
    if not rows:
        return 0
    connection = _write_connection(database, connect)
    try:
        if _is_postgres_url(str(database)):
            placeholders = ", ".join(["%s"] * len(ASSOCIATION_COLUMNS))
            statement = (
                f"INSERT INTO prediction_result_associations ({', '.join(ASSOCIATION_COLUMNS)}) "
                f"VALUES ({placeholders}) "
                "ON CONFLICT (fixture_id, stage, result_version) DO NOTHING"
            )
            written = 0
            with connection.cursor() as cursor:
                for row in rows:
                    values = [row[column] for column in ASSOCIATION_COLUMNS[:-1]]
                    values.append(_utc_now_text())
                    cursor.execute(statement, values)
                    written += cursor.rowcount
                connection.commit()
        else:
            placeholders = ", ".join(["?"] * len(ASSOCIATION_COLUMNS))
            statement = (
                f"INSERT OR IGNORE INTO prediction_result_associations "
                f"({', '.join(ASSOCIATION_COLUMNS)}) VALUES ({placeholders})"
            )
            written = 0
            with connection:
                for row in rows:
                    values = [row[column] for column in ASSOCIATION_COLUMNS[:-1]]
                    values.append(_utc_now_text())
                    cursor = connection.execute(statement, values)
                    written += cursor.rowcount
        return written
    finally:
        connection.close()


def persist_evaluation_snapshot(
    database: str | Path,
    snapshot: Mapping[str, Any],
    *,
    connect: Callable | None = None,
) -> str:
    """Persist an immutable snapshot; idempotent (same digest skips). Returns the outcome."""
    if not verify_snapshot(snapshot):
        raise ValueError("Refusing to persist an invalid or tampered evaluation snapshot.")
    snapshot = dict(snapshot)
    is_postgres = _is_postgres_url(str(database))
    connection = _write_connection(database, connect)
    try:
        exists = _snapshot_exists(
            connection,
            is_postgres,
            snapshot["window_start_utc"],
            snapshot["window_end_utc"],
            snapshot["scorer_version"],
            snapshot["model_version"],
            snapshot["snapshot_sha256"],
        )
        if exists:
            return "exists"
        payload = Jsonb(snapshot) if _is_postgres_url(str(database)) else json.dumps(
            snapshot, sort_keys=True, separators=(",", ":")
        )
        created = _utc_now_text()
        if _is_postgres_url(str(database)):
            with connection.cursor() as cursor:
                cursor.execute(
                    f"INSERT INTO evaluation_snapshots ({', '.join(SNAPSHOT_COLUMNS)}) "
                    f"VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (
                        snapshot["scorer_version"],
                        snapshot["model_version"],
                        snapshot["window_start_utc"],
                        snapshot["window_end_utc"],
                        snapshot["snapshot_sha256"],
                        payload,
                        created,
                    ),
                )
                connection.commit()
        else:
            with connection:
                connection.execute(
                    f"INSERT OR IGNORE INTO evaluation_snapshots "
                    f"({', '.join(SNAPSHOT_COLUMNS)}) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        snapshot["scorer_version"],
                        snapshot["model_version"],
                        snapshot["window_start_utc"],
                        snapshot["window_end_utc"],
                        snapshot["snapshot_sha256"],
                        payload,
                        created,
                    ),
                )
        return "created"
    finally:
        connection.close()


def _snapshot_exists(
    connection,
    is_postgres: bool,
    window_start: str,
    window_end: str,
    scorer: str,
    model: str,
    digest: str,
) -> bool:
    marker = "%s" if is_postgres else "?"
    cursor = connection.execute(
        f"SELECT 1 FROM evaluation_snapshots WHERE window_start_utc = {marker} "
        f"AND window_end_utc = {marker} AND scorer_version = {marker} "
        f"AND model_version = {marker} AND snapshot_sha256 = {marker}",
        (window_start, window_end, scorer, model, digest),
    )
    return cursor.fetchone() is not None


def load_result_associations(
    database: str | Path,
    *,
    connect: Callable | None = None,
) -> list[dict[str, Any]]:
    """Read every stored association row as a dict (read-only)."""
    connection = _read_connection(database, connect)
    try:
        cursor = connection.execute(
            "SELECT fixture_id, stage, fixture_key, result_version, actual_outcome, "
            "home_goals, away_goals, result_source_id, result_source_url, "
            "result_record_hash, result_observed_at_utc "
            "FROM prediction_result_associations ORDER BY fixture_id, stage, result_version"
        )
        columns = [
            "fixture_id", "stage", "fixture_key", "result_version", "actual_outcome",
            "home_goals", "away_goals", "result_source_id", "result_source_url",
            "result_record_hash", "result_observed_at_utc",
        ]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]
    finally:
        connection.close()


def load_evaluation_snapshots(
    database: str | Path,
    *,
    connect: Callable | None = None,
) -> list[dict[str, Any]]:
    """Read every stored snapshot row (read-only)."""
    connection = _read_connection(database, connect)
    try:
        cursor = connection.execute(
            "SELECT scorer_version, model_version, window_start_utc, window_end_utc, "
            "snapshot_sha256, payload_json FROM evaluation_snapshots "
            "ORDER BY window_start_utc, model_version"
        )
        rows = []
        for row in cursor.fetchall():
            payload = row[5]
            rows.append({
                "scorer_version": row[0],
                "model_version": row[1],
                "window_start_utc": row[2],
                "window_end_utc": row[3],
                "snapshot_sha256": row[4],
                "payload_json": payload if isinstance(payload, str) else json.dumps(payload),
            })
        return rows
    finally:
        connection.close()


def verify_persisted_associations(
    database: str | Path,
    expected: Iterable[ResultAssociation],
    *,
    connect: Callable | None = None,
) -> dict[str, Any]:
    """Verify the stored rows exactly match elected associations (immutability).

    Rebuilds the association set from the same stage/results inputs and compares
    it with what was persisted; any mutation or missing row is reported.
    """
    stored = load_result_associations(database, connect=connect)
    stored_rows = {
        _association_key(row): _row_fingerprint(row)
        for row in stored
    }
    expected_rows = {
        _association_key(item): _row_fingerprint(item)
        for item in expected
    }
    mismatches: list[dict[str, Any]] = []
    for key in sorted(set(stored_rows) | set(expected_rows)):
        stored_fingerprint = stored_rows.get(key)
        expected_fingerprint = expected_rows.get(key)
        if stored_fingerprint != expected_fingerprint:
            mismatches.append({
                "fixture_id": key[0],
                "stage": key[1],
                "result_version": key[2],
                "stored": stored_fingerprint,
                "expected": expected_fingerprint,
            })
    return {
        "matches": not mismatches,
        "stored_rows": len(stored_rows),
        "expected_rows": len(expected_rows),
        "mismatches": mismatches,
    }


_FINGERPRINT_FIELDS = (
    "fixture_id", "stage", "fixture_key", "result_version", "actual_outcome",
    "home_goals", "away_goals", "result_source_id", "result_source_url",
    "result_record_hash", "result_observed_at_utc",
)


def _association_key(item: Any) -> tuple[str, str, int]:
    if isinstance(item, Mapping):
        return (str(item["fixture_id"]), str(item["stage"]), int(item["result_version"]))
    return (item.fixture_id, item.stage, item.result_version)


def _association_value(item: Any, field: str) -> Any:
    if isinstance(item, Mapping):
        return item.get(field)
    return getattr(item, field, None)


def _row_fingerprint(item: Any) -> tuple[Any, ...]:
    return tuple(_association_value(item, field) for field in _FINGERPRINT_FIELDS)