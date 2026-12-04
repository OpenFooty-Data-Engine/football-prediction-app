"""Deterministic timestamped JSON report generation."""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any

def build_report(run_id: str, commit: str, decision: dict[str, Any], evidence: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": 2,
        "agent": "prediction_readiness_agent",
        "run_id": str(run_id),
        "source_commit": commit,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "decision": decision,
        "evidence": {
            "reports": evidence["reports"],
            "workstreams": evidence["workstreams"],
            "active_workflows": evidence.get("active_workflows", []),
        },
        "execution_mode": "deterministic_no_llm",
        "safety": {
            "evidence_access": "read_only",
            "reporting_writes": "GitHub Actions artifacts and tracking issue comment only",
            "provider_requests": 0,
            "database_writes": 0,
            "prediction_writes": 0,
            "training_runs": 0,
            "model_weights_modified": False,
            "tvd_modified": False,
            "missing_values_imputed": False,
        },
    }
