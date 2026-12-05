"""Read-only integrity audit for persisted prediction-ledger rows.

This module never creates or changes database objects, ledger records, model
weights, predictions, or learning artifacts. Missing values remain unknown.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import math
from typing import Any, Iterable, Mapping

READ_LEDGER_SQL = """
SELECT record_id, payload
FROM prediction_ledger
ORDER BY created_at ASC, record_id ASC
"""

FEATURE_SCHEMAS = {"prediction-features-v1", "prediction-features-v2"}
PROBABILITY_FIELDS = ("model_home_win", "model_draw", "model_away_win")


def _timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def _probabilities_valid(row: Mapping[str, Any]) -> bool:
    values: list[float] = []
    for field in PROBABILITY_FIELDS:
        value = row.get(field)
        if isinstance(value, bool) or value in (None, ""):
            return False
        try:
            number = float(value)
        except (TypeError, ValueError):
            return False
        if not math.isfinite(number) or number < 0 or number > 100:
            return False
        values.append(number)
    return abs(sum(values) - 100.0) <= 0.11


def _feature_snapshot_status(row: Mapping[str, Any]) -> str:
    raw = row.get("feature_snapshot_json")
    if not isinstance(raw, str) or not raw.strip():
        return "missing"
    try:
        snapshot = json.loads(raw)
    except (TypeError, ValueError):
        return "invalid_json"
    if not isinstance(snapshot, dict):
        return "invalid_shape"
    if snapshot.get("schema_version") not in FEATURE_SCHEMAS:
        return "unsupported_schema"
    captured = _timestamp(snapshot.get("captured_at"))
    if captured is None:
        return "invalid_timestamp"
    teams = snapshot.get("teams")
    calculated = snapshot.get("calculated")
    if not isinstance(teams, dict) or not all(
        isinstance(teams.get(side), dict) for side in ("home", "away")
    ):
        return "incomplete_teams"
    if not isinstance(calculated, dict):
        return "missing_calculated_features"
    return "valid"


def audit_prediction_records(
    records: Iterable[Mapping[str, Any]], *, now_utc: datetime | None = None
) -> dict[str, Any]:
    """Summarize integrity without exposing row payloads or modifying records."""
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now_utc must be timezone-aware")
    now = now.astimezone(timezone.utc)

    counts = {
        "records_received": 0,
        "invalid_payload": 0,
        "record_id_mismatch": 0,
        "missing_fixture_identity": 0,
        "invalid_timestamps": 0,
        "prediction_not_pre_kickoff": 0,
        "invalid_probabilities": 0,
        "feature_snapshot_missing": 0,
        "feature_snapshot_invalid": 0,
        "awaiting_result_after_kickoff": 0,
        "verified_results_present": 0,
    }
    seen_record_ids: set[str] = set()

    for item in records:
        counts["records_received"] += 1
        if not isinstance(item, Mapping):
            counts["invalid_payload"] += 1
            continue
        db_record_id = str(item.get("record_id") or "").strip()
        row = item.get("payload")
        if not isinstance(row, Mapping):
            counts["invalid_payload"] += 1
            continue
        payload_id = str(row.get("record_id") or "").strip()
        if not db_record_id or not payload_id:
            counts["invalid_payload"] += 1
        elif db_record_id != payload_id:
            counts["record_id_mismatch"] += 1
        if db_record_id in seen_record_ids:
            counts["invalid_payload"] += 1
        seen_record_ids.add(db_record_id)

        if not all(str(row.get(key) or "").strip() for key in (
            "fixture_provider", "fixture_id", "home_team", "away_team", "competition"
        )):
            counts["missing_fixture_identity"] += 1

        predicted = _timestamp(row.get("predicted_at"))
        kickoff = _timestamp(row.get("kickoff_at"))
        if predicted is None or kickoff is None:
            counts["invalid_timestamps"] += 1
        elif predicted >= kickoff or row.get("prediction_before_kickoff") is not True:
            counts["prediction_not_pre_kickoff"] += 1

        if not _probabilities_valid(row):
            counts["invalid_probabilities"] += 1

        snapshot_status = _feature_snapshot_status(row)
        if snapshot_status == "missing":
            counts["feature_snapshot_missing"] += 1
        elif snapshot_status != "valid":
            counts["feature_snapshot_invalid"] += 1

        result_values = (
            row.get("actual_home_goals"), row.get("actual_away_goals"),
            row.get("actual_result"), row.get("actual_result_verified_at"),
        )
        if all(value not in (None, "") for value in result_values):
            counts["verified_results_present"] += 1
        elif kickoff is not None and kickoff <= now:
            counts["awaiting_result_after_kickoff"] += 1

    critical = sum(counts[key] for key in (
        "invalid_payload", "record_id_mismatch", "missing_fixture_identity",
        "invalid_timestamps", "prediction_not_pre_kickoff", "invalid_probabilities",
    ))
    incomplete = counts["feature_snapshot_missing"] + counts["feature_snapshot_invalid"]
    status = "BLOCKED" if critical else ("PARTIAL" if incomplete else "SUCCESS")
    return {
        "schema_version": "prediction-ledger-integrity-v1",
        "status": status,
        "read_only": True,
        "model_or_ledger_mutations": 0,
        "counts": counts,
        "critical_issue_count": critical,
        "incomplete_snapshot_count": incomplete,
        "generated_at": now.isoformat(),
    }


def audit_prediction_ledger(database_url: str, *, now_utc: datetime | None = None) -> dict[str, Any]:
    """Read the existing ledger in a read-only transaction; never create its table."""
    if not isinstance(database_url, str) or not database_url.strip():
        raise ValueError("DATABASE_URL is required")
    import psycopg

    with psycopg.connect(database_url, connect_timeout=10) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            cursor.execute(READ_LEDGER_SQL)
            rows = [{"record_id": record_id, "payload": payload}
                    for record_id, payload in cursor.fetchall()]
    return audit_prediction_records(rows, now_utc=now_utc)
