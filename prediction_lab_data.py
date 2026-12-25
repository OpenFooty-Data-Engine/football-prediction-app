"""Read-only data helpers for the Prediction Lab page.

The page renders immutable forecast stages and the retained evaluation ledger.
These helpers keep the database reads and path checks testable without
importing Streamlit.
"""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from typing import Any

from prediction_evaluation import evaluate_prediction_ledger
from prediction_stage_postgres import load_prediction_stages as load_postgres_stages
from prediction_stage_store import (
    PredictionStageStoreError,
    chronological,
    utc_moment,
    verify_stage_records,
)
from prediction_storage import load_prediction_ledger
from probability_mapping import load_probability_mapping

REPO_ROOT = Path(__file__).resolve().parent
DATA_DIR = REPO_ROOT / "data"
DEFAULT_MAPPING_PATH = "data/probability-mapping-v1.json"
DEFAULT_STAGE_STORE_PATH = "data/prediction-stages.sqlite3"
DEFAULT_DYNAMIC_STATE_PATH = "data/dynamic-team-strength.json"


class PredictionLabPathError(ValueError):
    """A configured path escapes the repository data directory."""


def resolve_data_path(value: str | Path) -> Path:
    """Resolve a path only when it stays inside the repository ``data/`` tree."""
    raw = Path(str(value))
    if raw.is_absolute():
        candidate = raw
    elif raw.parts and raw.parts[0] == "data":
        candidate = REPO_ROOT / raw
    else:
        candidate = DATA_DIR / raw
    resolved = candidate.resolve()
    data_root = DATA_DIR.resolve()
    if resolved != data_root and data_root not in resolved.parents:
        raise PredictionLabPathError(
            f"Prediction Lab paths must stay inside {data_root}."
        )
    return resolved


def _read_sqlite_stage_records(path: Path) -> list[dict[str, Any]]:
    """Read the offline stage store without write access.

    A missing file or table is an empty history, matching the PostgreSQL loader.
    Any other SQLite failure is a real fault and still raises.
    """
    if not path.exists():
        return []
    uri = f"{path.resolve().as_uri()}?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    try:
        try:
            rows = connection.execute(
                "SELECT record_json FROM prediction_stages"
            ).fetchall()
        except sqlite3.OperationalError as error:
            if "no such table" in str(error):
                return []
            raise
    finally:
        connection.close()
    return [json.loads(row[0]) for row in rows]


LAB_DATABASE_URL_ENV = "OPENFOOTY_PREDICTION_DATABASE_URL"
LAB_LEGACY_SECRET_NAME = "DATABASE_URL"

CONNECTION_MISSING = "missing"
CONNECTION_INVALID = "invalid"
CONNECTION_UNAUTHORISED = "unauthorised"
CONNECTION_UNAVAILABLE = "unavailable"
CONNECTION_SCHEMA = "schema"

_CONNECTION_TEXT = {
    CONNECTION_MISSING: (
        "No Prediction Lab database is configured, so the Lab cannot tell whether "
        "any stored history exists."
    ),
    CONNECTION_INVALID: (
        "The Prediction Lab connection setting is malformed, so no connection was "
        "attempted."
    ),
    CONNECTION_UNAUTHORISED: (
        "The Prediction Lab database rejected the credential. This is a "
        "configuration fault, not an empty history."
    ),
    CONNECTION_UNAVAILABLE: (
        "The Prediction Lab database could not be reached. This is an availability "
        "fault, not an empty history."
    ),
    CONNECTION_SCHEMA: (
        "The Prediction Lab database answered, but its schema does not match this "
        "application. Run the migration script before reading history."
    ),
}


def connection_source(*candidates: tuple[str, str] | str) -> str:
    """Which configuration names a Prediction Lab URL came from.

    ``candidates`` are ``(name, value)`` pairs in resolution order. The Lab
    must never be pointed at the canonical read-only database, so the name that
    actually supplied the URL is what the operator is told.
    """
    for candidate in candidates:
        if isinstance(candidate, tuple):
            name, value = candidate
        else:
            continue
        if str(value or "").strip():
            return str(name)
    return ""


def connection_message(state: str) -> str:
    """Operator-facing text for a connection state, with no credential content."""
    return _CONNECTION_TEXT.get(state, _CONNECTION_TEXT[CONNECTION_UNAVAILABLE])


