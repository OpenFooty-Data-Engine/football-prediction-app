"""Deployment-time application smoke check.

This checks the deployed entry points' syntax and imports the same internal
modules used by app.py and the Prediction Lab page. It does not claim to
authenticate to the live Streamlit session or exercise provider credentials or
database connections.
"""
from __future__ import annotations

import ast
import importlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

APP_MODULES = (
    # Live Neon-only runtime path (the only UI that runs in production).
    "openfooty_neon_reader",
    "openfooty_neon_picker_ui",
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
    # Prediction Lab page and its PostgreSQL history path.
    "prediction_lab_data",
    "prediction_stage_postgres",
    "database_connection",
    "report_retention",
    "schema_migrations",
    "api_football",
    "api_ninjas",
    "highlightly",
    "sportmonks",
    "data_layer2",
    "sportmonks_layer2",
    "sportmonks_candidate_verification",
    "provider_core",
    "engine",
    "tvd",
    "provider_config",
    "livescore_football",
    "competition_crosswalk",
    "provider_health",
    "provider_corroboration",
    "highlightly_match_enrichment",
    "highlightly_player_enrichment",
    "prediction_evaluation",
    "prediction_storage",
    "prediction_results",
    "prediction_readiness",
    "player_availability",
    "statistics_coverage",
    "system_diagnostics",
    "provider_data_storage",
    "football_repository",
    "temporary_fixture_store",
    "free_fixture_adapters",
    "free_fixture_observation_pipeline",
    "provider_entity_crosswalk",
    "provider_crosswalk_review_report",
    "free_fixture_result_sync",
    "free_fixture_canonical_promotion",
    "free_fixture_provider_refresh",
    "free_fixture_crosswalk_audit",
    "free_fixture_window_coverage",
    "free_fixture_auto_promotion",
    "integration_smoke_check",
    "provider_league_catalogue_audit",
    "sportmonks_catalogue_sync",
    "learning_dataset",
    "learning_experiments",
    "learning_readiness_audit",
)

