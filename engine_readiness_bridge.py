"""Read-only bridge between the pinned OpenFooty engine snapshot and app readiness."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
GIT_SHA_RE = re.compile(r"^[0-9a-f]{40}$")


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def build_engine_readiness_bridge(
    app_report: Mapping[str, Any],
    engine_snapshot: Mapping[str, Any],
    engine_catalogue: Mapping[str, Any],
    *,
    app_report_sha256: str,
    engine_snapshot_sha256: str,
    generated_at_utc: str,
) -> dict[str, Any]:
    """Expose pinned engine competition-season evidence without guessing joins.

    The catalogue uses the engine's official competition/season namespace.
    The app's repository IDs are a separate namespace, so rows remain unjoined
    until an explicit approved crosswalk is supplied.
    """
    for name, value in (
        ("app_report_sha256", app_report_sha256),
        ("engine_snapshot_sha256", engine_snapshot_sha256),
    ):
        if not SHA256_RE.fullmatch(str(value)):
            raise ValueError(f"{name} must be a lowercase SHA-256 hex digest")

    if engine_snapshot.get("schema_version") != 1:
        raise ValueError("unsupported engine snapshot schema_version")
    commit_sha = str(engine_snapshot.get("source_commit_sha") or "")
    if not GIT_SHA_RE.fullmatch(commit_sha):
        raise ValueError("engine source_commit_sha must be a full Git commit SHA")
    source_files = engine_snapshot.get("source_files")
    if not isinstance(source_files, Mapping) or not source_files:
        raise ValueError("engine source_files must be a non-empty mapping")
    for key, source in source_files.items():
        if not isinstance(source, Mapping) or not GIT_SHA_RE.fullmatch(
            str(source.get("git_blob_sha") or "")
        ):
            raise ValueError(f"invalid Git blob SHA for engine source {key}")
    catalogue_pin = source_files.get("competition_season_scope_catalogue")
    if not isinstance(catalogue_pin, Mapping):
        raise ValueError("pinned competition-season catalogue is missing from engine snapshot")
    if not GIT_SHA_RE.fullmatch(str(catalogue_pin.get("git_blob_sha") or "")):
        raise ValueError("invalid Git blob SHA for competition-season catalogue")

    if not isinstance(engine_catalogue, Mapping):
        raise ValueError("engine competition-season catalogue must be an object")
    if engine_catalogue.get("schema_version") != 1 or engine_catalogue.get(
        "report_type"
    ) != "competition_season_scope_catalogue":
        raise ValueError("unsupported engine competition-season catalogue")
    catalogue_rows = engine_catalogue.get("competitions")
    catalogue_summary = engine_catalogue.get("summary")
    if not isinstance(catalogue_rows, list) or not isinstance(catalogue_summary, Mapping):
        raise ValueError("engine competition-season catalogue rows or summary are missing")
    if catalogue_summary.get("competition_season_rows") != len(catalogue_rows):
        raise ValueError("engine catalogue row count does not match its summary")
    catalogue_keys: set[tuple[str, str]] = set()
    for catalogue_row in catalogue_rows:
        if not isinstance(catalogue_row, Mapping):
            raise ValueError("engine catalogue contains a non-object row")
        key = (
            str(catalogue_row.get("competition_id") or ""),
            str(catalogue_row.get("season_id") or ""),
        )
        if not all(key) or key in catalogue_keys:
            raise ValueError("engine catalogue contains an empty or duplicate competition-season key")
        catalogue_keys.add(key)
        row_readiness = catalogue_row.get("readiness")
        if not isinstance(row_readiness, Mapping) or row_readiness.get("prediction_ready") is not False:
            raise ValueError("engine catalogue row is missing an explicit non-ready decision")

    readiness = engine_snapshot.get("readiness")
    if not isinstance(readiness, Mapping):
        raise ValueError("engine readiness evidence is missing")
    decision = str(readiness.get("decision") or "")
    model_contract = readiness.get("model_contract") or {}
    policy = model_contract.get("weight_config_policy") or {}
    global_ready = (
        decision == "PREDICTION_READY"
        and policy.get("emit_prediction") is True
        and policy.get("apply_weights") is True
        and policy.get("impute_missing_values") is False
        and policy.get("renormalize_missing_components") is False
    )

    app_rows = app_report.get("competitions")
    if not isinstance(app_rows, list):
        raise ValueError("app report competitions must be a list")
    joined_rows: list[dict[str, Any]] = []
    for row in app_rows:
        if not isinstance(row, Mapping):
            continue
        existing_status = str(row.get("status") or "not_ready")
        hard_blockers = list(row.get("hard_blockers") or [])
        if not global_ready:
            hard_blockers.append("engine_global_model_feature_readiness_not_prediction_ready")
        hard_blockers.append("engine_app_competition_season_crosswalk_not_approved")
        app_competition = row.get("competition") or {}
        app_season = row.get("season") or {}
        row_join_ready = False
        joined_rows.append({
            **dict(row),
            "app_legacy_status": existing_status,
            "engine_competition_season_join": {
                "status": "NOT_JOINED_NO_APPROVED_APP_TO_ENGINE_COMPETITION_SEASON_CROSSWALK",
                "join_attempted": False,
                "app_identity_namespace": app_competition.get("identity_namespace"),
                "app_canonical_competition_id": app_competition.get("id"),
                "app_canonical_season_id": app_season.get("id"),
                "engine_identity_namespace": engine_catalogue.get("catalogue_version"),
                "engine_catalogue_rows_available": len(catalogue_rows),
                "reason": "No approved exact app-to-engine competition-season crosswalk exists; names and season labels are not join keys.",
            },
            "engine_global_prediction_gate": "ready" if global_ready else "blocked",
            "effective_status": (
                existing_status
                if global_ready and row_join_ready and existing_status == "prediction_ready"
                else "not_ready" if not global_ready or not row_join_ready else existing_status
            ),
            "effective_prediction_ready": bool(
                global_ready and row_join_ready and existing_status == "prediction_ready"
            ),
            "effective_hard_blockers": sorted(set(str(item) for item in hard_blockers)),
        })

    summary = {
        "total_competition_seasons": len(joined_rows),
        "not_ready": sum(row["effective_status"] == "not_ready" for row in joined_rows),
        "partially_ready": sum(row["effective_status"] == "partially_ready" for row in joined_rows),
        "prediction_ready": sum(row["effective_prediction_ready"] for row in joined_rows),
    }
    return {
        "schema_version": 1,
        "report_type": "engine_app_readiness_bridge",
        "generated_at_utc": generated_at_utc,
        "decision": "NOT_PREDICTION_READY" if not global_ready or summary["prediction_ready"] == 0 else "PREDICTION_READY",
        "read_only": True,
        "writes_performed": False,
        "engine_source": {
            "repository": engine_snapshot.get("source_repository"),
            "commit_sha": commit_sha,
            "snapshot_date": engine_snapshot.get("snapshot_date"),
            "snapshot_sha256": engine_snapshot_sha256,
            "source_files": dict(source_files),
        },
        "app_source": {
            "report_generated_at_utc": app_report.get("generated_at_utc"),
            "report_sha256": app_report_sha256,
        },
        "global_engine_readiness": {
            "decision": decision,
            "prediction_gate_ready": global_ready,
            "model_contract": dict(model_contract),
            "feature_components": dict(readiness.get("feature_components") or {}),
            "layer6": dict(readiness.get("layer6_evidence") or {}),
            "layer7": dict(readiness.get("layer7_evidence") or {}),
            "layer8": dict(readiness.get("layer8_evidence") or {}),
            "team_identity": dict(readiness.get("team_identity_evidence") or {}),
            "next_gates": list(readiness.get("next_gates") or []),
        },
        "engine_competition_season_catalogue": {
            "catalogue_version": engine_catalogue.get("catalogue_version"),
            "feature_evidence_scope": engine_catalogue.get("feature_evidence_scope"),
            "summary": dict(catalogue_summary),
            "competitions": [dict(row) for row in catalogue_rows],
        },
        "summary": summary,
        "competitions": joined_rows,
        "limitations": [
            "The engine competition-season catalogue is pinned and exposed, but no approved app-to-engine competition-season crosswalk exists.",
            "No name-only, season-label or provider-candidate join is attempted.",
            "The catalogue confirms official membership only; feature evidence remains global/unscoped and all eight rows remain not prediction-ready.",
            "The bridge can block readiness but cannot promote a competition.",
            "The engine snapshot and catalogue are pinned to source commit/blob SHAs; snapshot and app report SHA-256 values are calculated at runtime.",
        ],
    }


def write_engine_readiness_bridge(
    *,
    engine_snapshot_path: str = "config/engine_readiness_snapshot_2026-11-30.json",
    engine_catalogue_path: str = "config/engine_competition_season_scope_catalogue_2026-11-30.json",
    app_report_path: str = "reports/competition_readiness/latest.json",
    output_dir: str = "reports/competition_readiness",
) -> dict[str, Any]:
    """Build and archive the bridge from pinned local JSON reports."""
    snapshot_bytes = Path(engine_snapshot_path).read_bytes()
    catalogue_bytes = Path(engine_catalogue_path).read_bytes()
    app_bytes = Path(app_report_path).read_bytes()
    snapshot = json.loads(snapshot_bytes)
    engine_catalogue = json.loads(catalogue_bytes)
    app_report = json.loads(app_bytes)
    catalogue_pin = (snapshot.get("source_files") or {}).get("competition_season_scope_catalogue") or {}
    actual_catalogue_blob = hashlib.sha1(
        f"blob {len(catalogue_bytes)}\0".encode("utf-8") + catalogue_bytes
    ).hexdigest()
    if actual_catalogue_blob != catalogue_pin.get("git_blob_sha"):
        raise ValueError("engine competition-season catalogue does not match the pinned Git blob SHA")
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    report = build_engine_readiness_bridge(
        app_report,
        snapshot,
        engine_catalogue,
        app_report_sha256=sha256_bytes(app_bytes),
        engine_snapshot_sha256=sha256_bytes(snapshot_bytes),
        generated_at_utc=now,
    )
    destination = Path(output_dir)
    archive = destination / "archive"
    archive.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(report, indent=2, sort_keys=True) + "\n"
    (destination / "engine_bridge_latest.json").write_text(encoded, encoding="utf-8")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    (archive / f"engine-bridge-{stamp}.json").write_text(encoded, encoding="utf-8")
    return report


if __name__ == "__main__":
    result = write_engine_readiness_bridge()
    print(json.dumps(result["summary"], sort_keys=True))
