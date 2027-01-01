"""Immutable prediction-stage storage.

Each stage is a separate row. A repeated stage with identical content is
idempotent; a repeated stage with different content is rejected. Rows are never
updated or deleted, so an early forecast cannot be rewritten by a later one.
"""
from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from schema_migrations import mark_schema_ensured, schema_already_ensured
from prediction_feature_provenance import (
    FeatureProvenanceError,
    validate_feature_provenance,
)

STAGES = ("early", "updated", "final")
REQUIRED_FIELDS = (
    "fixture_id",
    "stage",
    "predicted_at_utc",
    "kickoff_at_utc",
    "model_version",
    "mapping_id",
    "mapping_sha256",
    "feature_schema_version",
    "evidence_ids",
    "status",
    "feature_record_sha256",
    "feature_record_generated_at_utc",
    "record_sha256",
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS prediction_stages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fixture_id TEXT NOT NULL,
    stage TEXT NOT NULL,
    predicted_at_utc TEXT NOT NULL,
    model_version TEXT NOT NULL,
    mapping_version TEXT,
    status TEXT NOT NULL,
    record_sha256 TEXT NOT NULL,
    record_json TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    UNIQUE (fixture_id, stage)
)
"""


class PredictionStageStoreError(ValueError):
    """A stage record is malformed or cannot be stored safely."""


class ImmutableStageConflict(PredictionStageStoreError):
    """A different record already exists for this fixture and stage."""


PROBABILITY_TRIPLES = (
    ("home", "draw", "away"),
    ("home_win", "draw", "away_win"),
)
PROBABILITY_SUM_TOLERANCE = 0.006


def validate_probabilities(probabilities: Any) -> dict[str, float]:
    """Three-way probabilities that are real numbers in [0, 1] and sum to one.

    A record whose triple sums to 100 or to 0.8 is not a forecast of anything;
    storing it would corrupt every later Brier and log-loss calculation.
    """
    if not isinstance(probabilities, Mapping):
        raise PredictionStageStoreError("probabilities must be an object.")
    triple = next(
        (keys for keys in PROBABILITY_TRIPLES if all(key in probabilities for key in keys)),
        None,
    )
    if triple is None:
        raise PredictionStageStoreError(
            "probabilities must contain home, draw and away."
        )
    values: dict[str, float] = {}
    for key in triple:
        value = probabilities[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise PredictionStageStoreError(
                f"probability {key} must be a number, not {type(value).__name__}."
            )
        number = float(value)
        if not math.isfinite(number) or number < 0.0 or number > 1.0:
            raise PredictionStageStoreError(
                f"probability {key} must be between 0 and 1."
            )
        values[key] = number
    total = sum(values.values())
    if abs(total - 1.0) > PROBABILITY_SUM_TOLERANCE:
        raise PredictionStageStoreError(
            f"probabilities must sum to 1.0, not {round(total, 6)}."
        )
    return values


def validate_forecast_moment(predicted_at_utc: Any, kickoff_at_utc: Any) -> None:
    """A forecast stamped at or after kickoff is hindsight, not a forecast.

    Both moments are parsed, so ``…Z`` and ``…+01:00`` compare as instants rather
    than as text.
    """
    predicted = utc_moment(predicted_at_utc)
    kickoff = utc_moment(kickoff_at_utc)
    if predicted is None or kickoff is None:
        return
    if predicted >= kickoff:
        raise PredictionStageStoreError(
            "predicted_at_utc must be before kickoff_at_utc; a forecast recorded "
            "at or after kickoff cannot be scored as a prediction."
        )


def utc_moment(value: Any) -> datetime | None:
    """Parse an ISO-8601 timestamp as aware UTC; None when blank, naive or invalid."""
    if isinstance(value, bool) or value in (None, ""):
        return None
    try:
        parsed = datetime.fromisoformat(str(value).strip())
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(UTC)


def canonical_utc_timestamp(value: Any) -> Any:
    """One spelling per instant, so the stored text sorts chronologically.

    Values that cannot be parsed pass through unchanged;
    ``validate_stage_record`` is the gate that rejects them.
    """
    moment = utc_moment(value)
    if moment is None:
        return value
    timespec = "microseconds" if moment.microsecond else "seconds"
    return moment.isoformat(timespec=timespec).replace("+00:00", "Z")


def chronological(
    records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Order by parsed prediction time; SQL text order is wrong across UTC spellings."""
    return sorted(
        records,
        key=lambda record: utc_moment(record.get("predicted_at_utc"))
        or datetime.max.replace(tzinfo=UTC),
    )


