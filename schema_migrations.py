"""Ordered, recorded schema migrations for the PostgreSQL prediction stores.

The DDL constants are the single source of truth: the stores import them for
their create-if-needed path, and the runner applies and records them in order.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass

# Serialises concurrent deploys of the migration runner (pg_advisory_xact_lock).
ADVISORY_LOCK_KEY = 0x5F00D1E5

_ENSURED: set[str] = set()


def schema_ensure_key(target: str) -> str:
    """Fingerprint a database target; the raw URL must not sit in module state."""
    return hashlib.sha256(str(target).encode("utf-8")).hexdigest()


def schema_already_ensured(target: str) -> bool:
    return schema_ensure_key(target) in _ENSURED


def mark_schema_ensured(target: str) -> None:
    _ENSURED.add(schema_ensure_key(target))


def forget_ensured_schemas() -> None:
    """Drop the per-process cache so a test cannot inherit another's state."""
    _ENSURED.clear()


PREDICTION_LEDGER_DDL = """
CREATE TABLE IF NOT EXISTS prediction_ledger (
    record_id TEXT PRIMARY KEY,
    payload JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
)
"""

PREDICTION_STAGES_DDL = """
CREATE TABLE IF NOT EXISTS prediction_stages (
    id BIGSERIAL PRIMARY KEY,
    fixture_id TEXT NOT NULL,
    stage TEXT NOT NULL,
    predicted_at_utc TEXT NOT NULL,
    model_version TEXT NOT NULL,
    mapping_version TEXT,
    status TEXT NOT NULL,
    feature_record_sha256 TEXT,
    feature_record_generated_at_utc TEXT,
    record_sha256 TEXT NOT NULL,
    record_json JSONB NOT NULL,
    created_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (fixture_id, stage)
)
"""

# Applies the provenances to stores that pre-date them. One statement so the
# migration runner executes it atomically; columns are nullable at the schema
# layer because validation (the data gate) enforces them on every write.
ADD_PREDICTION_STAGE_FEATURE_PROVENANCE_DDL = """
ALTER TABLE prediction_stages
    ADD COLUMN IF NOT EXISTS feature_record_sha256 TEXT,
    ADD COLUMN IF NOT EXISTS feature_record_generated_at_utc TEXT
"""

PREDICTION_RESULT_ASSOCIATIONS_DDL = """
CREATE TABLE IF NOT EXISTS prediction_result_associations (
    id BIGSERIAL PRIMARY KEY,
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
    associated_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (fixture_id, stage, result_version)
)
"""

EVALUATION_SNAPSHOTS_DDL = """
CREATE TABLE IF NOT EXISTS evaluation_snapshots (
    snapshot_id BIGSERIAL PRIMARY KEY,
    scorer_version TEXT NOT NULL,
    model_version TEXT NOT NULL,
    window_start_utc TEXT NOT NULL,
    window_end_utc TEXT NOT NULL,
    snapshot_sha256 TEXT NOT NULL,
    payload_json JSONB NOT NULL,
    created_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW()
)
"""

MIGRATIONS_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
)
"""


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    statement: str


MIGRATIONS = (
    Migration(1, "create_prediction_ledger", PREDICTION_LEDGER_DDL),
    Migration(2, "create_prediction_stages", PREDICTION_STAGES_DDL),
    Migration(
        3,
        "add_prediction_stage_feature_provenance",
        ADD_PREDICTION_STAGE_FEATURE_PROVENANCE_DDL,
    ),
    Migration(4, "create_prediction_result_associations", PREDICTION_RESULT_ASSOCIATIONS_DDL),
    Migration(5, "create_evaluation_snapshots", EVALUATION_SNAPSHOTS_DDL),
)


def pending_migrations(applied) -> list[Migration]:
    """Return migrations whose version has not been recorded, in order."""
    recorded = {int(version) for version in applied}
    return [migration for migration in MIGRATIONS if migration.version not in recorded]


def applied_versions(cursor) -> set[int]:
    cursor.execute(MIGRATIONS_TABLE_DDL)
    cursor.execute("SELECT version FROM schema_migrations")
    return {int(row[0]) for row in cursor.fetchall()}


def ensure_schema(cursor) -> list[int]:
    """Apply pending migrations on an open cursor and return their versions."""
    applied = applied_versions(cursor)
    completed: list[int] = []
    for migration in pending_migrations(applied):
        cursor.execute(migration.statement)
        cursor.execute(
            "INSERT INTO schema_migrations (version, name) VALUES (%s, %s) "
            "ON CONFLICT (version) DO NOTHING",
            (migration.version, migration.name),
        )
        completed.append(migration.version)
    return completed
