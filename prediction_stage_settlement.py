"""Immutable settlement of saved prediction-stage forecasts.

A settlement links a verified final score to the exact stage record that was
shown before kickoff. It never edits the stage record, and a second settlement
for the same fixture is accepted only when it is byte-identical.
"""
from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from prediction_stage_store import load_prediction_stages

SETTLEMENT_SCHEMA = "openfooty-prediction-stage-settlement-v1"
REQUIRED_RECORD_FIELDS = ("fixture_id", "stage", "record_sha256", "status")
REQUIRED_SETTLEMENT_FIELDS = (
    "fixture_id",
    "stage",
    "stage_record_sha256",
    "settled_at_utc",
    "outcome",
    "settlement_sha256",
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS prediction_settlements (
    fixture_id TEXT PRIMARY KEY,
    stage TEXT NOT NULL,
    stage_record_sha256 TEXT NOT NULL,
    settlement_sha256 TEXT NOT NULL,
    settlement_json TEXT NOT NULL,
    created_at_utc TEXT NOT NULL
)
"""


class PredictionSettlementError(ValueError):
    """A settlement cannot be built or stored safely."""


class SettlementConflict(PredictionSettlementError):
    """A different settlement already exists for this fixture."""


def _canonical_sha256(payload: Any) -> str:
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _utc(value: Any, field: str) -> str:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError) as error:
        raise PredictionSettlementError(f"{field} must be an ISO-8601 UTC timestamp.") from error
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise PredictionSettlementError(f"{field} must use UTC.")
    return parsed.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _goals(value: Any, field: str) -> int:
    if isinstance(value, bool):
        raise PredictionSettlementError(f"{field} must be a non-negative integer.")
    try:
        numeric = float(value)
    except (TypeError, ValueError) as error:
        raise PredictionSettlementError(f"{field} must be a non-negative integer.") from error
    if not math.isfinite(numeric) or not numeric.is_integer() or numeric < 0:
        raise PredictionSettlementError(f"{field} must be a non-negative integer.")
    return int(numeric)


def _outcome(home_goals: int, away_goals: int) -> str:
    if home_goals > away_goals:
        return "home"
    if home_goals < away_goals:
        return "away"
    return "draw"


def _probabilities(record: Mapping[str, Any]) -> dict[str, float] | None:
    raw = record.get("probabilities")
    if raw is None:
        return None
    if not isinstance(raw, Mapping) or set(raw) != {"home", "draw", "away"}:
        raise PredictionSettlementError("Stage probabilities must contain home, draw and away.")
    values = {}
    for key in ("home", "draw", "away"):
        value = raw[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise PredictionSettlementError(f"Probability {key} must be numeric.")
        if not 0.0 <= float(value) <= 1.0:
            raise PredictionSettlementError(f"Probability {key} must be between zero and one.")
        values[key] = float(value)
    if abs(sum(values.values()) - 1.0) > 1e-6:
        raise PredictionSettlementError("Stage probabilities must sum to one.")
    return values


def build_settlement(
    record: Mapping[str, Any],
    *,
    home_goals: Any,
    away_goals: Any,
    settled_at_utc: str,
    result_source: str,
    result_ref: str | None = None,
) -> dict[str, Any]:
    """Build one settlement without changing the saved stage record."""
    if not isinstance(record, Mapping):
        raise PredictionSettlementError("Stage record must be an object.")
    missing = [field for field in REQUIRED_RECORD_FIELDS if not record.get(field)]
    if missing:
        raise PredictionSettlementError("Stage record is missing: " + ", ".join(missing))
    if record["status"] == "BLOCKED":
        raise PredictionSettlementError("A blocked stage has no forecast to settle.")
    source = str(result_source or "").strip()
    if not source:
        raise PredictionSettlementError("result_source is required.")
    settled = _utc(settled_at_utc, "settled_at_utc")
    home = _goals(home_goals, "home_goals")
    away = _goals(away_goals, "away_goals")
    outcome = _outcome(home, away)
    probabilities = _probabilities(record)

    brier = None
    log_loss = None
    correct = None
    if probabilities is not None:
        actual = {name: 1.0 if name == outcome else 0.0 for name in ("home", "draw", "away")}
        brier = round(
            sum((probabilities[name] - actual[name]) ** 2 for name in actual), 9
        )
        log_loss = round(-math.log(max(probabilities[outcome], 1e-15)), 9)
        correct = max(probabilities, key=probabilities.get) == outcome

    settlement = {
        "settlement_schema": SETTLEMENT_SCHEMA,
        "fixture_id": str(record["fixture_id"]),
        "stage": str(record["stage"]),
        "stage_record_sha256": str(record["record_sha256"]),
        "model_version": record.get("model_version"),
        "mapping_version": record.get("mapping_version"),
        "predicted_at_utc": record.get("predicted_at_utc"),
        "kickoff_at_utc": record.get("kickoff_at_utc"),
        "settled_at_utc": settled,
        "home_goals": home,
        "away_goals": away,
        "outcome": outcome,
        "result_source": source,
        "result_ref": result_ref,
        "probabilities": probabilities,
        "brier": brier,
        "log_loss": log_loss,
        "correct": correct,
        "stage_record_unchanged": True,
    }
    settlement["settlement_sha256"] = _canonical_sha256(settlement)
    return settlement


def _validate_settlement(settlement: Mapping[str, Any]) -> str:
    if not isinstance(settlement, Mapping):
        raise PredictionSettlementError("Settlement must be an object.")
    missing = [field for field in REQUIRED_SETTLEMENT_FIELDS if not settlement.get(field)]
    if missing:
        raise PredictionSettlementError("Settlement is missing: " + ", ".join(missing))
    if settlement.get("settlement_schema") != SETTLEMENT_SCHEMA:
        raise PredictionSettlementError("Unsupported settlement schema.")
    body = {key: value for key, value in settlement.items() if key != "settlement_sha256"}
    digest = _canonical_sha256(body)
    if settlement["settlement_sha256"] != digest:
        raise PredictionSettlementError("settlement_sha256 does not match the settlement content.")
    return digest


def _connect(path: str | Path) -> sqlite3.Connection:
    connection = sqlite3.connect(str(path))
    connection.row_factory = sqlite3.Row
    connection.execute(SCHEMA)
    return connection


def save_settlement(path: str | Path, settlement: Mapping[str, Any]) -> dict[str, Any]:
    """Insert one immutable settlement; identical retries are idempotent."""
    digest = _validate_settlement(settlement)
    payload = json.dumps(settlement, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    created = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    connection = _connect(path)
    try:
        connection.execute(
            """
            INSERT INTO prediction_settlements
                (fixture_id, stage, stage_record_sha256, settlement_sha256,
                 settlement_json, created_at_utc)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                settlement["fixture_id"],
                settlement["stage"],
                settlement["stage_record_sha256"],
                digest,
                payload,
                created,
            ),
        )
        connection.commit()
    except sqlite3.IntegrityError as error:
        existing = connection.execute(
            "SELECT settlement_sha256, settlement_json FROM prediction_settlements WHERE fixture_id = ?",
            (settlement["fixture_id"],),
        ).fetchone()
        if existing is None:
            raise PredictionSettlementError("Settlement insert failed for an unknown reason.") from error
        if existing["settlement_sha256"] != digest:
            raise SettlementConflict(
                "A different settlement already exists for this fixture; a result cannot be rewritten."
            ) from error
        return json.loads(existing["settlement_json"])
    finally:
        connection.close()
    return dict(settlement)


