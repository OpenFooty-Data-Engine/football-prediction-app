"""Deployment-time application smoke check.

This checks the deployed entry points' syntax and imports the internal modules
used by the Neon runtime and the prediction path. It does not authenticate to
the live Streamlit session or exercise database connections.

Without ``--deployment-url`` it says nothing about any host, and the report
records ``deployment_verified: false`` so a passing import check can never be
read as proof that the deployment is healthy. With a URL it probes that host's
Streamlit health endpoint, and it refuses any host other than the production
origin: an obsolete deployment address must fail loudly instead of answering
"ok" for a different app.
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

PRODUCTION_ORIGIN = "https://openfooty-football-prediction-app.onrender.com"
HEALTH_PATH = "/_stcore/health"

APP_MODULES = (
    # Neon-only runtime path.
    "openfooty_neon_reader",
    "openfooty_neon_cache",
    "openfooty_neon_picker_ui",
    "utc_time",
    "openfooty_contract_drift",
    "openfooty_prediction_gate",
    "openfooty_readiness",
    "openfooty_evidence_snapshot",
    "openfooty_freshness_policy",
    "openfooty_v2_contract",
    "openfooty_v2_compatibility",
    "openfooty_v3_contract",
    "openfooty_v3_compatibility",
    "openfooty_identity_bridge",
    "openfooty_competition_readiness",
    "app_report_persistence",
    "deployment_health_probe",
    "build_info",
    "readiness_artifact",
    # Prediction Lab, stage store and model path.
    "prediction_lab_data",
    "prediction_stage_postgres",
    "database_connection",
    "report_retention",
    "schema_migrations",
    "engine",
    "tvd",
    "prediction_evaluation",
    "prediction_storage",
    "prediction_results",
    "player_availability",
    "statistics_coverage",
    "learning_dataset",
    "learning_experiments",
    "learning_readiness_audit",
    "prediction_stage_store",
    "prediction_history_evaluation",
    "probability_mapping",
    "probability_mapping_ordered",
    "dynamic_state",
    "prediction_policy",
    "prediction_stage_readiness",
    "prediction_evidence_consumer",
    "tactical_indicators",
)

APP_SYMBOLS = {
    "openfooty_neon_reader": (
        "OpenFootyNeonReadError",
        "load_fixture_catalogue",
        "load_fixture_evidence",
    ),
    "openfooty_neon_cache": ("NeonReadCache", "cached_read", "clear_cache"),
    "openfooty_neon_picker_ui": ("render_openfooty_neon_picker",),
    "utc_time": ("as_utc",),
    "openfooty_contract_drift": ("check_contract_drift",),
    "openfooty_prediction_gate": (
        "assess_openfooty_prediction_action",
        "openfooty_stage_mapping_fitted",
    ),
    "openfooty_readiness": ("assess_openfooty_readiness",),
    "openfooty_evidence_snapshot": ("build_openfooty_evidence_snapshot",),
    "openfooty_freshness_policy": ("load_openfooty_freshness_limits",),
    "readiness_artifact": (
        "record_readiness",
        "build_readiness_payload",
        "collect_resource_metrics",
    ),
    "app_report_persistence": (
        "ledger_signature",
        "upload_report_to_github",
        "upload_fixture_diagnostic_to_github",
        "upload_report_once",
        "upload_reports_once_parallel",
    ),
    "prediction_lab_data": ("load_stage_records",),
    "prediction_stage_postgres": (
        "load_prediction_stages",
        "save_prediction_stage",
        "verify_stage_chain",
    ),
    "database_connection": ("connect", "connection_options"),
    "report_retention": ("prune_report_archives", "select_expired_archives"),
    "schema_migrations": ("ensure_schema", "pending_migrations"),
    "prediction_evaluation": (
        "build_availability_snapshot",
        "build_prediction_record",
        "evaluate_prediction_ledger",
        "merge_prediction_records",
    ),
    "prediction_storage": ("load_prediction_ledger", "save_prediction_records"),
    "prediction_results": (
        "verified_final_score",
        "group_completed_fixture_candidates",
        "automatic_result_check_due",
    ),
    "learning_dataset": ("build_learning_dataset",),
    "learning_experiments": ("run_offline_experiments",),
    "learning_readiness_audit": ("build_learning_readiness_audit",),
}


def deployment_origin(value: str) -> str:
    """The normalised HTTPS origin of a deployment URL, or an empty string."""
    text = str(value or "").strip()
    if not text:
        return ""
    parsed = urlparse(text if "://" in text else f"https://{text}")
    if parsed.scheme != "https" or not parsed.netloc:
        return ""
    return f"https://{parsed.netloc.lower()}"


# A suspended Render service cold-starts in about a minute, so a shorter
# timeout reports a healthy deployment as unreachable.
DEFAULT_PROBE_TIMEOUT_SECONDS = 90


def probe_deployment(url: str, *, timeout: int = DEFAULT_PROBE_TIMEOUT_SECONDS, opener=None) -> dict:
    """Probe one host's Streamlit health endpoint; never raise."""
    origin = deployment_origin(url)
    if not origin:
        return {
            "check": "deployment:health",
            "status": "fail",
            "error_type": "InvalidDeploymentUrl",
        }
    if origin != PRODUCTION_ORIGIN:
        # Checking a retired or staging address proves nothing about production,
        # so it is a failure rather than a pass for "some host answered".
        return {
            "check": "deployment:health",
            "status": "fail",
            "error_type": "UnexpectedDeploymentHost",
            "checked_origin": origin,
            "expected_origin": PRODUCTION_ORIGIN,
        }
    request = Request(
        f"{origin}{HEALTH_PATH}",
        headers={"User-Agent": "OpenFooty-Deployment-Smoke-Check/1.3"},
    )
    open_url = opener or urlopen
    try:
        with open_url(request, timeout=timeout) as response:
            status = response.status
            body = response.read(256).decode("utf-8", errors="replace").strip()
    except HTTPError as exc:
        status = exc.code
        body = exc.read(256).decode("utf-8", errors="replace").strip()
    except (URLError, TimeoutError, OSError) as exc:
        return {
            "check": "deployment:health",
            "status": "fail",
            "error_type": type(exc).__name__,
            "checked_origin": origin,
        }
    healthy = status == 200 and body.lower() == "ok"
    return {
        "check": "deployment:health",
        "status": "pass" if healthy else "fail",
        "checked_origin": origin,
        "http_status": status,
        **({} if healthy else {"error_type": "UnhealthyDeployment"}),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--deployment-url",
        default=os.environ.get("OPENFOOTY_DEPLOYMENT_URL", ""),
        help=(
            "Probe this deployment's health endpoint. Only the production origin "
            "is accepted."
        ),
    )
    arguments = parser.parse_args(argv)
    checks = []
    app_path = Path(__file__).with_name("app.py")
    try:
        source = app_path.read_text(encoding="utf-8")
        compile(source, str(app_path), "exec")
        checks.append({"id": "app_entrypoint_syntax", "status": "pass"})
    except Exception as exc:  # noqa: BLE001
        checks.append({
            "id": "app_entrypoint_syntax",
            "status": "fail",
            "error_type": type(exc).__name__,
            "line": getattr(exc, "lineno", None),
        })

    for module_name in APP_MODULES:
        try:
            importlib.import_module(module_name)
            checks.append({"id": f"import:{module_name}", "status": "pass"})
        except Exception as exc:  # noqa: BLE001
            # Do not print exception messages: third-party errors can contain
            # connection details or credential-bearing URLs.
            checks.append({
                "id": f"import:{module_name}",
                "status": "fail",
                "error_type": type(exc).__name__,
            })

    for module_name, symbol_names in APP_SYMBOLS.items():
        try:
            module = importlib.import_module(module_name)
            for symbol_name in symbol_names:
                status = "pass" if callable(getattr(module, symbol_name, None)) else "fail"
                check = {"id": f"symbol:{module_name}.{symbol_name}", "status": status}
                if status == "fail":
                    check["error_type"] = "MissingOrNonCallableSymbol"
                checks.append(check)
        except Exception as exc:  # noqa: BLE001
            checks.append({
                "id": f"symbols:{module_name}",
                "status": "fail",
                "error_type": type(exc).__name__,
            })

    readonly_url = str(os.environ.get("OPENFOOTY_APP_READONLY_DATABASE_URL") or "").strip()
    if readonly_url:
        try:
            from openfooty_contract_drift import check_contract_drift

            drift = check_contract_drift(readonly_url)
            checks.append({
                "id": "openfooty_contract_drift",
                "status": "pass" if drift["status"] in {"pass", "warn"} else "fail",
                "drift_status": drift["status"],
            })
        except Exception as exc:  # noqa: BLE001
            checks.append({
                "id": "openfooty_contract_drift",
                "status": "fail",
                "error_type": type(exc).__name__,
            })

    requested_url = str(arguments.deployment_url or "").strip()
    deployment_probe = None
    if requested_url:
        deployment_probe = probe_deployment(requested_url)
        checks.append(
            {key: value for key, value in deployment_probe.items() if key != "check"}
            | {"id": deployment_probe["check"]}
        )

    failed = [check for check in checks if check["status"] == "fail"]
    # Health is only verified when a host was actually probed and answered.
    deployment_verified = bool(deployment_probe and deployment_probe["status"] == "pass")
    report = {
        "operation": "application_code_smoke_check",
        "checked_at_utc": datetime.now(UTC).isoformat(),
        "status": "fail" if failed else "pass",
        "checks_passed": len(checks) - len(failed),
        "checks_failed": len(failed),
        "deployment_url": requested_url or None,
        "deployment_verified": deployment_verified,
        "checks": checks,
        "scope": (
            "Entry-point syntax and imports of app.py, the Neon runtime and the "
            "prediction path. Does not authenticate to the live Streamlit session "
            "or test database connectivity. A passing import check is not evidence "
            "that any deployment is healthy: read deployment_verified for that, "
            "and the readiness heartbeat for the deployed commit."
        ),
    }
    print(json.dumps(report, indent=2))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
