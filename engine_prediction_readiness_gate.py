"""Fail-closed gate joining app fixtures to the pinned OpenFooty engine.

Only exact, reviewed canonical competition and season IDs are accepted.
Provider-native IDs and labels are never join keys. This module only reads
local pinned JSON evidence; it does not collect data or write application state.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from engine_readiness_bridge import validate_app_engine_crosswalk

GIT_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
CROSSWALK_PATH = "config/app_engine_competition_season_crosswalk.v1.json"


def git_blob_sha(payload: bytes) -> str:
    return hashlib.sha1(f"blob {len(payload)}\0".encode("utf-8") + payload).hexdigest()


def assess_engine_competition_readiness(
    engine_snapshot: Mapping[str, Any],
    engine_catalogue: Mapping[str, Any],
    app_crosswalk: Mapping[str, Any],
    crosswalk_pin: Mapping[str, Any],
    *,
    app_competition_id: str | None,
    app_season_id: str | None,
    actual_catalogue_blob_sha: str,
    actual_crosswalk_blob_sha: str,
) -> dict[str, Any]:
    if not all(
        isinstance(value, Mapping)
        for value in (engine_snapshot, engine_catalogue, app_crosswalk, crosswalk_pin)
    ):
        return {
            "status": "not_ready",
            "prediction_ready": False,
            "blockers": ["pinned_engine_readiness_evidence_has_invalid_shape"],
            "read_only": True,
            "provider_requests": 0,
            "database_writes": 0,
            "prediction_writes": 0,
        }
    if not all(
        isinstance(value, Mapping)
        for value in (engine_snapshot, engine_catalogue, app_crosswalk, crosswalk_pin)
    ):
        return {
            "status": "not_ready",
            "prediction_ready": False,
            "blockers": ["pinned_engine_readiness_evidence_has_invalid_shape"],
            "read_only": True,
            "provider_requests": 0,
            "database_writes": 0,
            "prediction_writes": 0,
        }
    blockers: list[str] = []
    source_commit = str(engine_snapshot.get("source_commit_sha") or "")
    if not GIT_SHA_RE.fullmatch(source_commit):
        blockers.append("engine_snapshot_source_commit_invalid")
    source_files = engine_snapshot.get("source_files")
    if not isinstance(source_files, Mapping) or not source_files:
        blockers.append("engine_snapshot_source_files_missing")
    else:
        for source_name, source in source_files.items():
            if not isinstance(source, Mapping) or not GIT_SHA_RE.fullmatch(
                str(source.get("git_blob_sha") or "")
            ):
                blockers.append(f"engine_snapshot_source_blob_invalid:{source_name}")
    catalogue_pin = (
        source_files.get("competition_season_scope_catalogue")
        if isinstance(source_files, Mapping) else None
    )
    expected_catalogue_sha = (
        str(catalogue_pin.get("git_blob_sha") or "")
        if isinstance(catalogue_pin, Mapping) else ""
    )
    catalogue_sha_matches = bool(
        GIT_SHA_RE.fullmatch(expected_catalogue_sha)
        and actual_catalogue_blob_sha == expected_catalogue_sha
    )
    if not catalogue_sha_matches:
        blockers.append("engine_catalogue_blob_pin_mismatch")

    expected_crosswalk_sha = str(crosswalk_pin.get("git_blob_sha") or "")
    crosswalk_sha_matches = bool(
        crosswalk_pin.get("crosswalk_path") == CROSSWALK_PATH
        and GIT_SHA_RE.fullmatch(expected_crosswalk_sha)
        and actual_crosswalk_blob_sha == expected_crosswalk_sha
    )
    if not crosswalk_sha_matches:
        blockers.append("app_engine_crosswalk_blob_pin_mismatch")

    if engine_catalogue.get("schema_version") != 1 or engine_catalogue.get(
        "report_type"
    ) != "competition_season_scope_catalogue":
        blockers.append("engine_competition_catalogue_schema_invalid")
    rows = engine_catalogue.get("competitions")
    summary = engine_catalogue.get("summary")
    if not isinstance(rows, list) or not isinstance(summary, Mapping):
        blockers.append("engine_competition_catalogue_rows_missing")
        rows = []
    elif summary.get("competition_season_rows") != len(rows):
        blockers.append("engine_competition_catalogue_row_count_mismatch")
    for row in rows:
        row_readiness = row.get("readiness") if isinstance(row, Mapping) else None
        if not isinstance(row_readiness, Mapping) or not isinstance(
            row_readiness.get("prediction_ready"), bool
        ):
            blockers.append("engine_catalogue_row_readiness_missing")

    readiness = engine_snapshot.get("readiness")
    model_contract = readiness.get("model_contract") if isinstance(readiness, Mapping) else None
    policy = model_contract.get("weight_config_policy") if isinstance(model_contract, Mapping) else None
    global_ready = bool(
        isinstance(readiness, Mapping)
        and readiness.get("decision") == "PREDICTION_READY"
        and isinstance(policy, Mapping)
        and policy.get("emit_prediction") is True
        and policy.get("apply_weights") is True
        and policy.get("impute_missing_values") is False
        and policy.get("renormalize_missing_components") is False
    )
    if not global_ready:
        blockers.append("engine_global_model_readiness_not_prediction_ready")

    if (
        app_crosswalk.get("app_identity_namespace") != "app_football_repository_v1"
        or app_crosswalk.get("engine_identity_namespace")
        != "openfooty-official-competition-catalogue-v1"
    ):
        blockers.append("app_engine_crosswalk_namespace_mismatch")
    if not app_competition_id or not app_season_id:
        blockers.append("app_canonical_competition_season_identity_missing")
        crosswalk_status = "MISSING_APP_CANONICAL_IDENTITY"
        mapping = None
    else:
        try:
            mapping_index = validate_app_engine_crosswalk(app_crosswalk, engine_catalogue)
        except (TypeError, ValueError):
            mapping_index = {}
            blockers.append("app_engine_crosswalk_invalid")
        mapping = mapping_index.get((str(app_competition_id), str(app_season_id)))
        if mapping is None:
            crosswalk_status = "NO_CANDIDATE"
            blockers.append("app_engine_competition_season_crosswalk_not_approved")
        elif mapping.get("decision_status") != "approved":
            crosswalk_status = "PENDING_OR_BLOCKED"
            blockers.append("app_engine_competition_season_crosswalk_not_approved")
        else:
            crosswalk_status = "APPROVED_EXACT_JOIN"

    engine_competition_id = str(mapping.get("engine_competition_id") or "") if mapping else None
    engine_season_id = str(mapping.get("engine_season_id") or "") if mapping else None
    engine_row_ready = False
    if mapping and mapping.get("decision_status") == "approved":
        target = (engine_competition_id, engine_season_id)
        target_row = next(
            (
                row for row in rows
                if isinstance(row, Mapping)
                and (
                    str(row.get("competition_id") or ""),
                    str(row.get("season_id") or ""),
                ) == target
            ),
            None,
        )
        if target_row is None:
            blockers.append("engine_competition_season_target_missing")
        else:
            row_readiness = target_row.get("readiness")
            engine_row_ready = bool(
                isinstance(row_readiness, Mapping)
                and row_readiness.get("prediction_ready") is True
            )
            if not engine_row_ready:
                blockers.append("engine_competition_season_not_prediction_ready")
    else:
        blockers.append("engine_competition_season_target_not_approved")

    unique_blockers = sorted(set(blockers))
    prediction_ready = not unique_blockers
    return {
        "status": "prediction_ready" if prediction_ready else "not_ready",
        "prediction_ready": prediction_ready,
        "app_competition_id": app_competition_id,
        "app_season_id": app_season_id,
        "engine_source_commit_sha": source_commit or None,
        "engine_global_prediction_gate": global_ready,
        "engine_catalogue_blob_pin_matches": catalogue_sha_matches,
        "app_crosswalk_blob_pin_matches": crosswalk_sha_matches,
        "crosswalk_status": crosswalk_status,
        "engine_competition_id": engine_competition_id,
        "engine_season_id": engine_season_id,
        "engine_competition_season_feature_gate": engine_row_ready,
        "catalogue_rows_available": len(rows),
        "blockers": unique_blockers,
        "read_only": True,
        "provider_requests": 0,
        "database_writes": 0,
        "prediction_writes": 0,
    }


def load_engine_competition_readiness(
    *,
    app_competition_id: str | None,
    app_season_id: str | None,
    config_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Load and verify the pinned local engine snapshot, catalogue and crosswalk."""
    root = Path(config_dir) if config_dir is not None else Path(__file__).resolve().parent / "config"
    try:
        snapshot_bytes = (root / "engine_readiness_snapshot_2026-11-30.json").read_bytes()
        catalogue_bytes = (root / "engine_competition_season_scope_catalogue_2026-11-30.json").read_bytes()
        crosswalk_bytes = (root / "app_engine_competition_season_crosswalk.v1.json").read_bytes()
        pin_bytes = (root / "app_engine_crosswalk_pin.v1.json").read_bytes()
        snapshot = json.loads(snapshot_bytes)
        catalogue = json.loads(catalogue_bytes)
        crosswalk = json.loads(crosswalk_bytes)
        pin = json.loads(pin_bytes)
    except (OSError, json.JSONDecodeError) as exc:
        return {
            "status": "not_ready",
            "prediction_ready": False,
            "blockers": [f"pinned_engine_readiness_evidence_unavailable:{type(exc).__name__}"],
            "read_only": True,
            "provider_requests": 0,
            "database_writes": 0,
            "prediction_writes": 0,
        }
    return assess_engine_competition_readiness(
        snapshot,
        catalogue,
        crosswalk,
        pin,
        app_competition_id=app_competition_id,
        app_season_id=app_season_id,
        actual_catalogue_blob_sha=git_blob_sha(catalogue_bytes),
        actual_crosswalk_blob_sha=git_blob_sha(crosswalk_bytes),
    )