EMPTY_HISTORY_MISSING = (
    "No database is configured for the Prediction Lab, so the Lab cannot tell "
    "whether any forecast stages exist. Set OPENFOOTY_PREDICTION_DATABASE_URL (or "
    "the legacy DATABASE_URL Streamlit secret) to the Prediction Lab database, "
    "never the canonical OpenFooty read-only database."
)
EMPTY_HISTORY_STORED = (
    "The Prediction Lab database holds no forecast stages. That is a statement "
    "about stored history, not about fixtures: the fixture browser shows which "
    "upcoming fixtures have the inputs a forecast needs."
)
LEDGER_MISSING = (
    "No database is configured for the Prediction Lab, so ledger evaluation is "
    "unavailable. Set OPENFOOTY_PREDICTION_DATABASE_URL (or the legacy "
    "DATABASE_URL Streamlit secret) to enable it."
)
LEDGER_ABSENT = (
    "The Prediction Lab database has no prediction_ledger table, so there is "
    "nothing to evaluate yet. This is a setup state, not a performance result of "
    "zero."
)


def empty_history_notice(database_url: str) -> tuple[str, str]:
    """One ``(level, message)`` for a page with no stored forecast stages.

    Every Lab tab used to phrase this condition its own way, and two of them said
    the store was empty when the truth was that it could not be read at all.
    """
    if not database_url:
        return "error", EMPTY_HISTORY_MISSING
    return "info", EMPTY_HISTORY_STORED


def ledger_notice(
    database_url: str,
    ledger_state: dict[str, Any] | None,
    ledger_error: str | None = None,
    ledger_error_state: str | None = None,
) -> tuple[str, str] | None:
    """The one message describing the ledger, or ``None`` when it is readable."""
    if not database_url:
        return "info", LEDGER_MISSING
    if (ledger_state or {}).get("skipped"):
        return "info", (
            "The ledger evaluation was not attempted because the stage store could "
            "not be read first."
        )
    if (ledger_state or {}).get("state") == "absent":
        return "warning", LEDGER_ABSENT
    if ledger_error:
        return (
            "error",
            f"Ledger evaluation failed ({ledger_error}). "
            f"{connection_message(ledger_error_state or CONNECTION_UNAVAILABLE)}",
        )
    return None


def classify_connection_error(error: BaseException) -> str:
    """Classify a failure without reproducing its message.

    Driver messages carry hostnames, usernames and SQL text, so the class and a
    short category are all that is reported.
    """
    name = type(error).__name__
    text = str(error or "").lower()
    if isinstance(error, (ValueError, KeyError, TypeError)) and "missing" in text:
        return CONNECTION_INVALID
    if name in {"InvalidDSN", "InvalidConnection"} or "invalid dsn" in text:
        return CONNECTION_INVALID
    if "authentication" in text or "password" in text or "role" in text:
        return CONNECTION_UNAUTHORISED
    if name in {"UndefinedTable", "UndefinedColumn", "ProgrammingError", "DataError"}:
        return CONNECTION_SCHEMA
    if name in {"OperationalError", "InterfaceError", "TimeoutError", "OSError"}:
        return CONNECTION_UNAVAILABLE
    return CONNECTION_UNAVAILABLE


def resolve_database_url(*candidates: str | None) -> str:
    """The first configured URL.

    The caller decides the precedence. The Lab passes its own dedicated names and
    the legacy Secrets-only ``DATABASE_URL``; it never receives the dashboard's
    ``OPENFOOTY_APP_READONLY_DATABASE_URL``, because the Lab reads a stage store
    that is not the canonical prediction database. Every candidate is a read-only
    credential by contract.
    """
    for candidate in candidates:
        text = str(candidate or "").strip()
        if text:
            return text
    return ""


def period_text(period: object) -> str:
    """A validation period as a short range, or an explicit statement of absence."""
    if not isinstance(period, dict):
        return "period not recorded"
    start = str(period.get("start") or "").strip()
    end = str(period.get("end") or "").strip()
    if not start or not end:
        return "period not recorded"
    return f"{start[:10]} to {end[:10]}"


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
        records = _read_sqlite_stage_records(Path(store_path))
    return chronological(records)


