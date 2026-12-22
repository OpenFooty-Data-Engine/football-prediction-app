"""Read-only integrity audit for the PostgreSQL prediction ledger.

The monitor never writes. It opens a read-only transaction, reads every ledger
row and checks the invariants the writer is supposed to guarantee: stable record
IDs, JSON-safe payloads and model probability vectors that sum to 100.

A monitor that cannot reach the database reports ``failed_closed``; it never
reports success without having read the rows.
"""
from __future__ import annotations

import json
import os
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

SELECT_LEDGER_SQL = """
SELECT record_id, payload, created_at, updated_at
FROM prediction_ledger
ORDER BY created_at ASC, record_id ASC
"""

PROBABILITY_FIELDS = ("model_home_win", "model_draw", "model_away_win")


def _timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


def _stage(payload: Mapping[str, Any]) -> str:
    return str(payload.get("stage") or payload.get("forecast_stage") or "unspecified").strip() or "unspecified"


def _superseded(payload: Mapping[str, Any]) -> bool:
    return bool(
        str(payload.get("superseded_by_record_id") or "").strip()
        or str(payload.get("superseded_at_utc") or "").strip()
    )
PROBABILITY_TOLERANCE = 0.01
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


def fetch_ledger_rows(database_url: str, *, connect=None) -> list[Any]:
    """Return raw ``(record_id, payload, created_at, updated_at)`` rows."""
    if not database_url:
        raise ValueError("DATABASE_URL is required.")
    connector = connect or _read_only_connect
    with connector(database_url) as connection, connection.cursor() as cursor:
        cursor.execute(SELECT_LEDGER_SQL)
        return list(cursor.fetchall())


def _violation(record_id: str, code: str, detail: str) -> dict[str, str]:
    return {"record_id": record_id, "code": code, "detail": detail}


def _check_payload(record_id: str, payload: Any) -> list[dict[str, str]]:
    if not isinstance(payload, Mapping):
        return [_violation(record_id, "payload_not_object", type(payload).__name__)]

    problems: list[dict[str, str]] = []
    try:
        json.dumps(dict(payload), ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        problems.append(_violation(record_id, "payload_not_json_safe", str(exc)))

    payload_id = str(payload.get("record_id") or "").strip()
    if not payload_id:
        problems.append(
            _violation(record_id, "missing_payload_record_id", "payload has no record_id")
        )
    elif payload_id != record_id:
        problems.append(
            _violation(
                record_id,
                "record_id_mismatch",
                f"payload record_id is {payload_id!r}",
            )
        )

    values = [payload.get(field) for field in PROBABILITY_FIELDS]
    if all(
        isinstance(value, (int, float)) and not isinstance(value, bool)
        for value in values
    ):
        total = float(sum(values))
        if abs(total - 100.0) > PROBABILITY_TOLERANCE:
            problems.append(
                _violation(
                    record_id,
                    "probability_sum",
                    f"model probabilities sum to {total:.4f}, expected 100",
                )
            )
    return problems


def run_ledger_audit(database_url: str, *, connect=None, now: str | None = None) -> dict:
    """Audit every ledger row read-only and report violations."""
    checked_at = now or utc_now()
    try:
        rows = fetch_ledger_rows(database_url, connect=connect)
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
    seen: set[str] = set()
    forecast_keys: dict[tuple[str, str], str] = {}
    for row in rows:
        if not isinstance(row, (tuple, list)) or len(row) < 2:
            violations.append(
                _violation("", "malformed_row", f"unexpected row shape {type(row).__name__}")
            )
            continue
        record_id = str(row[0] or "")
        if not record_id:
            violations.append(_violation("", "missing_record_id", "ledger row has no record_id"))
        elif record_id in seen:
            violations.append(
                _violation(record_id, "duplicate_record_id", "record_id appears more than once")
            )
        seen.add(record_id)
        payload = row[1]
        violations.extend(_check_payload(record_id, payload))
        if isinstance(payload, Mapping) and not _superseded(payload):
            fixture_id = str(payload.get("fixture_id") or "").strip()
            if fixture_id:
                key = (fixture_id, _stage(payload))
                if key in forecast_keys:
                    violations.append(
                        _violation(
                            record_id,
                            "duplicate_fixture_stage",
                            f"another active forecast exists for {fixture_id} {key[1]!r}",
                        )
                    )
                else:
                    forecast_keys[key] = record_id
                predicted_at = _timestamp(payload.get("predicted_at") or payload.get("predicted_at_utc"))
                kickoff_at = _timestamp(payload.get("kickoff_at") or payload.get("kickoff_at_utc"))
                if predicted_at is None:
                    violations.append(
                        _violation(
                            record_id,
                            "missing_or_invalid_prediction_timestamp",
                            "active forecast has no timezone-aware prediction timestamp",
                        )
                    )
                if kickoff_at is None:
                    violations.append(
                        _violation(
                            record_id,
                            "missing_or_invalid_kickoff_timestamp",
                            "active forecast has no timezone-aware kickoff timestamp",
                        )
                    )
                if predicted_at is not None and kickoff_at is not None and predicted_at >= kickoff_at:
                    violations.append(
                        _violation(
                            record_id,
                            "post_kickoff_prediction",
                            f"predicted_at {predicted_at.isoformat()} is at or after kickoff",
                        )
                    )
                predicted_at = _timestamp(payload.get("predicted_at") or payload.get("predicted_at_utc"))
                kickoff_at = _timestamp(payload.get("kickoff_at") or payload.get("kickoff_at_utc"))
                if predicted_at is None:
                    violations.append(
                        _violation(
                            record_id,
                            "missing_or_invalid_prediction_timestamp",
                            "active forecast has no timezone-aware prediction timestamp",
                        )
                    )
                if kickoff_at is None:
                    violations.append(
                        _violation(
                            record_id,
                            "missing_or_invalid_kickoff_timestamp",
                            "active forecast has no timezone-aware kickoff timestamp",
                        )
                    )
                if predicted_at is not None and kickoff_at is not None and predicted_at >= kickoff_at:
                    violations.append(
                        _violation(
                            record_id,
                            "post_kickoff_prediction",
                            f"predicted_at {predicted_at.isoformat()} is at or after kickoff",
                        )
                    )
            has_score = payload.get("actual_home_goals") not in (None, "") and payload.get("actual_away_goals") not in (None, "")
            if has_score:
                from prediction_evaluation import _verified_actual_score

                if _verified_actual_score(payload) is None:
                    violations.append(
                        _violation(
                            record_id,
                            "unverified_completed_fixture",
                            "a score is present without an accepted verification trail",
                        )
                    )

    return {
        "status": "failed" if violations else "success",
        "checked_rows": len(rows),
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

    result = run_ledger_audit(database_url, connect=connect)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["status"] == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
