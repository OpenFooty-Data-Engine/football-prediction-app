"""Read-only validation of feature snapshots stored in ledger payloads.

Feature snapshots live inside ``prediction_ledger.payload["feature_snapshot_json"]``,
so this monitor reads the same table as the ledger audit and checks the
before-kickoff invariants that ``prediction_evaluation.build_prediction_record``
writes: a parseable capture time, a schema version, and a
``feature_snapshot_before_kickoff`` flag that matches the timestamps.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any, Mapping

from prediction_ledger_integrity_monitor import (
    MAX_REPORTED_VIOLATIONS,
    fetch_ledger_rows,
    utc_now,
)


def _parse_timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _violation(record_id: str, code: str, detail: str) -> dict[str, str]:
    return {"record_id": record_id, "code": code, "detail": detail}


def _check_snapshot(record_id: str, payload: Mapping[str, Any]) -> list[dict[str, str]]:
    raw = payload.get("feature_snapshot_json")
    if raw in (None, ""):
        return []

    try:
        snapshot = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError) as exc:
        return [_violation(record_id, "snapshot_not_json", str(exc))]
    if not isinstance(snapshot, Mapping):
        return [_violation(record_id, "snapshot_not_object", type(snapshot).__name__)]

    problems: list[dict[str, str]] = []
    schema_version = str(
        snapshot.get("schema_version") or payload.get("feature_snapshot_schema_version") or ""
    )
    if not schema_version:
        problems.append(
            _violation(record_id, "snapshot_schema_missing", "snapshot has no schema_version")
        )

    predicted_at = _parse_timestamp(payload.get("predicted_at"))
    captured_at = _parse_timestamp(
        snapshot.get("captured_at") or payload.get("feature_snapshot_at")
    )
    if captured_at is None:
        problems.append(
            _violation(record_id, "snapshot_captured_at_invalid", "captured_at is not a timestamp")
        )
    elif predicted_at is not None and captured_at > predicted_at:
        problems.append(
            _violation(
                record_id,
                "snapshot_after_prediction",
                f"captured_at {captured_at.isoformat()} is after predicted_at {predicted_at.isoformat()}",
            )
        )

    kickoff_at = _parse_timestamp(payload.get("kickoff_at"))
    if kickoff_at is not None and captured_at is not None and predicted_at is not None:
        expected = captured_at <= predicted_at and predicted_at < kickoff_at and captured_at < kickoff_at
        if bool(payload.get("feature_snapshot_before_kickoff")) != expected:
            problems.append(
                _violation(
                    record_id,
                    "snapshot_before_kickoff_flag_mismatch",
                    f"flag={payload.get('feature_snapshot_before_kickoff')!r} expected={expected}",
                )
            )
    return problems


def run_feature_snapshot_validation(
    database_url: str, *, connect=None, now: str | None = None
) -> dict:
    """Validate every ledger-embedded feature snapshot read-only."""
    checked_at = now or utc_now()
    try:
        rows = fetch_ledger_rows(database_url, connect=connect)
    except Exception as exc:
        return {
            "status": "failed_closed",
            "checked_rows": 0,
            "skipped_rows": 0,
            "violation_count": 0,
            "violations": [],
            "error": f"{type(exc).__name__}: {exc}",
            "checked_at_utc": checked_at,
        }

    violations: list[dict[str, str]] = []
    checked_rows = 0
    skipped_rows = 0
    for row in rows:
        if not isinstance(row, (tuple, list)) or len(row) < 2:
            violations.append(
                _violation("", "malformed_row", f"unexpected row shape {type(row).__name__}")
            )
            continue
        record_id = str(row[0] or "")
        payload = row[1]
        if not isinstance(payload, Mapping):
            skipped_rows += 1
            continue
        if payload.get("feature_snapshot_json") in (None, ""):
            skipped_rows += 1
            continue
        checked_rows += 1
        violations.extend(_check_snapshot(record_id, payload))

    return {
        "status": "failed" if violations else "success",
        "checked_rows": checked_rows,
        "skipped_rows": skipped_rows,
        "violation_count": len(violations),
        "violations": violations[:MAX_REPORTED_VIOLATIONS],
        "checked_at_utc": checked_at,
    }


def main(environ: Mapping[str, str] | None = None, *, connect=None) -> int:
    env = os.environ if environ is None else environ
    database_url = str(env.get("DATABASE_URL") or "").strip()
    if not database_url:
        print(
            json.dumps(
                {
                    "status": "not_configured",
                    "reason": "DATABASE_URL is not configured for this repository.",
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 0

    result = run_feature_snapshot_validation(database_url, connect=connect)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["status"] == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