def ledger_evaluation(
    database_url: str,
    *,
    ledger_loader=None,
    evaluator=None,
) -> dict[str, Any]:
    """Load the retained ledger and score it without touching the model."""
    if not database_url:
        raise ValueError("DATABASE_URL is required for ledger evaluation.")
    loader = ledger_loader or load_prediction_ledger
    score = evaluator or evaluate_prediction_ledger
    report = score(loader(database_url))
    if isinstance(report, Mapping):
        report = dict(report)
        report.setdefault("rows", report.get("records_total"))
    return report


def stage_summary(
    records: Iterable[Mapping[str, Any]] | None = None,
    *,
    database_url: str | None = None,
    store_path: str | Path | None = None,
    stage_loader=None,
) -> dict[str, Any]:
    """Summarise stored stages, the latest stage per fixture and chain status."""
    if records is None:
        records = load_stage_records(
            store_path,
            database_url=database_url,
            postgres_loader=stage_loader,
        )
    materialized = [dict(record) for record in records]
    grouped: dict[str, list[dict[str, Any]]] = {}
    for record in materialized:
        fixture_id = str(record.get("fixture_id") or "").strip()
        if fixture_id:
            grouped.setdefault(fixture_id, []).append(record)

    fixtures: list[dict[str, Any]] = []
    chain_status = "ok" if grouped else "empty"
    for fixture_id in sorted(grouped):
        history = chronological(grouped[fixture_id])
        error = None
        try:
            chain = verify_stage_records(history, fixture_id=fixture_id)
        except PredictionStageStoreError as exc:
            chain_status = "invalid"
            error = str(exc)
            chain = {
                "fixture_id": fixture_id,
                "stages": [record.get("stage") for record in history],
                "record_count": len(history),
                "immutable": False,
                "rewritten": None,
            }
        latest = history[-1]
        fixtures.append({
            "fixture_id": fixture_id,
            "stages": list(chain.get("stages") or []),
            "record_count": len(history),
            "latest_stage": latest.get("stage"),
            "latest_predicted_at_utc": latest.get("predicted_at_utc"),
            "chain_status": "invalid" if error else "ok",
            "chain_error": error,
            "mapping_id": chain.get("mapping_id"),
            "cross_mapping": bool(chain.get("cross_mapping")),
        })

    latest_at = max(
        (record.get("predicted_at_utc") for record in materialized if record.get("predicted_at_utc")),
        default=None,
    )
    return {
        "database_configured": bool(database_url),
        "stage_count": len(materialized),
        "fixture_count": len(grouped),
        "latest_stage_at_utc": latest_at,
        "chain_status": chain_status,
        "fixtures": fixtures,
    }


def stage_health(
    records: Iterable[Mapping[str, Any]] | None = None,
    *,
    database_url: str | None = None,
    store_path: str | Path | None = None,
    stage_loader=None,
) -> dict[str, Any]:
    """Return a compact stage-health report for the Health tab."""
    if records is None:
        records = load_stage_records(
            store_path,
            database_url=database_url,
            postgres_loader=stage_loader,
        )
    materialized = [dict(record) for record in records]
    summary = stage_summary(materialized)
    latest = max(
        materialized,
        key=lambda record: utc_moment(record.get("predicted_at_utc"))
        or datetime.min.replace(tzinfo=UTC),
        default={},
    )
    return {
        "events": len(materialized),
        "summary_failures": sum(
            1 for item in summary["fixtures"] if item["chain_status"] != "ok"
        ),
        "target": latest,
    }


def resolve_stage_to_ledger(
    stage: Mapping[str, Any], ledger_rows: Iterable[Mapping[str, Any]]
) -> dict[str, Any] | None:
    """Resolve one immutable stage to its ledger row by canonical UUID and stage."""
    fixture_id = str(stage.get("fixture_id") or "").strip()
    stage_name = str(stage.get("stage") or "").strip()
    if not fixture_id or not stage_name:
        return None
    for row in ledger_rows:
        if str(row.get("fixture_id") or "").strip() != fixture_id:
            continue
        if str(row.get("stage") or "").strip() != stage_name:
            continue
        return dict(row)
    return None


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
    return sorted(
        latest,
        key=lambda fixture_id: utc_moment(latest[fixture_id].get("kickoff_at_utc"))
        or datetime.min.replace(tzinfo=UTC),
    )


def stage_history(records: list[dict[str, Any]], fixture_id: str) -> list[dict[str, Any]]:
    return [record for record in records if record.get("fixture_id") == fixture_id]


def latest_record(records: list[dict[str, Any]], fixture_id: str) -> dict[str, Any] | None:
    history = chronological(stage_history(records, fixture_id))
    return history[-1] if history else None


