"""Read-only data helpers for the Prediction Lab page.

The page renders engine evidence and immutable forecast stages. These helpers
keep the file and database reads testable without importing Streamlit.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Sequence

from prediction_history_evaluation import evaluate_dataset
from prediction_stage_postgres import load_prediction_stages as load_postgres_stages
from probability_mapping import load_probability_mapping


def load_stage_records(
    store_path: str | Path | None = None,
    *,
    database_url: str | None = None,
    postgres_loader=None,
) -> list[dict[str, Any]]:
    """Load stage history from PostgreSQL when configured, else a SQLite file."""
    if database_url:
        loader = postgres_loader or load_postgres_stages
        records = loader(database_url)
    else:
        if not store_path:
            return []
        path = Path(store_path)
        if not path.exists():
            return []
        connection = sqlite3.connect(path)
        try:
            rows = connection.execute("SELECT record_json FROM prediction_stages").fetchall()
        finally:
            connection.close()
        records = [json.loads(row[0]) for row in rows]
    return sorted(records, key=lambda record: record.get("predicted_at_utc") or "")


def resolve_fixture_selection(fixtures: Sequence[str], requested: str | None) -> str:
    """Choose the fixture to show: the requested one when it still exists."""
    if requested and requested in fixtures:
        return requested
    return fixtures[0] if fixtures else ""


def fixture_ids(records: list[dict[str, Any]]) -> list[str]:
    latest: dict[str, dict[str, Any]] = {}
    for record in records:
        fixture_id = record.get("fixture_id")
        if fixture_id:
            latest[fixture_id] = record
    return sorted(latest, key=lambda fixture_id: latest[fixture_id].get("kickoff_at_utc") or "")


def stage_history(records: list[dict[str, Any]], fixture_id: str) -> list[dict[str, Any]]:
    return [record for record in records if record.get("fixture_id") == fixture_id]


def latest_record(records: list[dict[str, Any]], fixture_id: str) -> dict[str, Any] | None:
    history = stage_history(records, fixture_id)
    return history[-1] if history else None


def readiness_summary(record: dict[str, Any]) -> dict[str, Any]:
    readiness = record.get("readiness") or {}
    return {
        "status": record.get("status"),
        "evidence_level": readiness.get("evidence_level") or record.get("evidence_level"),
        "flags": list(record.get("flags") or []),
        "blockers": list(readiness.get("blockers") or []),
    }


def snapshot_health(snapshot_dir: str | Path) -> dict[str, Any]:
    report_path = Path(snapshot_dir) / "snapshot-report.json"
    if not report_path.exists():
        return {}
    report = json.loads(report_path.read_text(encoding="utf-8"))
    return {
        "generated_at_utc": report.get("generated_at_utc"),
        "events": report.get("events"),
        "completed": report.get("completed"),
        "scheduled": report.get("scheduled"),
        "statistic_rows": report.get("statistic_rows"),
        "summary_failures": len(report.get("summary_failures") or []),
        "result_retrieval_basis": report.get("result_retrieval_basis"),
        "fixture_retrieval_basis": report.get("fixture_retrieval_basis"),
        "target": report.get("target") or {},
    }


def mapping_summary(mapping_path: str | Path) -> dict[str, Any]:
    mapping = load_probability_mapping(mapping_path)
    training = mapping.get("training") or {}
    return {
        "mapping_version": mapping.get("mapping_version"),
        "mapping_schema_version": mapping.get("mapping_schema_version"),
        "terms": list((mapping.get("feature_spec") or {}).get("terms") or []),
        "train_rows": training.get("train_rows"),
        "validation_rows": training.get("validation_rows"),
        "validation": (training.get("metrics") or {}).get("validation") or {},
    }


def evaluation_summary(dataset_path: str | Path, mapping_path: str | Path) -> dict[str, Any]:
    rows = json.loads(Path(dataset_path).read_text(encoding="utf-8"))
    mapping = load_probability_mapping(mapping_path)
    evaluation = evaluate_dataset(rows, mapping)
    return {
        "rows": len(rows),
        "mapping_version": mapping.get("mapping_version"),
        "model": evaluation.get("model") or {},
        "actual": evaluation.get("actual") or {},
    }


def probability_rows(record: dict[str, Any]) -> list[tuple[str, float | None]]:
    probabilities = record.get("probabilities") or {}
    return [
        ("Home", probabilities.get("home")),
        ("Draw", probabilities.get("draw")),
        ("Away", probabilities.get("away")),
    ]


def component_rows(record: dict[str, Any]) -> list[tuple[str, float | None, float | None]]:
    scores = record.get("component_scores") or {}
    home = (scores.get("home") or {}).get("components") or {}
    away = (scores.get("away") or {}).get("components") or {}
    keys = sorted(set(home) | set(away))
    return [(key, home.get(key), away.get(key)) for key in keys]


def probability_change(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    changes: list[dict[str, Any]] = []
    for previous, current in zip(history, history[1:]):
        before = previous.get("probabilities") or {}
        after = current.get("probabilities") or {}
        changes.append(
            {
                "from_stage": previous.get("stage"),
                "to_stage": current.get("stage"),
                "home": (after.get("home") or 0.0) - (before.get("home") or 0.0),
                "draw": (after.get("draw") or 0.0) - (before.get("draw") or 0.0),
                "away": (after.get("away") or 0.0) - (before.get("away") or 0.0),
            }
        )
    return changes
