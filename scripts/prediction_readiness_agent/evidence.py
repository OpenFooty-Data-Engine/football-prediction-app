"""Read-only evidence loading and freshness/schema validation."""
from __future__ import annotations
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REQUIRED_REPORTS = {
    "competition_readiness": "reports/competition_readiness/latest.json",
    "layer2_history_parity": "reports/layer2_real_history_parity/latest.json",
    "learning_governance": "reports/learning_readiness/latest.json",
    "provider_identity_parity": "reports/provider_independent_catalogue/approved_link_parity_latest.json",
    "engine_bridge": "reports/competition_readiness/engine_bridge_latest.json",
}
WORKSTREAMS = (
    "engine_identity_registry",
    "engine_layer6_8_evidence",
    "app_engine_contract_adapter",
    "app_historical_parity_diagnostics",
    "engine_competition_evaluation",
    "app_forecast_ledger_governance",
)

def parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)

def load_json(root: Path, relative: str) -> tuple[dict | None, str | None]:
    path = (root / relative).resolve()
    try:
        path.relative_to(root.resolve())
    except ValueError:
        return None, "path_outside_repository"
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None, "missing"
    except (OSError, json.JSONDecodeError):
        return None, "invalid_json"
    if not isinstance(value, dict):
        return None, "invalid_shape"
    return value, None

def inspect_report(name: str, path: str, value: dict | None, error: str | None, now: datetime, max_age_hours: int) -> dict:
    if error:
        return {"name": name, "path": path, "status": "missing" if error == "missing" else "invalid", "reason": error}
    stamp = next((value.get(k) for k in ("generated_at_utc", "generated_at", "created_at_utc", "timestamp") if value.get(k)), None)
    parsed = parse_time(stamp)
    if parsed is None:
        return {"name": name, "path": path, "status": "unverified", "reason": "missing_or_invalid_timezone_aware_timestamp"}
    age = (now - parsed).total_seconds() / 3600
    if age < 0:
        return {"name": name, "path": path, "status": "unverified", "reason": "timestamp_in_future"}
    if age > max_age_hours:
        return {"name": name, "path": path, "status": "stale", "age_hours": round(age, 2), "generated_at": parsed.isoformat()}
    return {"name": name, "path": path, "status": "current", "age_hours": round(age, 2), "generated_at": parsed.isoformat()}

def inspect_workstream_report(name: str, path: str, value: dict | None, error: str | None, now: datetime, max_age_hours: int) -> dict:
    """Validate workstream identity/schema, freshness and declared completion status."""
    status = inspect_report(name, path, value, error, now, max_age_hours)
    if error or status.get("status") != "current":
        return status
    required = {
        "schema_version", "workstream", "generated_at_utc", "status",
        "verified_coverage", "blockers", "test_commands", "test_results",
        "owned_paths", "limitations",
    }
    missing = sorted(required - set(value))
    if missing:
        return {"name": name, "path": path, "status": "invalid",
                "reason": "missing_required_fields", "missing_fields": missing}
    if value.get("schema_version") != 1:
        return {"name": name, "path": path, "status": "invalid",
                "reason": "unsupported_workstream_schema_version"}
    if value.get("workstream") != name:
        return {"name": name, "path": path, "status": "invalid",
                "reason": "workstream_identity_mismatch",
                "declared_workstream": value.get("workstream")}
    if (not isinstance(value.get("blockers"), list)
            or not isinstance(value.get("test_commands"), list)
            or not isinstance(value.get("owned_paths"), list)
            or not isinstance(value.get("limitations"), list)
            or not isinstance(value.get("verified_coverage"), (dict, list))
            or not isinstance(value.get("test_results"), (dict, list))):
        return {"name": name, "path": path, "status": "invalid",
                "reason": "workstream_report_field_type_mismatch"}
    declared = str(value.get("status") or "").strip().upper()
    status["declared_status"] = declared
    coverage = value.get("verified_coverage")
    test_results = value.get("test_results")
    if declared in {"READY", "VERIFIED", "PARTIAL", "PARTIALLY_READY"} and not coverage:
        return {**status, "status": "invalid", "reason": "empty_verified_coverage"}

    known_test_states = {
        "PASS", "PASSED", "ALL_PASS", "SUCCESS", "SUCCEEDED",
        "FAIL", "FAILED", "FAILURE", "ERROR", "ERRORED",
        "SKIPPED", "PENDING", "NOT_RUN", "NOT_STARTED",
    }

    def collect_test_states(item):
        states = []
        if isinstance(item, dict):
            for key, child in item.items():
                if key == "status" and isinstance(child, str):
                    states.append(child.strip().upper())
                elif isinstance(child, str) and child.strip().upper() in known_test_states:
                    states.append(child.strip().upper())
                else:
                    states.extend(collect_test_states(child))
        elif isinstance(item, list):
            for child in item:
                states.extend(collect_test_states(child))
        return states

    test_states = collect_test_states(test_results)
    failed_tests = [item for item in test_states if item in {"FAIL", "FAILED", "FAILURE", "ERROR", "ERRORED"}]
    all_tests_passed = bool(test_states) and all(
        item in {"PASS", "PASSED", "ALL_PASS", "SUCCESS", "SUCCEEDED"}
        for item in test_states
    )
    if declared in {"READY", "VERIFIED"}:
        if value["blockers"]:
            status["status"] = "blocked"
            status["reason"] = "verified_report_contains_blockers"
        elif failed_tests or not all_tests_passed:
            status["status"] = "blocked"
            status["reason"] = "verified_report_tests_not_all_passed"
            status["test_states"] = test_states
        else:
            status["status"] = "current"
    elif declared in {"PARTIAL", "PARTIALLY_READY"}:
        if failed_tests:
            status["status"] = "blocked"
            status["reason"] = "partial_report_contains_failed_tests"
            status["test_states"] = test_states
        else:
            status["status"] = "partial"
            status["reason"] = "workstream_report_declares_partial"
    elif declared in {"BLOCKED", "PENDING", "FAIL", "FAILED"}:
        status["status"] = "blocked"
        status["reason"] = "workstream_report_declares_blocked"
    else:
        status["status"] = "invalid"
        status["reason"] = "unknown_workstream_report_status"
    return status