def same_kickoff(left: Any, right: Any) -> bool:
    left_moment, right_moment = utc_moment(left), utc_moment(right)
    if left_moment is not None and right_moment is not None:
        return left_moment == right_moment
    return str(left or "") == str(right or "")


def latest_moment(values: list[Any]) -> datetime | None:
    moments = [m for m in (utc_moment(value) for value in values) if m is not None]
    return max(moments) if moments else None


def stage_record_digest(payload: Any) -> str:
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _connect(path: str | Path, *, ensure_schema: bool = True) -> sqlite3.Connection:
    """Open the store; the schema is created once per process, not per call."""
    connection = sqlite3.connect(str(path))
    connection.row_factory = sqlite3.Row
    if ensure_schema and not schema_already_ensured(str(path)):
        connection.execute(SCHEMA)
        mark_schema_ensured(str(path))
    return connection


def validate_stage_record(record: Mapping[str, Any]) -> str:
    if not isinstance(record, Mapping):
        raise PredictionStageStoreError("Stage record must be an object.")
    missing = [field for field in REQUIRED_FIELDS if not record.get(field)]
    if missing:
        raise PredictionStageStoreError("Stage record is missing: " + ", ".join(missing))
    if record["stage"] not in STAGES:
        raise PredictionStageStoreError(f"Unsupported stage: {record['stage']!r}")
    if str(record["status"]).upper() == "BLOCKED":
        raise PredictionStageStoreError(
            "Blocked records cannot be persisted as forecast stages."
        )
    for field in ("predicted_at_utc", "kickoff_at_utc"):
        if utc_moment(record[field]) is None:
            raise PredictionStageStoreError(
                f"{field} must be an ISO-8601 timestamp with a UTC offset."
            )
    validate_forecast_moment(record["predicted_at_utc"], record["kickoff_at_utc"])
    if record.get("probabilities") is not None:
        validate_probabilities(record["probabilities"])
    digest_value = record["mapping_sha256"]
    if (
        not isinstance(digest_value, str)
        or digest_value != digest_value.strip().lower()
        or len(digest_value) != 64
        or any(char not in "0123456789abcdef" for char in digest_value)
    ):
        raise PredictionStageStoreError("mapping_sha256 must be a lowercase SHA-256 digest.")
    evidence_ids = record["evidence_ids"]
    if not isinstance(evidence_ids, list) or not evidence_ids:
        raise PredictionStageStoreError("evidence_ids must be a non-empty array.")
    if not all(isinstance(value, str) and value.strip() for value in evidence_ids):
        raise PredictionStageStoreError("evidence_ids must contain non-empty strings.")
    try:
        validate_feature_provenance(record)
    except FeatureProvenanceError as error:
        raise PredictionStageStoreError(str(error)) from error
    body = {key: value for key, value in record.items() if key != "record_sha256"}
    digest = stage_record_digest(body)
    if record["record_sha256"] != digest:
        raise PredictionStageStoreError("record_sha256 does not match the record content.")
    return digest


