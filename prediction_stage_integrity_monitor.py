"""Read-only integrity audit for the immutable ``prediction_stages`` store.

The monitor reads every ``prediction_stages`` row and verifies the invariants
the writer (``prediction_stage_store`` / ``prediction_stage_postgres``) is
supposed to guarantee:

- one row per (fixture_id, stage) in lifecycle order early -> updated -> final,
  with strictly increasing prediction timestamps;
- every required field present (fixture_id, stage, predicted_at_utc,
  kickoff_at_utc, model_version, mapping_id, mapping_sha256,
  feature_schema_version, evidence_ids, status, record_sha256);
- a supported stage, and a status that is not ``BLOCKED``;
- ``predicted_at_utc`` is a timezone-aware UTC instant, strictly before kickoff;
- probabilities, when present, are a home/draw/away triple in [0, 1]
  summing to one;
- ``mapping_sha256`` is a lowercase 64-char hex digest and ``evidence_ids`` is a
  non-empty array of non-empty strings;
- ``record_sha256`` matches the record content (immutability) and agrees with
  the typed column;
- the typed fixture/stage/timestamp columns agree with the JSON payload.

An empty store reports ``empty`` rather than ``success``; a missing table or
connection failure reports ``failed_closed``. The monitor never writes.
"""
from __future__ import annotations

import json
import os
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from prediction_stage_store import (
    REQUIRED_FIELDS,
    STAGES,
    PredictionStageStoreError,
    chronological,
    stage_record_digest,
    utc_moment,
    validate_probabilities,
)

SELECT_STAGES_SQL = """
SELECT fixture_id, stage, predicted_at_utc, record_sha256, record_json
FROM prediction_stages
ORDER BY predicted_at_utc, id
"""

MAX_REPORTED_VIOLATIONS = 50


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _read_only_connect(database_url: str):
    import psycopg

    return psycopg.connect(
        database_url,
        connect_timeout=10,
        options="-c default_transaction_read_only=on",
    )


def fetch_stage_rows(database_url: str, *, connect=None) -> list[Any]:
    """Return raw ``(fixture_id, stage, predicted_at_utc, record_sha256, record_json)`` rows."""
    if not database_url:
        raise ValueError("OPENFOOTY_PREDICTION_DATABASE_URL/DATABASE_URL is required.")
    connector = connect or _read_only_connect
    with connector(database_url) as connection, connection.cursor() as cursor:
        cursor.execute(SELECT_STAGES_SQL)
        return list(cursor.fetchall())


def _violation(fixture_id: str, code: str, detail: str) -> dict[str, str]:
    return {"fixture_id": fixture_id or "", "code": code, "detail": detail}


def _as_record(value: Any) -> Mapping[str, Any]:
    if isinstance(value, Mapping):
        return value
    if isinstance(value, str):
        return json.loads(value)
    raise TypeError(f"record_json is {type(value).__name__}")


def _is_lower_hex_digest(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(char in "0123456789abcdef" for char in value)
    )


def _recomputed_digest(record: Mapping[str, Any]) -> str | None:
    body = {key: value for key, value in record.items() if key != "record_sha256"}
    try:
        return stage_record_digest(body)
    except (TypeError, ValueError):
        return None


def _check_record(record: Any) -> list[dict[str, str]]:
    """Return violation codes for one immutable stage record (never raises)."""
    if not isinstance(record, Mapping):
        return [_violation("", "record_not_object", type(record).__name__)]
    fixture_id = str(record.get("fixture_id") or "").strip()
    problems: list[dict[str, str]] = []

    missing = [field for field in REQUIRED_FIELDS if not record.get(field)]
    if missing:
        problems.append(
            _violation(fixture_id, "missing_fields", "missing: " + ", ".join(missing))
        )

    stage = str(record.get("stage") or "").strip()
    if stage not in STAGES:
        problems.append(_violation(fixture_id, "unsupported_stage", repr(stage)))

    if str(record.get("status") or "").strip().upper() == "BLOCKED":
        problems.append(
            _violation(fixture_id, "blocked_stage_record", "blocked records cannot be persisted")
        )

    predicted = utc_moment(record.get("predicted_at_utc"))
    kickoff = utc_moment(record.get("kickoff_at_utc"))
    if predicted is None:
        problems.append(
            _violation(
                fixture_id,
                "missing_or_invalid_prediction_timestamp",
                "predicted_at_utc must be a timezone-aware ISO-8601 UTC instant",
            )
        )
    if kickoff is None:
        problems.append(
            _violation(
                fixture_id,
                "missing_or_invalid_kickoff_timestamp",
                "kickoff_at_utc must be a timezone-aware ISO-8601 UTC instant",
            )
        )
    elif predicted is not None and predicted >= kickoff:
        problems.append(
            _violation(
                fixture_id,
                "post_kickoff_prediction",
                f"predicted_at {predicted.isoformat()} is at or after kickoff",
            )
        )

    probabilities = record.get("probabilities")
    if probabilities is not None:
        try:
            validate_probabilities(probabilities)
        except PredictionStageStoreError as exc:
            problems.append(_violation(fixture_id, "invalid_probabilities", str(exc)))

    if not _is_lower_hex_digest(record.get("mapping_sha256")):
        problems.append(
            _violation(
                fixture_id,
                "invalid_mapping_sha256",
                "mapping_sha256 must be a lowercase 64-char SHA-256 digest",
            )
        )

    evidence_ids = record.get("evidence_ids")
    if (
        not isinstance(evidence_ids, list)
        or not evidence_ids
        or not all(isinstance(value, str) and value.strip() for value in evidence_ids)
    ):
        problems.append(
            _violation(
                fixture_id,
                "invalid_evidence_ids",
                "evidence_ids must be a non-empty array of non-empty strings",
            )
        )

    stored_digest = str(record.get("record_sha256") or "").strip()
    recomputed = _recomputed_digest(record)
    if recomputed is None:
        problems.append(
            _violation(fixture_id, "record_not_json_serializable", "record content cannot be digested")
        )
    elif stored_digest and stored_digest != recomputed:
        problems.append(
            _violation(
                fixture_id,
                "record_sha256_mismatch",
                "stored record_sha256 does not match the record content",
            )
        )

    return problems


