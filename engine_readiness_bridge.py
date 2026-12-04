"""Read-only bridge between the pinned OpenFooty engine snapshot and app readiness."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

PROJECT_OWNER_REVIEWER_ID = "github:jacksonader003-ship-it"

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
GIT_SHA_RE = re.compile(r"^[0-9a-f]{40}$")


def git_blob_sha(payload: bytes) -> str:
    return hashlib.sha1(f"blob {len(payload)}\0".encode("utf-8") + payload).hexdigest()


def validate_app_engine_crosswalk(
    crosswalk: Mapping[str, Any], engine_catalogue: Mapping[str, Any]
) -> dict[tuple[str, str], dict[str, Any]]:
    """Validate mapping cardinality and exact engine catalogue targets."""
    if crosswalk.get("schema_version") != 1:
        raise ValueError("unsupported app-engine crosswalk schema_version")
    if crosswalk.get("crosswalk_version") != "app-to-openfooty-competition-season-v1":
        raise ValueError("unsupported app-engine crosswalk version")
    mappings = crosswalk.get("mappings")
    if not isinstance(mappings, list):
        raise ValueError("app-engine crosswalk mappings must be a list")
    by_app: dict[tuple[str, str], dict[str, Any]] = {}
    seen_engine: set[tuple[str, str]] = set()
    for item in mappings:
        if not isinstance(item, Mapping):
            raise ValueError("crosswalk contains a non-object mapping")
        app_key = (
            str(item.get("app_canonical_competition_id") or ""),
            str(item.get("app_canonical_season_id") or ""),
        )
        engine_key = (
            str(item.get("engine_competition_id") or ""),
            str(item.get("engine_season_id") or ""),
        )
        if not all(app_key) or not all(engine_key):
            raise ValueError("crosswalk mappings require exact app and engine competition-season IDs")
        if app_key in by_app:
            raise ValueError("duplicate app competition-season mapping / one-to-many mapping rejected")
        if engine_key in seen_engine:
            raise ValueError("duplicate engine target / many-to-one mapping rejected")
        status = str(item.get("decision_status") or "")
        if status not in {"approved", "pending_review", "blocked"}:
            raise ValueError(f"unsupported crosswalk decision_status: {status}")
        reviewer_ids = item.get("reviewer_ids")
        reviewed_at = item.get("reviewed_at_utc")
        evidence_refs = item.get("evidence_refs")
        if status == "approved":
            if (
                not isinstance(evidence_refs, list)
                or not evidence_refs
                or any(not isinstance(ref, str) or not ref.strip() for ref in evidence_refs)
                or not isinstance(reviewer_ids, list)
                or len(reviewer_ids) != 1
                or reviewer_ids[0] != PROJECT_OWNER_REVIEWER_ID
            ):
                raise ValueError(
                    "approved crosswalk mappings require evidence and the authenticated project owner"
                )
            if not isinstance(reviewed_at, str) or not reviewed_at.endswith("Z"):
                raise ValueError("approved crosswalk mappings require an explicit UTC review timestamp")
            try:
                parsed_reviewed_at = datetime.fromisoformat(reviewed_at[:-1] + "+00:00")
            except ValueError as error:
                raise ValueError("approved crosswalk review timestamp must be ISO-8601 UTC") from error
            if parsed_reviewed_at.utcoffset() != timezone.utc.utcoffset(parsed_reviewed_at):
                raise ValueError("approved crosswalk review timestamp must be UTC")
        elif reviewer_ids not in (None, []) or reviewed_at is not None:
            raise ValueError("pending or blocked crosswalk mappings cannot carry approval review metadata")
        by_app[app_key] = dict(item)
        seen_engine.add(engine_key)
    return by_app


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
    app_engine_crosswalk: Mapping[str, Any] | None = None,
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

    crosswalk = app_engine_crosswalk or {
        "schema_version": 1,
        "crosswalk_version": "app-to-openfooty-competition-season-v1",
        "app_identity_namespace": "app_football_repository_v1",
        "engine_identity_namespace": "openfooty-official-competition-catalogue-v1",
        "mappings": [],
    }
    if crosswalk.get("app_identity_namespace") != "app_football_repository_v1":
        raise ValueError("crosswalk app identity namespace does not match the app contract")
    if crosswalk.get("engine_identity_namespace") != "openfooty-official-competition-catalogue-v1":
        raise ValueError("crosswalk engine identity namespace does not match the engine catalogue")
    crosswalk_by_app = validate_app_engine_crosswalk(crosswalk, engine_catalogue)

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
        app_competition = row.get("competition") or {}
        app_season = row.get("season") or {}
        app_competition_id = str(app_competition.get("id") or row.get("canonical_competition_id") or "")
        app_season_id = str(app_season.get("id") or row.get("canonical_season_id") or row.get("season_id") or "")
        row_join_ready = False
        join_status = "NO_CANDIDATE"
        mapping = None
        engine_competition_id = None
        engine_season_id = None
        engine_row_feature_ready = False
        if not app_competition_id or not app_season_id:
            join_status = "MISSING_APP_CANONICAL_IDENTITY"
        else:
            mapping = crosswalk_by_app.get((app_competition_id, app_season_id))
            if mapping is None:
                join_status = "NO_CANDIDATE"
            elif mapping.get("decision_status") != "approved":
                join_status = "PENDING_REVIEW"
            else:
                engine_competition_id = str(mapping.get("engine_competition_id") or "")
                engine_season_id = str(mapping.get("engine_season_id") or "")
                target = (engine_competition_id, engine_season_id)
                if target not in catalogue_keys:
                    join_status = "SEASON_MISMATCH"
                else:
                    join_status = "APPROVED_EXACT_JOIN"
                    row_join_ready = True
                    engine_row = next(
                        item for item in catalogue_rows
                        if (str(item.get("competition_id")), str(item.get("season_id"))) == target
                    )
                    engine_row_feature_ready = bool(
                        (engine_row.get("readiness") or {}).get("prediction_ready") is True
                    )
        if not row_join_ready:
            hard_blockers.append("engine_app_competition_season_crosswalk_not_approved")
        if row_join_ready and not engine_row_feature_ready:
            hard_blockers.append("engine_competition_season_feature_evidence_not_prediction_ready")
        joined_rows.append({
            **dict(row),
            "app_legacy_status": existing_status,
            "engine_competition_season_join": {
                "status": join_status,
                "join_attempted": bool(app_competition_id and app_season_id),
                "app_identity_namespace": app_competition.get("identity_namespace"),
                "app_canonical_competition_id": app_competition.get("id"),
                "app_canonical_season_id": app_season.get("id"),
                "engine_identity_namespace": engine_catalogue.get("catalogue_version"),
                "engine_competition_id": engine_competition_id,
                "engine_season_id": engine_season_id,
                "engine_catalogue_rows_available": len(catalogue_rows),
                "crosswalk_version": crosswalk.get("crosswalk_version"),
                "evidence_refs": list((mapping or {}).get("evidence_refs") or []),
                "reason": (
                    "Exact reviewed canonical competition and season IDs match the pinned engine catalogue."
                    if row_join_ready else
                    "No exact approved canonical competition-season mapping is available; labels and provider-native IDs are not join keys."
                ),
            },
            "engine_global_prediction_gate": "ready" if global_ready else "blocked",
            "engine_competition_season_feature_gate": "ready" if engine_row_feature_ready else "blocked",
            "effective_status": (
                existing_status
                if global_ready and row_join_ready and engine_row_feature_ready and existing_status == "prediction_ready"
                else "not_ready" if not global_ready or not row_join_ready or not engine_row_feature_ready else existing_status
            ),
            "effective_prediction_ready": bool(
                global_ready and row_join_ready and engine_row_feature_ready and existing_status == "prediction_ready"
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
            "foundation_integrity_baseline": dict(readiness.get("foundation_integrity_baseline") or {}),
            "next_gates": list(readiness.get("next_gates") or []),
        },
        "engine_competition_season_catalogue": {
            "catalogue_version": engine_catalogue.get("catalogue_version"),
            "feature_evidence_scope": engine_catalogue.get("feature_evidence_scope"),
            "summary": dict(catalogue_summary),
            "competitions": [dict(row) for row in catalogue_rows],
        },
        "app_engine_crosswalk": {
            "crosswalk_version": crosswalk.get("crosswalk_version"),
            "mapping_count": len(crosswalk.get("mappings") or []),
            "approved_mapping_count": sum(1 for item in (crosswalk.get("mappings") or []) if item.get("decision_status") == "approved"),
            "review_queue": list(crosswalk.get("review_queue") or []),
        },
        "summary": summary,
        "competitions": joined_rows,
        "limitations": [
            "The app-to-engine crosswalk is independently pinned by a Git blob SHA; only exact canonical competition and season IDs can join.",
            "No name-only, season-label or provider-candidate join is attempted.",
            "The catalogue confirms official membership only; feature evidence remains global/unscoped and all eight rows remain not prediction-ready.",
            "The bridge can block readiness but cannot promote a competition.",
            "The engine snapshot and catalogue are pinned to source commit/blob SHAs; snapshot and app report SHA-256 values are calculated at runtime.",
        ],
    }


def write_engine_readiness_bridge(
    *,
    engine_snapshot_path: str = "config/engine_readiness_snapshot_2026-12-01.json",
    engine_catalogue_path: str = "config/engine_competition_season_scope_catalogue_2026-12-01.json",
    app_report_path: str = "reports/competition_readiness/latest.json",
    output_dir: str = "reports/competition_readiness",
    crosswalk_path: str = "config/app_engine_competition_season_crosswalk.v1.json",
    crosswalk_pin_path: str = "config/app_engine_crosswalk_pin.v1.json",
) -> dict[str, Any]:
    """Build and archive the bridge from pinned local JSON reports."""
    snapshot_bytes = Path(engine_snapshot_path).read_bytes()
    catalogue_bytes = Path(engine_catalogue_path).read_bytes()
    app_bytes = Path(app_report_path).read_bytes()
    crosswalk_bytes = Path(crosswalk_path).read_bytes()
    pin = json.loads(Path(crosswalk_pin_path).read_text(encoding="utf-8"))
    actual_crosswalk_blob = git_blob_sha(crosswalk_bytes)
    if pin.get("crosswalk_path") != crosswalk_path or actual_crosswalk_blob != pin.get("git_blob_sha"):
        raise ValueError("app-engine crosswalk does not match its pinned Git blob SHA")
    crosswalk = json.loads(crosswalk_bytes)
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
        app_engine_crosswalk=crosswalk,
    )
    destination = Path(output_dir)
    archive = destination / "archive"
    archive.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(report, indent=2, sort_keys=True) + "\n"
    (destination / "engine_bridge_latest.json").write_text(encoded, encoding="utf-8")
    markdown_lines = [
        "# Engine-to-app competition-season readiness bridge",
        "",
        f"- Generated: {now}",
        f"- Decision: {report['decision']}",
        f"- App rows: {report['summary']['total_competition_seasons']}",
        f"- Approved crosswalk mappings: {report['app_engine_crosswalk']['approved_mapping_count']}",
        f"- Prediction-ready rows: {report['summary']['prediction_ready']}",
        "",
        "| App competition | App season | Join status | Effective status |",
        "|---|---|---|---|",
    ]
    for item in report["competitions"]:
        comp = item.get("competition") or {}
        season = item.get("season") or {}
        comp_name = comp.get("name") or item.get("competition_name") or item.get("app_competition_label") or ""
        season_name = season.get("name") or item.get("season_name") or item.get("app_season_label") or ""
        join = item.get("engine_competition_season_join") or {}
        markdown_lines.append(
            f"| {comp_name} | {season_name} | "
            f"{join.get('status', '')} | {item.get('effective_status', '')} |"
        )
    markdown_lines.extend([
        "",
        "## Safeguards",
        "",
        "- Read-only: no fixture promotion, database writes, prediction-ledger writes, model training or model-weight changes.",
        "- Global engine readiness remains a hard gate; identity joins alone cannot activate prediction.",
        "- Names, season labels and provider-native IDs are not join keys.",
        "",
    ])
    markdown_text = "\n".join(markdown_lines)
    (destination / "engine_bridge_latest.md").write_text(markdown_text, encoding="utf-8")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    (archive / f"engine-bridge-{stamp}.json").write_text(encoded, encoding="utf-8")
    (archive / f"engine-bridge-{stamp}.md").write_text(markdown_text, encoding="utf-8")
    return report


if __name__ == "__main__":
    result = write_engine_readiness_bridge()
    print(json.dumps(result["summary"], sort_keys=True))