def readiness_preflight(record: Mapping[str, Any]) -> dict[str, Any]:
    """List every hard gate and stage status with its block reason."""
    readiness = record.get("readiness") or {}
    blockers = list(record.get("blockers") or readiness.get("blockers") or [])
    flags = list(record.get("flags") or readiness.get("flags") or [])
    gates: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for blocker in blockers:
        key = ("blocker", str(blocker), "blocked")
        if key not in seen:
            gates.append({"gate": str(blocker), "status": "blocked", "reason": "hard gate failed"})
            seen.add(key)
    for flag in flags:
        key = ("flag", str(flag), "warning")
        if key not in seen:
            gates.append({"gate": str(flag), "status": "warning", "reason": "limited evidence"})
            seen.add(key)
    quality = record.get("prediction_input_quality") or {}
    for check in quality.get("fixture_checks") or []:
        if not isinstance(check, Mapping):
            continue
        status = str(check.get("status") or "unknown")
        gate = str(check.get("check") or "fixture_check")
        key = ("fixture_check", gate, status)
        if key not in seen:
            gates.append({
                "gate": gate,
                "status": status,
                "reason": str(check.get("detail") or ""),
            })
            seen.add(key)
    for side, team in (quality.get("teams") or {}).items():
        if not isinstance(team, Mapping):
            continue
        for check in team.get("checks") or []:
            if not isinstance(check, Mapping):
                continue
            status = str(check.get("status") or "unknown")
            gate = f"{side}:{check.get('check') or 'team_check'}"
            key = ("team_check", gate, status)
            if key not in seen:
                gates.append({
                    "gate": gate,
                    "status": status,
                    "reason": str(check.get("detail") or ""),
                })
                seen.add(key)
    if not gates:
        gates.append({
            "gate": "stage_readiness",
            "status": str(record.get("status") or "unknown"),
            "reason": "No explicit blocker was recorded.",
        })
    return {
        "status": str(record.get("status") or readiness.get("status") or "unknown"),
        "gates": gates,
        "blockers": blockers,
        "flags": flags,
    }


def provenance_summary(record: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "mapping_id": record.get("mapping_id") or record.get("mapping_version"),
        "mapping_sha256": record.get("mapping_sha256"),
        "model_version": record.get("model_version"),
        "feature_schema_version": record.get("feature_schema_version"),
        "evidence_ids": list(record.get("evidence_ids") or []),
    }


def readiness_summary(record: dict[str, Any]) -> dict[str, Any]:
    readiness = record.get("readiness") or {}
    return {
        "status": record.get("status"),
        "evidence_level": readiness.get("evidence_level") or record.get("evidence_level"),
        "flags": list(record.get("flags") or []),
        "blockers": list(readiness.get("blockers") or []),
    }


def mapping_summary(mapping_path: str | Path) -> dict[str, Any]:
    path = resolve_data_path(mapping_path)
    mapping = load_probability_mapping(path)
    training = mapping.get("training") or {}
    return {
        "mapping_path": str(path.relative_to(REPO_ROOT)),
        "mapping_version": mapping.get("mapping_version"),
        "mapping_schema_version": mapping.get("mapping_schema_version"),
        "mapping_sha256": mapping.get("mapping_sha256"),
        "terms": list((mapping.get("feature_spec") or {}).get("terms") or []),
        "train_rows": training.get("train_rows"),
        "validation_rows": training.get("validation_rows"),
        "train_period": training.get("train_period") or {},
        "validation_period": training.get("validation_period") or {},
        "validation": (training.get("metrics") or {}).get("validation") or {},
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


def _probability_delta(before: Any, after: Any) -> float | None:
    if before is None or after is None:
        return None
    try:
        return float(after) - float(before)
    except (TypeError, ValueError):
        return None


def probability_change(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    changes: list[dict[str, Any]] = []
    for previous, current in pairwise(history):
        before = previous.get("probabilities") or {}
        after = current.get("probabilities") or {}
        changes.append(
            {
                "from_stage": previous.get("stage"),
                "to_stage": current.get("stage"),
                "home": _probability_delta(before.get("home"), after.get("home")),
                "draw": _probability_delta(before.get("draw"), after.get("draw")),
                "away": _probability_delta(before.get("away"), after.get("away")),
            }
        )
    return changes
