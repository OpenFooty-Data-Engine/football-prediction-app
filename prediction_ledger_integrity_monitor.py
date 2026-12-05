"""Read-only integrity audit for the persisted prediction ledger."""
from __future__ import annotations
import argparse
import json
import os
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping
import psycopg

REQUIRED_FIELDS = (
    "record_id", "predicted_at", "kickoff_at", "fixture_id",
    "fixture_provider", "competition", "season", "home_team", "away_team",
)
PROBABILITY_FIELDS = ("model_home_win", "model_draw", "model_away_win")

def _utc_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)

def _valid_probabilities(record: Mapping[str, Any]) -> bool:
    values = []
    for field in PROBABILITY_FIELDS:
        value = record.get(field)
        if isinstance(value, bool) or value in (None, ""):
            return False
        try:
            number = float(value)
        except (TypeError, ValueError):
            return False
        if not 0 <= number <= 100:
            return False
        values.append(number)
    return abs(sum(values) - 100.0) <= 0.6

def audit_prediction_records(rows: Iterable[tuple[Any, Any]], *, checked_at: datetime | None = None) -> dict[str, Any]:
    """Audit database ID/payload pairs without mutating them."""
    checked = checked_at or datetime.now(timezone.utc)
    if checked.tzinfo is None or checked.utcoffset() is None:
        raise ValueError("checked_at must be timezone-aware.")
    checked = checked.astimezone(timezone.utc)
    counts: Counter[str] = Counter()
    seen: set[str] = set()
    total = 0
    for database_id, payload in rows:
        total += 1
        record_id = str(database_id or "").strip()
        if not record_id:
            counts["missing_database_record_id"] += 1
        elif record_id in seen:
            counts["duplicate_database_record_id"] += 1
        seen.add(record_id)
        if not isinstance(payload, Mapping):
            counts["malformed_payload"] += 1
            continue
        payload_id = str(payload.get("record_id") or "").strip()
        if not payload_id:
            counts["missing_payload_record_id"] += 1
        elif record_id and payload_id != record_id:
            counts["record_id_mismatch"] += 1
        missing = [field for field in REQUIRED_FIELDS if not str(payload.get(field) or "").strip()]
        if missing:
            counts["records_missing_core_fields"] += 1
            counts["missing_core_field_values"] += len(missing)
        predicted = _utc_datetime(payload.get("predicted_at"))
        kickoff = _utc_datetime(payload.get("kickoff_at"))
        if predicted is None:
            counts["invalid_prediction_timestamp"] += 1
        if kickoff is None:
            counts["invalid_kickoff_timestamp"] += 1
        if predicted is not None and kickoff is not None and predicted >= kickoff:
            counts["predictions_not_before_kickoff"] += 1
        if not _valid_probabilities(payload):
            counts["invalid_or_incomplete_1x2_probabilities"] += 1
        home = payload.get("actual_home_goals") not in (None, "")
        away = payload.get("actual_away_goals") not in (None, "")
        if home != away:
            counts["partial_actual_score_pairs"] += 1
    blocking = (
        "missing_database_record_id", "duplicate_database_record_id",
        "malformed_payload", "missing_payload_record_id", "record_id_mismatch",
        "records_missing_core_fields", "invalid_prediction_timestamp",
        "invalid_kickoff_timestamp", "predictions_not_before_kickoff",
        "invalid_or_incomplete_1x2_probabilities",
    )
    errors = sum(counts[key] for key in blocking)
    warnings = counts["partial_actual_score_pairs"]
    return {
        "schema_version": "prediction-ledger-integrity-v1",
        "checked_at_utc": checked.isoformat().replace("+00:00", "Z"),
        "status": "ERROR" if errors else "WARNING" if warnings else "HEALTHY",
        "read_only": True,
        "prediction_logic_modified": False,
        "model_weights_modified": False,
        "ledger_write_performed": False,
        "coverage_assessment": "NOT_ASSESSED_NO_EXPECTED_FIXTURE_BASELINE",
        "total_records": total,
        "error_count": errors,
        "warning_count": warnings,
        "counts": dict(sorted(counts.items())),
        "limitations": [
            "Stored-row audit only: fixtures with no prediction cannot be identified without an independently validated expected-fixture baseline.",
            "A missing final score is not an error because a fixture may be upcoming or awaiting a verified result.",
            "Database connectivity failure is a failed audit, never an empty or healthy ledger.",
        ],
    }

def load_prediction_records_read_only(database_url: str) -> list[tuple[Any, Any]]:
    """Read rows in a PostgreSQL read-only transaction; never create schema."""
    if not isinstance(database_url, str) or not database_url.strip():
        raise ValueError("DATABASE_URL is required.")
    with psycopg.connect(database_url, connect_timeout=10) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            cursor.execute(
                "SELECT record_id, payload FROM prediction_ledger "
                "ORDER BY created_at ASC, record_id ASC"
            )
            return list(cursor.fetchall())

def run_audit(database_url: str, *, checked_at: datetime | None = None) -> dict[str, Any]:
    return audit_prediction_records(load_prediction_records_read_only(database_url), checked_at=checked_at)

def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only prediction ledger integrity audit.")
    parser.add_argument("--output", default="reports/prediction_ledger_integrity/latest.json")
    args = parser.parse_args()
    report = run_audit(os.environ.get("DATABASE_URL", ""))
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 1 if report["status"] == "ERROR" else 0

if __name__ == "__main__":
    raise SystemExit(main())