APP_SYMBOLS = {
    "openfooty_neon_reader": (
        "OpenFootyNeonReadError", "load_fixture_catalogue", "load_fixture_evidence",
    ),
    "openfooty_neon_picker_ui": ("render_openfooty_neon_picker",),
    "openfooty_client": (
        "OpenFootyTriggerClient", "OpenFootyTriggerError", "catalogue_status_message",
    ),
    "openfooty_picker_ui": ("render_openfooty_picker",),
    "openfooty_prediction_gate": (
        "assess_openfooty_prediction_action", "openfooty_stage_mapping_fitted",
    ),
    "openfooty_readiness": ("assess_openfooty_readiness",),
    "openfooty_evidence_snapshot": ("build_openfooty_evidence_snapshot",),
    "openfooty_freshness_policy": ("load_openfooty_freshness_limits",),
    "app_report_persistence": (
        "ledger_signature", "upload_report_to_github", "upload_fixture_diagnostic_to_github",
        "upload_report_once", "upload_reports_once_parallel",
    ),
    "prediction_lab_data": ("load_stage_records",),
    "prediction_stage_postgres": (
        "load_prediction_stages", "save_prediction_stage", "verify_stage_chain",
    ),
    "database_connection": ("connect", "connection_options"),
    "report_retention": ("prune_report_archives", "select_expired_archives"),
    "schema_migrations": ("ensure_schema", "pending_migrations"),
    "free_fixture_adapters": ("BzzoiroAdapter", "OpenLigaDBAdapter", "OpenFootballAdapter", "OpenMatchdayAdapter"),
    "livescore_football": ("LiveScoreFootballClient", "LiveScoreFootballError"),
    "provider_config": ("provider_readiness",),
    "prediction_evaluation": (
        "build_availability_snapshot", "build_prediction_record",
        "evaluate_prediction_ledger", "evaluate_tipmaster_benchmark",
        "merge_prediction_records",
    ),
    "prediction_storage": ("load_prediction_ledger", "save_prediction_records"),
    "prediction_results": (
        "verified_final_score", "group_completed_fixture_candidates",
        "automatic_result_check_due",
    ),
    "provider_data_storage": (
        "check_provider_storage_connection", "verify_provider_storage_round_trip",
        "build_provider_cache_key", "load_provider_snapshot", "save_provider_snapshot",
        "save_provider_snapshot_and_record_run", "record_provider_collection_run",
        "save_provider_reliability_snapshot", "load_provider_reliability_history",
        "save_conflict_resolution_audit", "load_conflict_resolution_audit",
        "save_discovered_competition_registry", "load_competition_registry",
    ),
    "temporary_fixture_store": (
        "add_temporary_upcoming_fixtures",
        "search_temporary_upcoming_fixtures",
    ),
    "free_fixture_observation_pipeline": (
        "collect_openligadb_observations",
        "collect_openfootball_observations",
        "collect_openmatchday_observations",
        "collect_livescore_observations",
        "collect_bzzoiro_observations",
    ),
    "provider_entity_crosswalk": (
        "save_explicit_provider_entity_links",
        "load_provider_entity_links",
        "extract_provider_entities_from_observations",
        "load_provider_entity_links_by_type",
        "provider_season_entity_id",
    ),
    "provider_crosswalk_review_report": ("build_provider_crosswalk_review_report",),
    "free_fixture_result_sync": ("sync_free_source_results",),
    "free_fixture_canonical_promotion": ("review_and_promote_free_fixture_observations",),
    "free_fixture_provider_refresh": ("refresh_free_fixture_sources",),
    "free_fixture_crosswalk_audit": ("build_crosswalk_audit",),
    "free_fixture_window_coverage": ("build_free_fixture_window_coverage", "build_window_coverage_report"),
    "free_fixture_auto_promotion": ("run_automatic_fixture_promotion",),
    "integration_smoke_check": ("run_check", "api_football_account_probe"),
    "provider_league_catalogue_audit": ("audit_highlightly", "audit_livescore"),
    "learning_dataset": ("build_learning_dataset",),
    "learning_experiments": ("run_offline_experiments",),
    "learning_readiness_audit": ("build_learning_readiness_audit",),
    "sportmonks_catalogue_sync": ("select_current_seasons", "sync_sportmonks_catalogue"),
}


def has_eager_crosswalk_review_import(source: str) -> bool:
    """Detect the startup-time import pattern that previously broke Streamlit boot."""
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module == "provider_crosswalk_review_report":
            return True
        if isinstance(node, ast.Import) and any(
            alias.name == "provider_crosswalk_review_report" for alias in node.names
        ):
            return True
        if isinstance(node, ast.Try):
            for child in ast.walk(node):
                if isinstance(child, ast.ImportFrom) and child.module == "provider_crosswalk_review_report":
                    return True
                if isinstance(child, ast.Import):
                    if any(alias.name == "provider_crosswalk_review_report" for alias in child.names):
                        return True
    return False


def main() -> int:
    checks = []
    app_path = Path(__file__).with_name("app.py")
    try:
        source = app_path.read_text(encoding="utf-8")
        compile(source, str(app_path), "exec")
        checks.append({"id": "app_entrypoint_syntax", "status": "pass"})
        if has_eager_crosswalk_review_import(source):
            checks.append({
                "id": "app_eager_import_safety",
                "status": "fail",
                "error_type": "ProviderCrosswalkReviewImportedAtStartup",
            })
        else:
            checks.append({"id": "app_eager_import_safety", "status": "pass"})
    except Exception as exc:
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
        except Exception as exc:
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
        except Exception as exc:
            checks.append({
                "id": f"symbols:{module_name}",
                "status": "fail",
                "error_type": type(exc).__name__,
            })

    failed = [check for check in checks if check["status"] == "fail"]
    report = {
        "operation": "application_code_smoke_check",
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "fail" if failed else "pass",
        "checks_passed": len(checks) - len(failed),
        "checks_failed": len(failed),
        "checks": checks,
        "scope": (
            "Entry-point syntax and imports of app.py and the Prediction Lab "
            "page's internal modules. Does not authenticate to the live "
            "Streamlit session or test provider credentials, external APIs, or "
            "database connectivity."
        ),
    }
    print(json.dumps(report, indent=2))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