def save_prediction_stage(
    path: str | Path, record: Mapping[str, Any]
) -> dict[str, Any]:
    """Insert one immutable stage record; never update an existing row."""
    digest = validate_stage_record(record)
    payload = json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    created = datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    connection = _connect(path)
    try:
        existing_rows = connection.execute(
            "SELECT record_json FROM prediction_stages WHERE fixture_id = ?",
            (record["fixture_id"],),
        ).fetchall()
        existing_stage_indexes = []
        existing_predicted = []
        for existing_row in existing_rows:
            existing = json.loads(existing_row["record_json"])
            if not same_kickoff(
                existing.get("kickoff_at_utc"), record.get("kickoff_at_utc")
            ):
                raise ImmutableStageConflict(
                    "The fixture kickoff changed; a rescheduled fixture needs a new "
                    "fixture identity and a new forecast."
                )
            if (
                existing.get("stage") == record["stage"]
                and existing.get("record_sha256") == digest
            ):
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
        latest = latest_moment(existing_predicted)
        if latest is not None and utc_moment(record["predicted_at_utc"]) <= latest:
            raise ImmutableStageConflict(
                "A new stage must be predicted after every saved stage."
            )
        connection.execute(
            """
            INSERT INTO prediction_stages
                (fixture_id, stage, predicted_at_utc, model_version, mapping_version,
                 status, record_sha256, record_json, created_at_utc)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record["fixture_id"],
                record["stage"],
                record["predicted_at_utc"],
                record["model_version"],
                record.get("mapping_version"),
                record["status"],
                digest,
                payload,
                created,
            ),
        )
        connection.commit()
    except sqlite3.IntegrityError as error:
        existing = connection.execute(
            "SELECT record_sha256, record_json FROM prediction_stages WHERE fixture_id = ? AND stage = ?",
            (record["fixture_id"], record["stage"]),
        ).fetchone()
        if existing is None:
            raise PredictionStageStoreError("Stage insert failed for an unknown reason.") from error
        if existing["record_sha256"] != digest:
            raise ImmutableStageConflict(
                "A different record already exists for this fixture and stage; "
                "save a new stage instead of rewriting history."
            ) from error
        return json.loads(existing["record_json"])
    finally:
        connection.close()
    return dict(record)


def load_prediction_stages(
    path: str | Path, *, fixture_id: str | None = None
) -> list[dict[str, Any]]:
    if not Path(path).is_file():
        return []
    connection = _connect(path, ensure_schema=False)
    try:
        if fixture_id is None:
            rows = connection.execute(
                "SELECT record_json FROM prediction_stages ORDER BY predicted_at_utc, id"
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT record_json FROM prediction_stages WHERE fixture_id = ? ORDER BY predicted_at_utc, id",
                (fixture_id,),
            ).fetchall()
    finally:
        connection.close()
    return chronological([json.loads(row["record_json"]) for row in rows])


def verify_stage_records(
    records: list[dict[str, Any]],
    *,
    fixture_id: str,
    allow_cross_mapping: bool = False,
) -> dict[str, Any]:
    """Check that saved stages are chronological, immutable and comparable."""
    stages = [record["stage"] for record in records]
    if len(stages) != len(set(stages)):
        raise PredictionStageStoreError("Duplicate stage records exist for this fixture.")
    moments = [utc_moment(record.get("predicted_at_utc")) for record in records]
    if any(moment is None for moment in moments) or moments != sorted(moments):
        raise PredictionStageStoreError("Stage records are not in chronological order.")
    stage_indexes = [STAGES.index(stage) for stage in stages]
    if stage_indexes != sorted(stage_indexes):
        raise PredictionStageStoreError("Stage records are not in lifecycle order.")
    kickoffs = {
        utc_moment(record.get("kickoff_at_utc")) or str(record.get("kickoff_at_utc") or "")
        for record in records
    }
    if len(kickoffs) > 1:
        raise PredictionStageStoreError("Stage records disagree about the kickoff.")
    mapping_values = [str(record.get("mapping_id") or "").strip() for record in records]
    mapping_ids = {value for value in mapping_values if value}
    if len(mapping_ids) > 1 and not allow_cross_mapping:
        raise PredictionStageStoreError(
            "Stage records use different mapping_id values; label the comparison as cross-mapping."
        )
    return {
        "fixture_id": fixture_id,
        "stages": stages,
        "record_count": len(records),
        "immutable": True,
        "rewritten": False,
        "mapping_id": (
            next(iter(mapping_ids))
            if len(mapping_ids) == 1 and all(mapping_values)
            else None
        ),
        "cross_mapping": len(mapping_ids) > 1,
    }


def verify_stage_chain(path: str | Path, *, fixture_id: str) -> dict[str, Any]:
    return verify_stage_records(
        load_prediction_stages(path, fixture_id=fixture_id), fixture_id=fixture_id
    )


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    save = subparsers.add_parser("save")
    save.add_argument("--database", required=True)
    save.add_argument("--record", required=True)
    load = subparsers.add_parser("load")
    load.add_argument("--database", required=True)
    load.add_argument("--fixture-id")
    verify = subparsers.add_parser("verify")
    verify.add_argument("--database", required=True)
    verify.add_argument("--fixture-id", required=True)
    args = parser.parse_args()
    if args.command == "save":
        record = json.loads(Path(args.record).read_text(encoding="utf-8"))
        saved = save_prediction_stage(args.database, record)
        print(json.dumps({"saved": True, "record_sha256": saved["record_sha256"]}, sort_keys=True))
    elif args.command == "load":
        print(json.dumps(load_prediction_stages(args.database, fixture_id=args.fixture_id), indent=2))
    else:
        print(json.dumps(verify_stage_chain(args.database, fixture_id=args.fixture_id), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