def _check_typed_columns(
    fixture_id: str, stage: str, predicted_at: str, stored_sha: str, record: Mapping[str, Any]
) -> list[dict[str, str]]:
    """Verify the typed columns and the JSON payload agree on identity."""
    problems: list[dict[str, str]] = []
    if record.get("stage") != stage:
        problems.append(
            _violation(fixture_id, "typed_stage_mismatch", f"column stage {stage!r} != payload {record.get('stage')!r}")
        )
    if str(record.get("predicted_at_utc") or "") != str(predicted_at or ""):
        problems.append(
            _violation(fixture_id, "typed_timestamp_mismatch", "column predicted_at_utc != payload predicted_at_utc")
        )
    if stored_sha and str(record.get("record_sha256") or "") != stored_sha:
        problems.append(
            _violation(fixture_id, "typed_sha_mismatch", "column record_sha256 != payload record_sha256")
        )
    return problems


def _check_chain(fixture_id: str, records: list[Mapping[str, Any]]) -> list[dict[str, str]]:
    """Per-fixture lifecycle invariants: unique stages, order, increasing time."""
    problems: list[dict[str, str]] = []
    seen_stages: set[str] = set()
    last_stage_index = -1
    last_predicted = None
    for record in chronological(records):
        stage = str(record.get("stage") or "").strip()
        if stage in seen_stages:
            problems.append(
                _violation(fixture_id, "duplicate_stage", f"{stage!r} appears more than once")
            )
        else:
            seen_stages.add(stage)
        if stage in STAGES:
            index = STAGES.index(stage)
            if last_stage_index >= 0 and index < last_stage_index:
                problems.append(
                    _violation(
                        fixture_id,
                        "non_chronological_stages",
                        "stages must follow early -> updated -> final order",
                    )
                )
            last_stage_index = index
        predicted = utc_moment(record.get("predicted_at_utc"))
        if predicted is not None:
            if last_predicted is not None and predicted <= last_predicted:
                problems.append(
                    _violation(
                        fixture_id,
                        "non_increasing_prediction_timestamps",
                        "prediction timestamps must be strictly increasing within a fixture",
                    )
                )
            last_predicted = predicted
    return problems


def run_stage_audit(
    database_url: str, *, connect=None, now: str | None = None
) -> dict:
    """Audit every prediction_stages row read-only and report violations."""
    checked_at = now or utc_now()
    try:
        rows = fetch_stage_rows(database_url, connect=connect)
    except Exception as exc:  # noqa: BLE001 - fail closed on any database error
        return {
            "status": "failed_closed",
            "checked_rows": 0,
            "violation_count": 0,
            "violations": [],
            "error": f"{type(exc).__name__}: {exc}",
            "checked_at_utc": checked_at,
        }

    violations: list[dict[str, str]] = []
    records: list[Mapping[str, Any]] = []
    for row in rows:
        if not isinstance(row, (tuple, list)) or len(row) < 5:
            violations.append(
                _violation("", "malformed_row", f"unexpected row shape {type(row).__name__}")
            )
            continue
        fixture_id = str(row[0] or "")
        stage = str(row[1] or "")
        predicted_at = str(row[2] or "")
        stored_sha = str(row[3] or "")
        try:
            record = _as_record(row[4])
        except (TypeError, ValueError) as exc:
            violations.append(_violation(fixture_id, "record_not_json", str(exc)))
            continue
        if not isinstance(record, Mapping):
            violations.extend(_check_record(record))
            continue
        violations.extend(_check_record(record))
        violations.extend(_check_typed_columns(fixture_id, stage, predicted_at, stored_sha, record))
        records.append(record)

    by_fixture: dict[str, list[Mapping[str, Any]]] = {}
    for record in records:
        by_fixture.setdefault(str(record.get("fixture_id") or ""), []).append(record)
    for fixture_id, chain in by_fixture.items():
        violations.extend(_check_chain(fixture_id, chain))

    if not rows:
        status = "empty"
    elif violations:
        status = "failed"
    else:
        status = "success"
    return {
        "status": status,
        "checked_rows": len(rows),
        "checked_fixtures": len(by_fixture),
        "violation_count": len(violations),
        "violations": violations[:MAX_REPORTED_VIOLATIONS],
        "checked_at_utc": checked_at,
    }


def main(environ: Mapping[str, str] | None = None, *, connect=None) -> int:
    env = os.environ if environ is None else environ
    database_url = str(
        env.get("OPENFOOTY_PREDICTION_DATABASE_URL") or env.get("DATABASE_URL") or ""
    ).strip()
    if not database_url:
        print(
            json.dumps(
                {
                    "status": "not_configured",
                    "reason": "OPENFOOTY_PREDICTION_DATABASE_URL is not configured "
                    "for this repository.",
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 0

    result = run_stage_audit(database_url, connect=connect)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["status"] in ("success", "empty") else 1


if __name__ == "__main__":
    raise SystemExit(main())