def collect_evidence(root: Path, now: datetime, max_age_hours: int = 72, active_prs: list[dict] | None = None, active_runs: list[dict] | None = None) -> dict:
    reports = {}
    payloads = {}
    for name, path in REQUIRED_REPORTS.items():
        payload, error = load_json(root, path)
        payloads[name] = payload
        reports[name] = inspect_report(name, path, payload, error, now, max_age_hours)
    manifest, manifest_error = load_json(root, "reports/prediction_readiness_agent/evidence_manifest.json")
    workstreams = {}
    if manifest_error:
        for name in WORKSTREAMS:
            workstreams[name] = {"status": "missing", "reason": "evidence_manifest_missing"}
    else:
        declared = manifest.get("workstreams", {})
        for name in WORKSTREAMS:
            item = declared.get(name) if isinstance(declared, dict) else None
            if not isinstance(item, dict) or not isinstance(item.get("path"), str):
                workstreams[name] = {"status": "missing", "reason": "no_evidence_reference"}
                continue
            payload, error = load_json(root, item["path"])
            status = inspect_workstream_report(name, item["path"], payload, error, now, max_age_hours)
            status["owner"] = item.get("owner")
            status["task_id"] = item.get("task_id")
            workstreams[name] = status
    active_prs = active_prs or []
    active_runs = active_runs or []
    for name, item in workstreams.items():
        manifest_item = (manifest or {}).get("workstreams", {}).get(name, {}) if isinstance(manifest, dict) else {}
        owned = set(manifest_item.get("owned_paths", [])) if isinstance(manifest_item, dict) else set()
        overlaps = []
        for pr in active_prs:
            pr_files = {str(x.get("path")) if isinstance(x, dict) else str(x) for x in pr.get("files", [])}
            shared = sorted(owned & pr_files)
            if shared:
                overlaps.append({"pr": pr.get("number"), "title": pr.get("title"), "paths": shared})
        expected_workflows = set(manifest_item.get("workflow_names", [])) if isinstance(manifest_item, dict) else set()
        expected_branches = set(manifest_item.get("owned_branches", [])) if isinstance(manifest_item, dict) else set()
        run_overlaps = [
            {"run_id": run.get("databaseId") or run.get("id"), "workflow": run.get("workflowName") or run.get("name"), "branch": run.get("headBranch")}
            for run in active_runs
            if (run.get("workflowName") or run.get("name")) in expected_workflows or run.get("headBranch") in expected_branches
        ]
        if overlaps or run_overlaps:
            item["status"] = "conflict"
            item["active_pr_overlaps"] = overlaps
            item["active_workflow_overlaps"] = run_overlaps
    return {"reports": reports, "payloads": payloads, "workstreams": workstreams, "manifest": manifest or {}, "active_workflows": active_runs}