def load_settlements(
    path: str | Path, *, fixture_id: str | None = None
) -> list[dict[str, Any]]:
    if not Path(path).is_file():
        return []
    connection = _connect(path)
    try:
        if fixture_id is None:
            rows = connection.execute(
                "SELECT settlement_json FROM prediction_settlements ORDER BY created_at_utc, fixture_id"
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT settlement_json FROM prediction_settlements WHERE fixture_id = ?",
                (fixture_id,),
            ).fetchall()
    finally:
        connection.close()
    return [json.loads(row["settlement_json"]) for row in rows]


def settle_latest_stage(
    stage_store_path: str | Path,
    settlement_store_path: str | Path,
    *,
    fixture_id: str,
    home_goals: Any,
    away_goals: Any,
    settled_at_utc: str,
    result_source: str,
    result_ref: str | None = None,
) -> dict[str, Any]:
    """Settle the final stage when present, otherwise the latest saved stage."""
    records = load_prediction_stages(stage_store_path, fixture_id=fixture_id)
    if not records:
        raise PredictionSettlementError(f"No saved stage exists for fixture {fixture_id!r}.")
    final = next((record for record in records if record["stage"] == "final"), None)
    record = final or records[-1]
    settlement = build_settlement(
        record,
        home_goals=home_goals,
        away_goals=away_goals,
        settled_at_utc=settled_at_utc,
        result_source=result_source,
        result_ref=result_ref,
    )
    return save_settlement(settlement_store_path, settlement)


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    settle = subparsers.add_parser("settle")
    settle.add_argument("--stage-store", required=True)
    settle.add_argument("--settlement-store", required=True)
    settle.add_argument("--fixture-id", required=True)
    settle.add_argument("--home-goals", required=True, type=int)
    settle.add_argument("--away-goals", required=True, type=int)
    settle.add_argument("--settled-at", required=True)
    settle.add_argument("--result-source", required=True)
    settle.add_argument("--result-ref")
    load = subparsers.add_parser("load")
    load.add_argument("--settlement-store", required=True)
    load.add_argument("--fixture-id")
    args = parser.parse_args()
    if args.command == "settle":
        settlement = settle_latest_stage(
            args.stage_store,
            args.settlement_store,
            fixture_id=args.fixture_id,
            home_goals=args.home_goals,
            away_goals=args.away_goals,
            settled_at_utc=args.settled_at,
            result_source=args.result_source,
            result_ref=args.result_ref,
        )
        print(json.dumps(settlement, indent=2, sort_keys=True))
    else:
        print(json.dumps(
            load_settlements(args.settlement_store, fixture_id=args.fixture_id),
            indent=2,
        ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
