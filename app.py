"""Football Prediction Lab — Layer 2 automatic data collection."""
from __future__ import annotations
import json
import base64
import hashlib
import time
import re
import traceback
import logging
import os
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
import requests
import pandas as pd
import streamlit as st
# Capture startup/import failures before the rest of the application loads.
def _setting_enabled(name):
    value = os.getenv(name, "")
    if not value:
        try:
            value = st.secrets.get(name, "")
        except Exception:
            value = ""
    return str(value).strip().casefold() in {"1", "true", "yes", "on"}


def _redact_runtime_trace(raw_trace):
    try:
        secret_values = []
        for key in st.secrets:
            value = st.secrets.get(key)
            if isinstance(value, (str, int, float)) and str(value):
                secret_values.append(str(value))
        for secret in sorted(set(secret_values), key=len, reverse=True):
            raw_trace = raw_trace.replace(secret, "[REDACTED]")
    except Exception:
        pass
    raw_trace = re.sub(r"(?i)(Bearer\s+)[A-Za-z0-9._~+/=-]+", r"\1[REDACTED]", raw_trace)
    raw_trace = re.sub(r"(postgres(?:ql)?://[^:/\s]+:)[^@/\s]+@", r"\1[REDACTED]@", raw_trace)
    raw_trace = re.sub(r"(?i)(api[_-]?key|token|password|secret)(\s*[=:]\s*)[^\s,;]+", r"\1\2[REDACTED]", raw_trace)
    return raw_trace[-24000:]


def _upload_startup_failure(trace_text, event_name="streamlit_application_error"):
    token = st.secrets.get("GITHUB_REPORT_TOKEN", "")
    if not token:
        raise RuntimeError("GITHUB_REPORT_TOKEN is not configured.")
    generated = datetime.now(timezone.utc)
    payload = {
        "report_name": "streamlit_runtime_logs",
        "generated_at_utc": generated.isoformat(),
        "event": event_name,
        "traceback": trace_text,
        "sensitive_data_policy": "Secrets and credential patterns are redacted; no prediction ledger or user data is included.",
    }
    encoded = base64.b64encode(json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")).decode("ascii")
    owner_repo = "OpenFooty-Data-Engine/football-prediction-app"
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    def put(path, message, existing_sha=None):
        body = {"message": message, "content": encoded}
        if existing_sha:
            body["sha"] = existing_sha
        response = requests.put(
            f"https://api.github.com/repos/{owner_repo}/contents/{path}",
            headers=headers, json=body, timeout=25,
        )
        if response.status_code not in (200, 201):
            raise RuntimeError(f"GitHub log upload failed (HTTP {response.status_code}).")
        return response.json().get("content", {}).get("html_url")

    stamp = generated.strftime("%Y%m%dT%H%M%S%fZ")
    archive = f"reports/streamlit_runtime_logs/archive/{stamp}.json"
    latest = "reports/streamlit_runtime_logs/latest.json"
    put(archive, "Archive redacted Streamlit startup failure log")
    current = requests.get(
        f"https://api.github.com/repos/{owner_repo}/contents/{latest}",
        headers=headers, timeout=20,
    )
    if current.status_code not in (200, 404):
        raise RuntimeError(f"GitHub latest-log lookup failed (HTTP {current.status_code}).")
    existing_sha = current.json().get("sha") if current.status_code == 200 else None
    latest_url = put(latest, "Update latest redacted Streamlit startup failure log", existing_sha)
    return latest_url, f"https://github.com/{owner_repo}/tree/main/reports/streamlit_runtime_logs/archive"


try:
    from api_football import APIFootballClient, APIFootballError
    from api_ninjas import APINinjasClient, APINinjasError
    from highlightly import HighlightlyClient, HighlightlyError
    from sportmonks import SportmonksClient, SportmonksError
    from data_layer2 import collect_team_profile
    from sportmonks_layer2 import collect_sportmonks_team_profile, collect_repository_team_profiles, load_repository_season_snapshot, diagnose_upcoming_match_fixture, find_exact_match_fixture, extract_sportmonks_match_details
    from sportmonks_candidate_verification import (
        apply_verified_result_candidates_to_profiles,
        verify_highlightly_candidate,
        resolve_candidate_team_id,
        fixtures_for_utc_date,
    )
    from provider_core import normalize_team_name
    from engine import predict_match, build_prediction_feature_snapshot, build_prediction_component_readiness, WEIGHTS, most_likely_outcome
    from tvd import run_tvd
    from openfooty_client import OpenFootyTriggerClient, catalogue_status_message
    from openfooty_readiness import assess_openfooty_readiness
    from openfooty_prediction_gate import assess_openfooty_prediction_action
    from openfooty_evidence_snapshot import build_openfooty_evidence_snapshot
    from openfooty_freshness_policy import load_openfooty_freshness_limits
    from temporary_fixture_store import search_temporary_upcoming_fixtures
    from provider_config import provider_readiness
    from free_fixture_adapters import BzzoiroAdapter
    from free_fixture_observation_pipeline import (
        collect_openligadb_observations,
        collect_openfootball_observations,
        collect_openmatchday_observations,
        collect_livescore_observations,
        collect_bzzoiro_observations,
    )
    from provider_entity_crosswalk import save_explicit_provider_entity_links
    from free_fixture_result_sync import sync_free_source_results
    from free_fixture_canonical_promotion import review_and_promote_free_fixture_observations
    from livescore_football import LiveScoreFootballClient, LiveScoreFootballError
    from livescore_layer2 import (
        apply_livescore_verified_result_fallback_to_profiles,
        collect_livescore_verified_result_fallback,
    )
    from competition_crosswalk import build_competition_crosswalk
    from competition_registry import build_discovered_competition_registry
    from league_coverage import build_league_coverage_dashboard
    from historical_coverage import (
        build_historical_coverage_validation,
        load_archived_performance_reports,
    )
    from provider_health import assess_api_football_status, assess_livescore_metadata
    from provider_corroboration import collect_recent_result_corroboration
    from source_reliability import build_source_reliability_report, build_rolling_source_reliability_report
    from conflict_audit import build_conflict_resolution_audit
    from highlightly_match_enrichment import (
        apply_highlightly_lineups_fallback,
        apply_highlightly_statistics_fallback,
        collect_highlightly_match_enrichment,
    )
    from highlightly_player_enrichment import collect_highlightly_player_enrichment
    from prediction_evaluation import (
        build_availability_snapshot, build_prediction_record,
        evaluate_prediction_ledger, evaluate_tipmaster_benchmark,
        merge_prediction_records,
    )
    from prediction_storage import load_prediction_ledger, save_prediction_records
    from tipmaster_benchmark import fetch_tipmaster_consensus, TipMasterError
    from tipmaster_storage import (
        load_tipmaster_benchmark_records, save_tipmaster_benchmark_records,
    )
    from prediction_results import verified_final_score, group_completed_fixture_candidates, automatic_result_check_due
    from prediction_readiness import build_prediction_readiness
    from standard_prediction_gate import assess_standard_prediction_action
    from engine_prediction_readiness_gate import load_engine_competition_readiness
    from prediction_input_quality import build_prediction_input_quality_report
    from player_availability import (
        assess_player_availability,
        build_sportmonks_availability_evidence,
        build_squad_fetch_diagnostics,
    )
    from statistics_coverage import build_statistics_coverage, build_counter_attack_source_diagnostics
    from system_diagnostics import build_system_diagnostics
    from openscores import OpenScoresClient, OpenScoresError
    from provider_data_storage import (
        check_provider_storage_connection,
        verify_provider_storage_round_trip,
        build_provider_cache_key,
        load_provider_snapshot,
        save_provider_snapshot,
        save_provider_snapshot_and_record_run,
        record_provider_collection_run,
        save_provider_reliability_snapshot,
        load_provider_reliability_history,
        save_conflict_resolution_audit,
        load_conflict_resolution_audit,
        save_discovered_competition_registry,
        load_competition_registry,
    )
    from football_repository import (
        ensure_football_repository, repository_table_counts, import_sportmonks_season,
        get_repository_leagues, get_repository_seasons, get_repository_teams,
        get_repository_fixtures,
        get_repository_team_history, diagnose_repository_fixture_history,
        audit_all_repository_team_histories, audit_repository_fixture_statistics,
        diagnose_fixture_statistics_coverage,
    )
except Exception:
    safe_trace = _redact_runtime_trace(traceback.format_exc())
    st.set_page_config(page_title="Football Prediction Lab — Startup error", page_icon="⚠️", layout="wide")
    st.error("The application could not load. A redacted startup traceback is shown below.")
    st.code(safe_trace)
    try:
        latest_log_url, archive_logs_url = _upload_startup_failure(safe_trace)
        st.success("The redacted startup log was uploaded to GitHub.")
        st.markdown(f"[Open latest runtime log]({latest_log_url})")
        st.markdown(f"[Browse archived runtime logs]({archive_logs_url})")
    except Exception as upload_error:
        st.warning(f"Automatic GitHub log upload failed: {upload_error}")
    st.stop()

# Streamlit records uncaught script exceptions through its logger. Forward only
# error-level exception records; the traceback is redacted before leaving the app.
class _GitHubRuntimeLogHandler(logging.Handler):
    def emit(self, record):
        if record.levelno < logging.ERROR:
            return
        if not (record.exc_info or "scriptrunner" in record.name.lower()):
            return
        try:
            details = f"Logger: {record.name}\nMessage: {record.getMessage()}\n"
            if record.exc_info:
                details += "".join(traceback.format_exception(*record.exc_info))
            safe_details = _redact_runtime_trace(details)
            _upload_startup_failure(safe_details, "streamlit_runtime_exception")
        except Exception as upload_error:
            try:
                st.session_state["github_runtime_log_upload_error"] = str(upload_error)
            except Exception:
                pass


_runtime_logger = logging.getLogger("streamlit")
if not any(getattr(handler, "_football_github_runtime_handler", False) for handler in _runtime_logger.handlers):
    _runtime_handler = _GitHubRuntimeLogHandler()
    _runtime_handler._football_github_runtime_handler = True
    _runtime_logger.addHandler(_runtime_handler)

st.set_page_config(page_title="Football Prediction Lab", page_icon="⚽", layout="wide")
st.title("⚽ Football Prediction Lab")
st.caption("Deployment build: startup-import compatibility 2026-11-11")
if "github_runtime_log_upload_error" in st.session_state:
    st.warning(
        "Automatic GitHub runtime-log upload failed: "
        + str(st.session_state.pop("github_runtime_log_upload_error"))
    )
st.caption("OpenFooty-Data-Engine is the sole football-data provider. The app consumes validated engine snapshots and fails closed when evidence is incomplete.")

# OpenFooty-Data-Engine is the sole football-data provider for this app.
# Keep the legacy provider-specific runtime path unreachable.
openfooty_main_picker_mode = True

with st.expander("OpenFooty canonical fixture picker — v2 read-only", expanded=True):
    st.caption(
        "Uses the engine's versioned v2 selection catalogue. Only fixtures with reviewed "
        "canonical identity, schedule confirmation, exact kickoff, valid provenance and "
        "freshness are selectable. No provider fallback or prediction execution occurs here."
    )
    try:
        openfooty_token = st.secrets.get("OPENFOOTY_GITHUB_TOKEN", "")
    except Exception:
        openfooty_token = ""
    if not openfooty_token:
        st.info(
            "Add OPENFOOTY_GITHUB_TOKEN to Streamlit Secrets to enable the read-only "
            "OpenFooty v2 fixture picker."
        )
    else:
        of_search_term = st.text_input(
            "Search by home or away team", key="openfooty_catalogue_search_term"
        )
        of_window_days = st.selectbox(
            "Source-calendar date horizon", [3, 7, 14], index=1,
            key="openfooty_catalogue_window_days",
        )
        if st.button("Refresh OpenFooty v2 fixtures", key="openfooty_catalogue_search_button"):
            of_client = None
            try:
                st.session_state["openfooty_unmatched_candidate_pages"] = []
                st.session_state.pop("openfooty_unmatched_candidate_error", None)
                st.session_state.pop("openfooty_unmatched_candidate_result", None)
                of_client = OpenFootyTriggerClient(openfooty_token, max_wait_seconds=180)
                of_request_id = f"catalogue-{time.time_ns()}"
                st.session_state["openfooty_catalogue_result"] = of_client.search_fixtures(
                    request_id=of_request_id,
                    search_term=of_search_term,
                    window_days=int(of_window_days),
                )
                st.session_state["openfooty_unmatched_candidate_pages"] = []
                st.session_state.pop("openfooty_unmatched_candidate_error", None)
                st.session_state.pop("openfooty_unmatched_candidate_result", None)
                try:
                    unmatched_result = of_client.search_unmatched_candidates(
                        request_id=of_request_id,
                        search_term=of_search_term,
                        window_days=int(of_window_days),
                    )
                    st.session_state["openfooty_unmatched_candidate_result"] = unmatched_result
                    st.session_state["openfooty_unmatched_candidate_pages"] = [unmatched_result]
                except Exception as unmatched_error:
                    st.session_state["openfooty_unmatched_candidate_error"] = (
                        f"{type(unmatched_error).__name__}: {unmatched_error}"
                    )
                st.session_state.pop("openfooty_catalogue_selected_fixture", None)
                st.session_state.pop("openfooty_fixture_data_result", None)
            except Exception as of_error:
                st.error(
                    "OpenFooty v2 catalogue search failed: "
                    f"{type(of_error).__name__}: {of_error}"
                )
            finally:
                if of_client:
                    of_client.close()

        of_catalogue_result = st.session_state.get("openfooty_catalogue_result")
        if isinstance(of_catalogue_result, dict):
            of_catalogue = of_catalogue_result.get("catalogue_response", {})
            of_selection_catalogue = of_catalogue_result.get("selection_catalogue_v2", {})
            of_rows = of_selection_catalogue.get("fixtures", [])
            of_ready_rows = [row for row in of_rows if row.get("selection_ready") is True]
            of_diagnostics = of_selection_catalogue.get("diagnostics", {})
            try:
                from openfooty_competition_readiness import (
                    summarize_openfooty_competition_readiness,
                )

                of_scope_readiness = summarize_openfooty_competition_readiness(
                    of_selection_catalogue,
                    expected_request_id=str(of_selection_catalogue.get("request_id") or ""),
                )
                st.subheader("Competition-season readiness")
                if of_scope_readiness["competition_seasons"]:
                    st.dataframe(
                        pd.DataFrame([
                            {
                                "Canonical competition ID": row["competition_id"],
                                "Canonical season ID": row["season_id"],
                                "Candidates": row["candidate_fixture_count"],
                                "Selectable": row["selection_ready_fixture_count"],
                                "Blocked": row["blocked_fixture_count"],
                                "Status": row["status"],
                                "Blockers": "; ".join(row["blockers"]),
                            }
                            for row in of_scope_readiness["competition_seasons"]
                        ]),
                        use_container_width=True,
                        hide_index=True,
                    )
                else:
                    st.info("The engine returned no fixture candidates for a competition-season scope.")
                st.caption(
                    "This is fixture-selection readiness only. The app still marks every "
                    "competition as not prediction-ready because the v2 catalogue does not "
                    "supply the approved model-component score vector."
                )
                st.json(of_scope_readiness["summary"])
            except Exception as scope_error:
                st.error(
                    "OpenFooty competition readiness summary failed closed: "
                    f"{type(scope_error).__name__}: {scope_error}"
                )
            st.caption(
                f"V2 catalogue: {of_selection_catalogue.get('response_status', 'unavailable')} · "
                f"{len(of_rows)} candidate(s) · {len(of_ready_rows)} selectable"
            )
            of_snapshot = of_catalogue.get("diagnostics", {}).get("source_snapshot", {})
            of_snapshot_age = of_snapshot.get("age_hours")
            of_snapshot_age_label = (
                f"{of_snapshot_age:.1f}h old"
                if isinstance(of_snapshot_age, (int, float)) else "age unavailable"
            )
            st.caption(
                "Canonical engine snapshot: "
                f"{of_snapshot.get('status', 'unknown')} · "
                f"run {of_snapshot.get('collection_run_id') or 'unavailable'} · "
                f"artifact {of_snapshot.get('artifact_name') or 'unavailable'} · "
                f"{of_snapshot_age_label}"
            )
            if of_rows:
                st.dataframe(pd.DataFrame([
                    {
                        "Source date": row.get("source_calendar_date"),
                        "Home": row.get("home_team_name"),
                        "Away": row.get("away_team_name"),
                        "Kickoff UTC": row.get("kickoff", {}).get("kickoff_at_utc"),
                        "Canonical fixture UUID": row.get("canonical_identity", {}).get("fixture_id"),
                        "Identity": row.get("canonical_identity", {}).get("status"),
                        "Schedule": row.get("lifecycle", {}).get("confirmation_status"),
                        "Freshness": row.get("freshness", {}).get("status"),
                        "Selectable": row.get("selection_ready"),
                        "Blockers": "; ".join(row.get("blockers", [])),
                    }
                    for row in of_rows
                ]), use_container_width=True, hide_index=True)
            if of_ready_rows:
                of_options = {
                    (
                        f"{row.get('home_team_name')} vs {row.get('away_team_name')} · "
                        f"{row.get('source_calendar_date')} · "
                        f"{row.get('canonical_identity', {}).get('fixture_id')}"
                    ): row
                    for row in of_ready_rows
                }
                of_selected_label = st.selectbox(
                    "Select a reviewed OpenFooty fixture",
                    list(of_options),
                    key="openfooty_catalogue_selected_fixture",
                )
                of_selected_row = of_options[of_selected_label]
                if st.button(
                    "Inspect selected fixture's v2 evidence",
                    key="openfooty_catalogue_inspect_button",
                ):
                    of_client = None
                    try:
                        of_client = OpenFootyTriggerClient(openfooty_token, max_wait_seconds=180)
                        of_request = {
                            "request_id": f"fixture-{time.time_ns()}",
                            "competition_id": of_selected_row["competition_id"],
                            "season_id": of_selected_row["season_id"],
                            "home_team": of_selected_row["home_team_name"],
                            "away_team": of_selected_row["away_team_name"],
                            "kickoff_date": of_selected_row["source_calendar_date"],
                        }
                        st.session_state["openfooty_fixture_data_result"] = (
                            of_client.request_fixture_data(of_request)
                        )
                    except Exception as of_error:
                        st.error(
                            "OpenFooty v2 fixture inspection failed: "
                            f"{type(of_error).__name__}: {of_error}"
                        )
                    finally:
                        if of_client:
                            of_client.close()
            else:
                if of_selection_catalogue.get("response_status") == "ERROR":
                    st.error(str((of_selection_catalogue.get("error") or {}).get("message", "V2 catalogue unavailable.")))
                elif of_rows:
                    st.warning(
                        "No fixture currently passes the v2 selection gate. "
                        "Candidates remain visible for diagnostics but cannot be selected."
                    )
                else:
                    st.info("No source fixture candidates matched this search window.")
                if of_diagnostics.get("missing_evidence_registries"):
                    st.caption(
                        "Missing reviewed registries: "
                        + ", ".join(of_diagnostics["missing_evidence_registries"])
                    )
            for of_warning in of_diagnostics.get("warnings", []):
                st.caption(f"V2 catalogue note: {of_warning}")

        st.subheader("Unmatched-candidate diagnostics — read-only")
        st.caption(
            "Separate request-correlated report from the retained offline review packet. "
            "Names are display labels only. These records never enter the fixture picker, "
            "prediction inputs or ledger. Coverage is limited to the retained review packet, "
            "not the complete live fixture catalogue."
        )
        unmatched_error = st.session_state.get("openfooty_unmatched_candidate_error")
        unmatched_result = st.session_state.get("openfooty_unmatched_candidate_result")
        if unmatched_error:
            st.warning(
                "Unmatched-candidate diagnostics are unavailable; this is not a zero-candidate result. "
                + str(unmatched_error)
            )
        elif isinstance(unmatched_result, dict):
            unmatched_pages = st.session_state.get("openfooty_unmatched_candidate_pages", [])
            unmatched_report = unmatched_result.get("report", {})
            unmatched_summary = unmatched_report.get("summary", {})
            unmatched_pagination = unmatched_report.get("pagination", {})
            unmatched_source = unmatched_report.get("retained_source_artifact", {})
            st.caption(
                f"Request {unmatched_report.get('request_id')} · "
                f"{unmatched_report.get('source_calendar_window', {}).get('start_date')} to "
                f"{unmatched_report.get('source_calendar_window', {}).get('end_date')} · "
                f"retained review run {unmatched_source.get('run_id')} · "
                f"artifact {unmatched_source.get('artifact_id')}"
            )
            st.metric("Unmatched candidates in retained review packet", unmatched_summary.get("total_unmatched", 0))
            st.caption(
                f"Page {unmatched_pagination.get('offset', 0) + 1 if unmatched_pagination.get('returned_count', 0) else 0} "
                f"returned {unmatched_pagination.get('returned_count', 0)} of "
                f"{unmatched_pagination.get('total_count', 0)} · "
                f"{'complete' if unmatched_pagination.get('complete') else 'more pages available'} · "
                f"payload SHA-256 {unmatched_report.get('payload_sha256', 'unavailable')}"
            )
            search_folded = of_search_term.strip().casefold()
            for page_index, page_result in enumerate(unmatched_pages):
                page_report = page_result.get("report", {})
                page_candidates = page_report.get("candidates", [])
                if search_folded:
                    page_candidates = [
                        candidate for candidate in page_candidates
                        if search_folded in " ".join(str(value or "") for value in
                            candidate.get("display_labels", {}).values()).casefold()
                    ]
                if page_candidates:
                    st.dataframe(pd.DataFrame([
                        {
                            "Candidate": candidate.get("candidate_key"),
                            "Home (label)": candidate.get("display_labels", {}).get("home"),
                            "Away (label)": candidate.get("display_labels", {}).get("away"),
                            "Source": candidate.get("source_namespace"),
                            "Source fixture ID": candidate.get("source_native_fixture_id"),
                            "Competition ID": candidate.get("source_competition_id"),
                            "Season ID": candidate.get("source_season_id"),
                            "Disposition": candidate.get("primary_disposition"),
                            "Review": candidate.get("review_status"),
                            "Blockers": "; ".join(candidate.get("blocker_codes", [])),
                            "Evidence": "; ".join(candidate.get("source_evidence_refs", [])),
                        }
                        for candidate in page_candidates
                    ]), use_container_width=True, hide_index=True)
                elif page_report.get("candidates") and search_folded:
                    st.info("No candidate display labels on this page match the current team search.")
            if unmatched_pagination.get("complete") is False and unmatched_pagination.get("next_cursor"):
                if st.button("Load next unmatched-candidate page", key="openfooty_unmatched_next_page"):
                    next_client = None
                    try:
                        next_client = OpenFootyTriggerClient(openfooty_token, max_wait_seconds=180)
                        next_result = next_client.search_unmatched_candidates(
                            request_id=unmatched_report["request_id"],
                            search_term=of_search_term,
                            window_days=int(unmatched_report["source_calendar_window"]["window_days"]),
                            calendar_window=unmatched_report["source_calendar_window"],
                            scope=unmatched_report["scope"],
                            cursor=unmatched_pagination["next_cursor"],
                            source_artifact_id=str(
                                unmatched_report["retained_source_artifact"]["artifact_id"]
                            ),
                        )
                        st.session_state["openfooty_unmatched_candidate_pages"] = [
                            *unmatched_pages, next_result
                        ]
                        st.session_state["openfooty_unmatched_candidate_result"] = next_result
                    except Exception as next_error:
                        st.error(
                            "The next diagnostic page could not be loaded: "
                            f"{type(next_error).__name__}: {next_error}"
                        )
                    finally:
                        if next_client:
                            next_client.close()
        else:
            st.info("Refresh OpenFooty v2 fixtures to request the separate unmatched-candidate report.")

        of_data_result = st.session_state.get("openfooty_fixture_data_result")
        if isinstance(of_data_result, dict):
            of_data = of_data_result.get("data_response", {})
            of_preflight = of_data_result.get("preflight_response", {})
            of_fixture = of_data.get("fixture") if isinstance(of_data, dict) else None
            of_identity = of_fixture.get("canonical_identity", {}) if isinstance(of_fixture, dict) else {}
            st.subheader("Selected fixture v2 evidence")
            st.write(f"Response status: **{of_data.get('response_status', 'unknown')}**")
            st.write(
                f"Canonical fixture: {of_identity.get('fixture_id') or 'unresolved'} · "
                f"selection ready: {of_data.get('fixture_readiness', {}).get('selection_ready', False)}"
            )
            try:
                from openfooty_identity_bridge import assess_openfooty_app_identity_bridge
                bridge_path = Path(__file__).resolve().parent / "data" / "openfooty_app_team_identity_bridge.v1.json"
                bridge_registry = json.loads(bridge_path.read_text(encoding="utf-8"))
                bridge_result = assess_openfooty_app_identity_bridge(
                    of_data,
                    expected_request_id=of_preflight.get("request_id", ""),
                    registry=bridge_registry,
                )
                st.write("App team identity bridge")
                st.json(bridge_result)
            except Exception as bridge_error:
                st.error(
                    "App identity bridge assessment failed closed: "
                    f"{type(bridge_error).__name__}: {bridge_error}"
                )
            try:
                from openfooty_v2_compatibility import (
                    adapt_openfooty_v2_response_to_model_profiles,
                )

                of_adapted = adapt_openfooty_v2_response_to_model_profiles(
                    of_data,
                    expected_request_id=of_preflight.get("request_id", ""),
                )
                of_home_away = of_adapted.get("home_away_evidence")
                st.subheader("Home/away performance evidence")
                if of_home_away is None:
                    st.info(
                        "Home/away evidence is not available for this fixture. "
                        "Reviewed canonical identities and usable history are required."
                    )
                    of_missing = of_data.get("diagnostics", {}).get("missing_fields", [])
                    if of_missing:
                        st.caption("Missing evidence: " + "; ".join(of_missing))
                else:
                    st.caption(
                        f"Evidence status: {of_home_away['status']} · "
                        "descriptive venue splits only"
                    )
                    of_summary_rows = []
                    for of_side, of_label in (("home", "Home team"), ("away", "Away team")):
                        of_team = of_home_away[of_side]
                        of_home_venue = of_team["home_venue"]
                        of_away_venue = of_team["away_venue"]
                        of_summary_rows.append({
                            "Team": of_label,
                            "History": f"{of_team['history_match_count']}/10",
                            "At home": of_home_venue["match_count"],
                            "Home points": of_home_venue["points"],
                            "Home points rate": (
                                f"{of_home_venue['points_rate']:.1%}"
                                if of_home_venue["points_rate"] is not None else "—"
                            ),
                            "Away": of_away_venue["match_count"],
                            "Away points": of_away_venue["points"],
                            "Away points rate": (
                                f"{of_away_venue['points_rate']:.1%}"
                                if of_away_venue["points_rate"] is not None else "—"
                            ),
                        })
                    st.dataframe(
                        pd.DataFrame(of_summary_rows),
                        use_container_width=True,
                        hide_index=True,
                    )
                    st.caption(
                        "No home/away model score or probability is calculated. "
                        "Incomplete histories and empty venue samples remain explicit."
                    )
                    with st.expander("Inspect home/away match evidence and provenance"):
                        st.json({
                            "home_team": of_home_away["home"]["matches"],
                            "away_team": of_home_away["away"]["matches"],
                        })
            except Exception as evidence_error:
                st.error(
                    "Home/away evidence validation failed closed: "
                    f"{type(evidence_error).__name__}: {evidence_error}"
                )
            try:
                of_gate = assess_openfooty_prediction_action(
                    fixture_provider="openfooty",
                    selected_fixture_id=identity_id if (identity_id := of_identity.get("fixture_id")) else None,
                    data_result=of_data_result,
                    freshness_limits_hours=load_openfooty_freshness_limits(os.environ, st.secrets),
                    now_utc=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                )
                st.subheader("Prediction action gate")
                st.json(of_gate)
                st.warning(
                    "Standard prediction remains disabled. The v2 contract does not supply "
                    "the approved seven-component model evidence, and the app identity bridge "
                    "must resolve both teams before a future pipeline cutover."
                )
            except Exception as gate_error:
                st.error(
                    "Prediction action gate failed closed: "
                    f"{type(gate_error).__name__}: {gate_error}"
                )
            st.info(
                "This OpenFooty picker is read-only. It does not invoke another provider, "
                "populate model inputs, create a prediction, or write to the ledger."
            )
if openfooty_main_picker_mode:
    st.info(
        "OpenFooty v2 main-picker mode is active. The legacy provider-specific "
        "fixture picker, provider collection, model execution and ledger path are "
        "not run in this mode. Missing identity/readiness evidence remains a hard stop."
    )
    st.stop()

report_download_slot = st.empty()
report_download_slot.info("Collect data and predict to generate the system report. Its download shortcut will appear here.")
st.session_state.setdefault("prediction_ledger", [])

try:
    DATABASE_URL = st.secrets.get("DATABASE_URL", "")
    PROVIDER_DATABASE_URL = st.secrets.get("PROVIDER_DATABASE_URL", "")
except Exception:
    DATABASE_URL = ""
    PROVIDER_DATABASE_URL = ""

def _ledger_signature(records):
    return json.dumps(records, sort_keys=True, ensure_ascii=False, default=str)

def _upload_report_to_github(report_name, report, latest_path=None):
    """Archive a generated report and maintain a latest copy in GitHub."""
    token = st.secrets.get("GITHUB_REPORT_TOKEN", "")
    if not token:
        raise RuntimeError("GITHUB_REPORT_TOKEN is not configured in Streamlit Secrets.")

    owner_repo = "OpenFooty-Data-Engine/football-prediction-app"
    safe_name = "".join(
        character.lower() if character.isalnum() else "_"
        for character in str(report_name)
    ).strip("_")
    if not safe_name:
        raise ValueError("A report name is required.")

    generated_at = datetime.now(timezone.utc)
    report_payload = dict(report) if isinstance(report, dict) else {"data": report}
    report_payload.setdefault("generated_at_utc", generated_at.isoformat())
    report_payload.setdefault("report_name", safe_name)
    serialized = json.dumps(
        report_payload, ensure_ascii=False, indent=2, default=str
    ).encode("utf-8")
    content_hash = hashlib.sha256(serialized).hexdigest()
    archive_path = (
        f"reports/{safe_name}/archive/"
        f"{generated_at.strftime('%Y%m%dT%H%M%S%fZ')}.json"
    )
    latest_path = latest_path or f"reports/{safe_name}/latest.json"

    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    def _put_file(path, message, existing_sha=None):
        api_url = f"https://api.github.com/repos/{owner_repo}/contents/{path}"
        content = base64.b64encode(serialized).decode("ascii")
        current_sha = existing_sha
        for attempt in range(3):
            payload = {"message": message, "content": content}
            if current_sha:
                payload["sha"] = current_sha
            saved = requests.put(api_url, headers=headers, json=payload, timeout=30)
            if saved.status_code in (200, 201):
                result = saved.json()
                return {
                    "path": path,
                    "html_url": result.get("content", {}).get("html_url"),
                    "commit_sha": result.get("commit", {}).get("sha"),
                }
            if saved.status_code == 409 and attempt < 2:
                # Another report may have advanced the same branch between
                # our GET and PUT. Refresh this path's blob SHA and retry.
                current = requests.get(api_url, headers=headers, timeout=20)
                if current.status_code not in (200, 404):
                    raise RuntimeError(
                        f"GitHub report conflict refresh failed for {path} (HTTP {current.status_code})."
                    )
                current_sha = current.json().get("sha") if current.status_code == 200 else None
                time.sleep(0.25 * (attempt + 1))
                continue
            raise RuntimeError(
                f"GitHub report upload failed for {path} (HTTP {saved.status_code})."
            )

    # The timestamped archive is immutable; the latest copy is replaced on each run.
    archived = _put_file(archive_path, f"Archive {safe_name} report")
    latest_url = f"https://api.github.com/repos/{owner_repo}/contents/{latest_path}"
    current = requests.get(latest_url, headers=headers, timeout=20)
    if current.status_code not in (200, 404):
        raise RuntimeError(
            f"GitHub report lookup failed for {latest_path} (HTTP {current.status_code})."
        )
    latest_sha = current.json().get("sha") if current.status_code == 200 else None
    latest = _put_file(
        latest_path,
        f"Update latest {safe_name} report",
        existing_sha=latest_sha,
    )
    return {
        "archive_path": archived["path"],
        "archive_url": archived["html_url"],
        "latest_path": latest["path"],
        "latest_url": latest["html_url"],
        "content_sha256": content_hash,
    }


def _upload_fixture_diagnostic_to_github(report):
    """Keep the existing fixture-diagnostic path while archiving each run."""
    return _upload_report_to_github(
        "fixture_history",
        report,
        latest_path="reports/fixture_history_diagnostics/latest.json",
    )


def _upload_report_once(report_name, report):
    """Avoid creating duplicate archive commits during ordinary Streamlit reruns."""
    payload = dict(report) if isinstance(report, dict) else {"data": report}
    fingerprint = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    ).hexdigest()
    uploaded = st.session_state.setdefault("_github_report_fingerprints", {})
    if uploaded.get(report_name) == fingerprint:
        return None
    result = _upload_report_to_github(report_name, payload)
    uploaded[report_name] = fingerprint
    return result


def _upload_reports_once_parallel(report_items):
    """Upload independent reports concurrently while preserving rerun deduplication."""
    uploaded = st.session_state.setdefault("_github_report_fingerprints", {})
    pending = {}
    results = {}
    for report_name, report_payload in report_items.items():
        payload = dict(report_payload) if isinstance(report_payload, dict) else {"data": report_payload}
        fingerprint = hashlib.sha256(
            json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
        ).hexdigest()
        if uploaded.get(report_name) == fingerprint:
            results[report_name] = None
        else:
            pending[report_name] = (payload, fingerprint)

    if not pending:
        return results

    # GitHub's Contents API creates commits on the same branch ref. Uploading
    # separate reports concurrently can race those commits and produce HTTP 409
    # conflicts, so keep these small report writes sequential.
    for name, (payload, fingerprint) in pending.items():
        try:
            results[name] = _upload_report_to_github(name, payload)
            uploaded[name] = fingerprint
        except Exception as exc:
            results[name] = exc
    return results


def _load_database_ledger():
    if not DATABASE_URL:
        st.session_state["_ledger_db_status"] = "not_configured"
        st.session_state["_ledger_db_message"] = "Add DATABASE_URL in Streamlit Secrets to enable permanent storage."
        st.session_state["_ledger_db_loaded"] = True
        return
    try:
        database_records = load_prediction_ledger(DATABASE_URL)
        prediction_row["prediction_readiness"] = component_readiness
        prediction_row["readiness_policy_version"] = component_readiness["policy_version"]
        st.session_state["prediction_ledger"] = merge_prediction_records(
            database_records, st.session_state["prediction_ledger"]
        )
        st.session_state["_ledger_db_status"] = "connected"
        st.session_state["_ledger_db_message"] = f"Neon connected • {len(database_records)} saved prediction(s) loaded."
        st.session_state["_ledger_db_last_saved"] = _ledger_signature(st.session_state["prediction_ledger"])
    except Exception:
        st.session_state["_ledger_db_status"] = "error"
        st.session_state["_ledger_db_message"] = "Neon connection failed. Check DATABASE_URL in Streamlit Secrets, then retry."
    st.session_state["_ledger_db_loaded"] = True

def _persist_database_ledger():
    if not DATABASE_URL:
        return
    signature = _ledger_signature(st.session_state["prediction_ledger"])
    if signature == st.session_state.get("_ledger_db_last_saved"):
        return
    try:
        count = save_prediction_records(DATABASE_URL, st.session_state["prediction_ledger"])
        st.session_state["_ledger_db_status"] = "connected"
        st.session_state["_ledger_db_message"] = f"Neon connected • {count} saved prediction(s)."
        st.session_state["_ledger_db_last_saved"] = signature
    except Exception:
        st.session_state["_ledger_db_status"] = "error"
        st.session_state["_ledger_db_message"] = "Could not save to Neon. Your current browser-session data is still available; check DATABASE_URL."

def _load_tipmaster_benchmark():
    if st.session_state.get("_tipmaster_loaded"):
        return
    st.session_state["tipmaster_benchmark_records"] = []
    if DATABASE_URL:
        try:
            st.session_state["tipmaster_benchmark_records"] = load_tipmaster_benchmark_records(DATABASE_URL)
            st.session_state["_tipmaster_storage_status"] = "connected"
        except Exception as exc:
            st.session_state["_tipmaster_storage_status"] = f"storage_error:{type(exc).__name__}"
    else:
        st.session_state["_tipmaster_storage_status"] = "not_configured"
    st.session_state["_tipmaster_loaded"] = True


def _refresh_tipmaster_benchmark(force=False):
    _load_tipmaster_benchmark()
    now = datetime.now(timezone.utc)
    last_attempt = st.session_state.get("_tipmaster_last_attempt")
    if not force and last_attempt:
        try:
            previous = datetime.fromisoformat(str(last_attempt).replace("Z", "+00:00"))
            if (now - previous).total_seconds() < 900:
                return
        except ValueError:
            pass
    st.session_state["_tipmaster_last_attempt"] = now.isoformat()
    try:
        response = fetch_tipmaster_consensus()
        incoming = response.get("matches", [])
        if DATABASE_URL and incoming:
            save_tipmaster_benchmark_records(DATABASE_URL, incoming)
            # Reload the persisted source-of-record after the idempotent upsert.
            incoming = load_tipmaster_benchmark_records(DATABASE_URL)
            st.session_state["_tipmaster_storage_status"] = "connected"
        merged = {
            str(item.get("source_match_id")): item
            for item in st.session_state.get("tipmaster_benchmark_records", [])
            if item.get("source_match_id")
        }
        for item in incoming:
            key = str(item.get("source_match_id") or "")
            if key:
                merged[key] = item
        st.session_state["tipmaster_benchmark_records"] = list(merged.values())
        st.session_state["_tipmaster_last_success"] = now.isoformat()
        st.session_state["_tipmaster_refresh_counts"] = response.get("counts", {})
        st.session_state["_tipmaster_fetch_status"] = "success"
    except Exception as exc:
        st.session_state["_tipmaster_fetch_status"] = f"error:{type(exc).__name__}"


def _sync_completed_sportmonks_results():
    """Fetch each completed fixture once and apply its verified score to blank ledger rows."""
    now = datetime.now(timezone.utc)
    updated = 0
    checked = 0
    skipped = 0
    errors = 0
    records = st.session_state["prediction_ledger"]
    free_source_report = {"status": "skipped", "records_updated": 0, "errors": []}
    free_source_updated = []
    try:
        free_source_report, free_source_updated = sync_free_source_results(
            records,
            provider_database_url=PROVIDER_DATABASE_URL,
            now=now,
            limit=10,
            bzzoiro_token=st.secrets.get("BZZOIRO_API_TOKEN", ""),
            highlightly_non_betting_confirmed=True,
            open_matchday_noncommercial_confirmed=True,
        )
        updated += len(free_source_updated)
        checked += int(free_source_report.get("fixtures_checked") or 0)
        skipped += int(free_source_report.get("fixtures_without_verified_score") or 0)
        errors += len(free_source_report.get("errors") or [])
    except Exception:
        errors += 1

    # Repeated predictions for one Sportmonks fixture share a single provider lookup.
    # The helper includes only linked Sportmonks records with a passed kickoff
    # and blank actual-score fields; manual scores are never overwritten.
    fixture_groups = group_completed_fixture_candidates(records, now)
    candidates = fixture_groups[:10]

    if candidates:
        with SportmonksClient() as client:
            for group in candidates:
                representative = group[0]
                try:
                    fixture = get_sm_fixture_detail(
                        representative["fixture_id"],
                        "participants;scores;state;league;season",
                        ttl_seconds=300,
                    )
                    checked += 1
                    if not isinstance(fixture, dict):
                        skipped += 1
                        continue
                    fixture_updated = 0
                    for row in group:
                        score = verified_final_score(row, fixture)
                        if score is None:
                            continue
                        home_goals, away_goals = score
                        row["actual_home_goals"] = home_goals
                        row["actual_away_goals"] = away_goals
                        row["actual_result"] = (
                            "home" if home_goals > away_goals
                            else "away" if home_goals < away_goals
                            else "draw"
                        )
                        row["actual_result_provider"] = "sportmonks"
                        row["actual_result_fixture_id"] = str(fixture.get("id"))
                        row["actual_result_verified_at"] = datetime.now(timezone.utc).isoformat()
                        row["actual_result_verification"] = "exact_fixture_team_competition_season_and_score"
                        updated += 1
                        fixture_updated += 1
                    if not fixture_updated:
                        skipped += 1
                except SportmonksError:
                    errors += 1
                except Exception:
                    errors += 1

    if updated:
        _persist_database_ledger()
    return {
        "eligible_checked": checked,
        "updated": updated,
        "not_verified_or_not_finished": skipped,
        "errors": errors,
        "limit_reached": (
            len(fixture_groups) > 10
            or bool(free_source_report.get("limit_reached"))
        ),
        "free_source_status": free_source_report.get("status"),
    }

@st.fragment(run_every="15m")
def _automatic_result_collection(enabled):
    """Refresh verified results periodically while this Streamlit session is open."""
    if not enabled:
        st.caption("Automatic result checks are paused. The manual check remains available.")
        return

    now = datetime.now(timezone.utc)
    last_checked = st.session_state.get("_automatic_result_check_last_at")
    if not automatic_result_check_due(last_checked, now, interval_minutes=15):
        st.caption("Automatic result collection is active • next check within 15 minutes.")
        return

    # Set the timestamp before the request so a transient error does not cause
    # repeated API calls on every ordinary Streamlit rerun.
    st.session_state["_automatic_result_check_last_at"] = now
    try:
        with st.spinner("Automatically checking completed fixtures across verified providers..."):
            report = _sync_completed_sportmonks_results()
        st.caption(
            f"Automatic result check • {report['eligible_checked']} unique fixture(s) checked across verified providers • "
            f"{report['updated']} verified prediction result(s) saved."
        )
        if report["errors"]:
            st.warning(
                f"{report['errors']} automatic result request(s) failed. "
                "No unverified result was saved; another check will run later."
            )
        if report["limit_reached"]:
            st.info("The automatic check reached its 10-fixture safety limit; remaining fixtures will be checked later.")
        if report["updated"]:
            st.rerun()
    except SportmonksError as exc:
        st.warning(f"Automatic result check failed: {exc}")


if not st.session_state.get("_ledger_db_loaded"):
    _load_database_ledger()
_load_tipmaster_benchmark()
_refresh_tipmaster_benchmark()

@st.cache_data(ttl=3600, show_spinner=False)
def get_leagues(_client, season):
    return _client.leagues(season)

@st.cache_data(ttl=3600, show_spinner=False)
def get_teams(_client, league_id, season):
    return _client.teams(league_id, season)

@st.cache_data(ttl=1800, show_spinner=False)
def get_standings(_client, league_id, season):
    return _client.standings(league_id, season)

@st.cache_data(ttl=1800, show_spinner=False)
def get_profile(_client, team, league_id, season, standings, include_stats):
    return collect_team_profile(_client, team, league_id, season, standings, include_stats)

def _record_provider_cache_telemetry(resource_type, outcome, provider="sportmonks", **details):
    """Store bounded, credential-free provider cache events for GitHub reporting."""
    try:
        events = st.session_state.setdefault("_provider_cache_telemetry_events", [])
        event = {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "provider": str(provider),
            "resource_type": str(resource_type),
            "outcome": str(outcome),
        }
        for key in ("lookup_duration_ms", "live_fetch_duration_ms", "row_count", "archive_status", "error_type"):
            if details.get(key) is not None:
                event[key] = details[key]
        events.append(event)
        del events[:-100]
    except Exception:
        pass


def _install_optional_provider_cache(client, provider, request_method, ttl_seconds=300):
    """Cache raw optional-provider HTTP payloads in CockroachDB without changing evidence."""
    if client is None or not PROVIDER_DATABASE_URL:
        return False
    original = getattr(client, request_method, None)
    if not callable(original) or getattr(client, "_provider_cache_installed", False):
        return False

    def cached_request(*args, **kwargs):
        request_params = {"args": args, "kwargs": kwargs}
        resource_type = f"{request_method}_response"
        try:
            cache_key = build_provider_cache_key(provider, resource_type, request_params)
        except Exception:
            return original(*args, **kwargs)
        lookup_started = time.monotonic()
        try:
            snapshot = load_provider_snapshot(PROVIDER_DATABASE_URL, cache_key)
        except Exception as exc:
            _record_provider_cache_telemetry(resource_type, "cache_read_failed", provider=provider, lookup_duration_ms=round((time.monotonic() - lookup_started) * 1000), archive_status="read_failed", error_type=type(exc).__name__)
            snapshot = None
        lookup_ms = round((time.monotonic() - lookup_started) * 1000)
        if snapshot is not None:
            metadata = getattr(client, "last_metadata", None)
            if isinstance(metadata, dict):
                metadata["provider_cache"] = "hit"
            payload = snapshot.get("payload")
            _record_provider_cache_telemetry(resource_type, "cache_hit", provider=provider, lookup_duration_ms=lookup_ms, row_count=len(payload) if isinstance(payload, list) else None, archive_status="fresh_snapshot")
            return payload
        fetch_started = time.monotonic()
        try:
            payload = original(*args, **kwargs)
        except Exception as exc:
            _record_provider_cache_telemetry(resource_type, "provider_fetch_failed", provider=provider, lookup_duration_ms=lookup_ms, live_fetch_duration_ms=round((time.monotonic() - fetch_started) * 1000), archive_status="cache_miss", error_type=type(exc).__name__)
            raise
        fetch_ms = round((time.monotonic() - fetch_started) * 1000)
        try:
            save_provider_snapshot(PROVIDER_DATABASE_URL, provider=provider, resource_type=resource_type, cache_key=cache_key, request_params=request_params, payload=payload, source_ids=[], ttl_seconds=ttl_seconds)
        except Exception as exc:
            _record_provider_cache_telemetry(resource_type, "archive_write_failed", provider=provider, lookup_duration_ms=lookup_ms, live_fetch_duration_ms=fetch_ms, row_count=len(payload) if isinstance(payload, list) else None, archive_status="write_failed", error_type=type(exc).__name__)
        else:
            _record_provider_cache_telemetry(resource_type, "cache_miss_then_archived", provider=provider, lookup_duration_ms=lookup_ms, live_fetch_duration_ms=fetch_ms, row_count=len(payload) if isinstance(payload, list) else None, archive_status="saved")
        return payload

    setattr(client, request_method, cached_request)
    setattr(client, "_provider_cache_installed", True)
    return True


def _new_cached_highlightly_client():
    """Create an independent Highlightly session with the same persistent cache."""
    client = HighlightlyClient()
    _install_optional_provider_cache(
        client, "highlightly", "_get", ttl_seconds=300
    )
    return client


def _new_cached_api_ninjas_client():
    """Create an independent API Ninjas session with the same persistent cache."""
    client = APINinjasClient()
    _install_optional_provider_cache(
        client, "api_ninjas", "_request", ttl_seconds=300
    )
    return client


def _collect_sportmonks_with_archive(resource_type, request_params, fetcher, ttl_seconds):
    """Read a fresh CockroachDB snapshot or fetch and archive a Sportmonks response."""
    if not PROVIDER_DATABASE_URL:
        started = time.monotonic()
        try:
            payload = fetcher()
        except Exception as exc:
            _record_provider_cache_telemetry(resource_type, "provider_fetch_failed",
                live_fetch_duration_ms=round((time.monotonic() - started) * 1000),
                archive_status="database_not_configured", error_type=type(exc).__name__)
            raise
        _record_provider_cache_telemetry(resource_type, "database_not_configured",
            live_fetch_duration_ms=round((time.monotonic() - started) * 1000),
            row_count=len(payload) if isinstance(payload, list) else None,
            archive_status="skipped")
        return payload

    cache_key = build_provider_cache_key("sportmonks", resource_type, request_params)
    print(f"[Sportmonks] {resource_type}: starting CockroachDB snapshot lookup.", flush=True)
    read_started = time.monotonic()
    lookup_ms = None
    cache_outcome = "cache_miss"
    try:
        cached = load_provider_snapshot(PROVIDER_DATABASE_URL, cache_key)
        lookup_ms = round((time.monotonic() - read_started) * 1000)
        print(
            f"[Sportmonks] {resource_type}: snapshot lookup completed in {lookup_ms / 1000:.2f}s; "
            f"fresh_snapshot={'yes' if cached else 'no'}.", flush=True)
        if cached:
            payload = cached.get("payload")
            _record_provider_cache_telemetry(resource_type, "cache_hit",
                lookup_duration_ms=lookup_ms,
                row_count=len(payload) if isinstance(payload, list) else None,
                archive_status="served")
            print(f"[Sportmonks] {resource_type}: serving fresh CockroachDB snapshot.", flush=True)
            return payload
    except Exception as read_error:
        lookup_ms = round((time.monotonic() - read_started) * 1000)
        cache_outcome = "cache_read_failed"
        _record_provider_cache_telemetry(resource_type, cache_outcome,
            lookup_duration_ms=lookup_ms, archive_status="live_fallback",
            error_type=type(read_error).__name__)
        print(
            f"[Sportmonks] {resource_type}: CockroachDB snapshot lookup failed "
            f"({type(read_error).__name__}); falling back to live provider.", flush=True)
        if not st.session_state.get("_provider_archive_read_warning"):
            st.warning("CockroachDB snapshot lookup failed. Live Sportmonks collection will continue; check the provider archive diagnostics.")
            st.session_state["_provider_archive_read_warning"] = True

    if cache_outcome == "cache_miss":
        _record_provider_cache_telemetry(resource_type, "cache_miss",
            lookup_duration_ms=lookup_ms, archive_status="live_fetch_required")
    print(f"[Sportmonks] {resource_type}: starting live provider fetch.", flush=True)
    fetch_started = time.monotonic()
    try:
        payload = fetcher()
        fetch_ms = round((time.monotonic() - fetch_started) * 1000)
        row_count = len(payload) if isinstance(payload, list) else None
        print(
            f"[Sportmonks] {resource_type}: live provider fetch returned "
            f"{row_count if row_count is not None else 'non-list'} rows in {fetch_ms / 1000:.2f}s.",
            flush=True)
    except Exception as exc:
        _record_provider_cache_telemetry(resource_type, "provider_fetch_failed",
            lookup_duration_ms=lookup_ms,
            live_fetch_duration_ms=round((time.monotonic() - fetch_started) * 1000),
            archive_status="not_written", error_type=type(exc).__name__)
        try:
            record_provider_collection_run(PROVIDER_DATABASE_URL, provider="sportmonks",
                resource_type=resource_type, cache_key=cache_key, succeeded=False,
                error_type=type(exc).__name__, error_message=str(exc))
        except Exception:
            pass
        raise

    if isinstance(payload, list):
        source_ids = [row.get("id") for row in payload if isinstance(row, dict) and row.get("id") is not None]
    elif isinstance(payload, dict) and payload.get("id") is not None:
        source_ids = [payload.get("id")]
    else:
        source_ids = []
    try:
        save_provider_snapshot_and_record_run(
            PROVIDER_DATABASE_URL, provider="sportmonks",
            resource_type=resource_type, cache_key=cache_key,
            request_params=request_params, payload=payload,
            source_ids=source_ids, ttl_seconds=ttl_seconds,
        )
    except Exception as exc:
        _record_provider_cache_telemetry(resource_type, "archive_write_failed",
            lookup_duration_ms=lookup_ms, live_fetch_duration_ms=fetch_ms,
            row_count=row_count, archive_status="failed", error_type=type(exc).__name__)
        print(f"[Sportmonks] {resource_type}: CockroachDB snapshot archive failed ({type(exc).__name__}).", flush=True)
        try:
            record_provider_collection_run(PROVIDER_DATABASE_URL, provider="sportmonks",
                resource_type=resource_type, cache_key=cache_key, succeeded=False,
                error_type=f"ArchiveWrite:{type(exc).__name__}", error_message=str(exc))
        except Exception:
            pass
        if not st.session_state.get("_provider_archive_write_warning"):
            st.warning("Sportmonks data was collected, but CockroachDB could not archive the response. Prediction processing can continue.")
            st.session_state["_provider_archive_write_warning"] = True
    else:
        _record_provider_cache_telemetry(resource_type, "cache_miss_then_archived",
            lookup_duration_ms=lookup_ms, live_fetch_duration_ms=fetch_ms,
            row_count=row_count, archive_status="saved")
        print(f"[Sportmonks] {resource_type}: CockroachDB snapshot archived successfully.", flush=True)
    return payload


@st.cache_data(ttl=3600, show_spinner=False)
def get_sm_leagues():
    return _collect_sportmonks_with_archive(
        "leagues", {"include": "country"},
        lambda: _fetch_sm_leagues(), 3600,
    )


def _fetch_sm_leagues():
    with SportmonksClient() as sm:
        return sm.available_leagues(include="country")


@st.cache_data(ttl=3600, show_spinner=False)
def get_sm_seasons():
    return _collect_sportmonks_with_archive(
        "seasons", {},
        lambda: _fetch_sm_seasons(), 3600,
    )


def _fetch_sm_seasons():
    with SportmonksClient() as sm:
        return sm.available_seasons()


@st.cache_data(ttl=3600, show_spinner=False)
def get_sm_teams(season_id):
    return _collect_sportmonks_with_archive(
        "teams", {"season_id": int(season_id)},
        lambda: _fetch_sm_teams(season_id), 3600,
    )


def _fetch_sm_teams(season_id):
    with SportmonksClient() as sm:
        return sm.teams_by_season(season_id)


@st.cache_data(ttl=1800, show_spinner=False)
def get_sm_standings(season_id):
    return _collect_sportmonks_with_archive(
        "standings", {"season_id": int(season_id), "include": "participant"},
        lambda: _fetch_sm_standings(season_id), 1800,
    )


def _fetch_sm_standings(season_id):
    with SportmonksClient() as sm:
        return sm.standings_by_season(season_id, include="participant")


@st.cache_data(ttl=1800, show_spinner=False)
def get_sm_fixtures(season_id, include_stats, team_ids):
    normalized_team_ids = [int(value) for value in team_ids]
    return _collect_sportmonks_with_archive(
        "fixtures",
        {
            "season_id": int(season_id),
            "include_statistics": bool(include_stats),
            "team_ids": normalized_team_ids,
        },
        lambda: _fetch_sm_fixtures(season_id, include_stats, normalized_team_ids),
        1800,
    )


def _fetch_sm_fixtures(season_id, include_stats, team_ids):
    with SportmonksClient() as sm:
        print(
            f"[Sportmonks] Season {season_id}: starting initial schedule request "
            f"(statistics={bool(include_stats)}, selected_teams={len(team_ids)}).",
            flush=True,        )
        request_started = time.monotonic()
        fixtures = sm.fixtures_by_season(
            season_id,
            include_statistics=include_stats,
            team_ids=team_ids,
        )
        print(
            f"[Sportmonks] Season {season_id}: initial schedule and detail collection "
            f"returned {len(fixtures)} fixtures in {time.monotonic() - request_started:.2f}s.",
            flush=True,
        )
        return fixtures


@st.cache_data(ttl=1800, show_spinner=False)
def get_sm_extended_squad_by_team(season_id, team_id):
    include = "statistics.details"
    filters = f"playerstatisticSeasons:{int(season_id)}"
    return _collect_sportmonks_with_archive(
        "extended_squad_by_team",
        {"season_id": int(season_id), "team_id": int(team_id), "include": include, "filters": filters},
        lambda: _fetch_sm_extended_squad_by_team(team_id, include, filters),
        1800,
    )


def _fetch_sm_extended_squad_by_team(team_id, include, filters):
    with SportmonksClient() as sm:
        return sm.extended_squad_by_team(
            int(team_id), include=include, filters=filters
        )


@st.cache_data(ttl=300, show_spinner=False)
def get_sm_fixture_detail(fixture_id, include, ttl_seconds=300):
    """Read or archive one Sportmonks fixture-detail response."""
    normalized_id = str(fixture_id)
    include_value = str(include or "")
    return _collect_sportmonks_with_archive(
        "fixture_detail",
        {"fixture_id": normalized_id, "include": include_value},
        lambda: _fetch_sm_fixture_detail(normalized_id, include_value),
        int(ttl_seconds),
    )


def _fetch_sm_fixture_detail(fixture_id, include):
    with SportmonksClient() as sm:
        return sm.fixture(fixture_id, include=include)


@st.cache_data(ttl=300, max_entries=4, show_spinner=False)
def _cached_repository_season_snapshot(database_url_fingerprint, season_id):
    """Reuse one bounded season snapshot across team selections for five minutes."""
    return load_repository_season_snapshot(
        PROVIDER_DATABASE_URL,
        str(season_id),
    )


@st.cache_data(ttl=300, show_spinner=False)
def get_sm_fixtures_between(start_date, end_date, include, ttl_seconds=300):
    """Read or archive a Sportmonks date-range fixture response."""
    start_value = str(start_date)
    end_value = str(end_date)
    include_value = str(include or "")
    return _collect_sportmonks_with_archive(
        "fixtures_between",
        {"start_date": start_value, "end_date": end_value, "include": include_value},
        lambda: _fetch_sm_fixtures_between(start_value, end_value, include_value),
        int(ttl_seconds),
    )


def _fetch_sm_fixtures_between(start_date, end_date, include):
    with SportmonksClient() as sm:
        return sm.fixtures_between(start_date, end_date, include=include)

with st.sidebar:
    st.header("Data configuration")
    season = st.number_input("Season start year", min_value=2015, max_value=2035, value=2026, step=1,
                             help="For a 2026/27 season, enter 2026. Use the season year supported by your API plan.")
    include_stats = st.checkbox("Fetch match statistics (more API requests)", value=True)
    # The project owner has authorized public and commercial use of publicly
    # accessible sources. Credentials and technical/provider limits still apply.
    highlightly_use_allowed = True
    # The project owner has authorized API Ninjas for all intended project
    # uses. This switch controls only whether its optional checks are offered;
    # missing credentials still fail visibly and do not block other providers.
    api_ninjas_use_allowed = True
    secondary_result_providers = []
    if highlightly_use_allowed:
        secondary_result_providers.append("Highlightly")
    if api_ninjas_use_allowed:
        secondary_result_providers.append("API Ninjas")
    if secondary_result_providers:
        provider_label = " and ".join(secondary_result_providers)
        cross_check_recent_results = st.checkbox(
            f"Cross-check recent results with {provider_label}",
            value=False,
            help="Optional independent audit. It makes additional provider requests and adds latency, but does not change prediction inputs.",
        )
        use_verified_result_history_fallback = st.checkbox(
            "Use exact verified results to fill missing recent history",
            value=False,
            help="Opt-in Layer 2 fallback. Uses enabled secondary providers and targeted Sportmonks requests (capped at ten unique dates). A result is added only when an independent provider and a completed Sportmonks fixture agree on exact competition, season, home/away teams, kickoff and score. It updates recent form/goals only; missing match statistics and TVD evidence remain unchanged.",
        )
    else:
        st.caption("No secondary result provider is enabled.")
        cross_check_recent_results = False
        use_verified_result_history_fallback = False

    if highlightly_use_allowed:
        cross_check_highlightly_details = st.checkbox(
            "Cross-check match statistics and lineups with Highlightly",
            value=False,
            help="Optional extra requests: compares up to ten recent matches per selected team and checks lineups for the exact upcoming fixture. Diagnostic only; does not change predictions.",
        )
        use_highlightly_statistics_fallback = st.checkbox(
            "Use Highlightly to fill missing match statistics",
            value=False,
            help="Opt-in Layer 2 fallback. Only fills missing supported metrics after exact competition, country, season, fixture, team orientation and kickoff checks. Existing Sportmonks values remain authoritative; TVD evidence is not replaced.",
        )
        use_highlightly_lineups_fallback = st.checkbox(
            "Use Highlightly lineups when Sportmonks lineups are missing",
            value=False,
            help="Opt-in exact-selected-fixture fallback. Uses provider-reported starters/substitutes only inside Highlightly's lineup window. It does not infer injuries or player availability.",
        )
        cross_check_highlightly_players = st.checkbox(
            "Fetch player and team-season performance statistics",
            value=False,
            help="Uses exact selected-fixture starters. Performs a quota preflight and skips collection when remaining requests are unknown or insufficient. Maximum 22 player-stat requests plus two team-stat requests. Diagnostic only.",
        )
    else:
        st.caption(
            "Highlightly source use is authorized by the project owner. These optional features remain disabled unless you opt in; credentials, quota and exact-fixture quality checks still apply."
        )
        cross_check_highlightly_details = False
        use_highlightly_statistics_fallback = False
        use_highlightly_lineups_fallback = False
        cross_check_highlightly_players = False
    use_livescore_missing_result_fallback = st.checkbox(
        "Use fresh LiveScoreFootball to fill missing Sportmonks results",
        value=False,
        help="Opt-in fallback. Requires fresh global and per-competition sync metadata plus an exact competition/season crosswalk. It fills only completed Sportmonks fixtures with no explicit CURRENT score rows, after exact team/kickoff matching. Valid Sportmonks scores are never overwritten; requests are capped at ten unique dates.",
    )
    st.caption("For 2022–2024 add APISPORTS_API_KEY; for 2025+ add SPORTMONKS_API_TOKEN. Optional API Ninjas checks require API_NINJAS_API_KEY in this app’s Streamlit Secrets (separate from the GitHub Actions secret). Never paste keys into public code.")
    with st.expander("Provider readiness", expanded=True):
        for provider in provider_readiness():
            credential = ("not required" if provider.get("credential_required") is False else ("configured" if provider["credential_configured"] else "not configured"))
            st.write(f"**#{provider['rank']} {provider['provider']} — {provider['role']}**; credential {credential}.")
            st.caption(f"Domains: {', '.join(provider['domains'])}. {provider['app_integration']}. Limitation: {provider['limitation']}")
        test_openscores_connection = st.button(
            "Test OpenScores connection",
            use_container_width=True,
            help="Makes one read-only authenticated request to list leagues. The API key is never displayed or written to app data.",
        )
        if test_openscores_connection:
            try:
                with OpenScoresClient() as openscores_client:
                    openscores_status = openscores_client.test_connection()
                st.success("OpenScores authentication and API connection succeeded.")
                league_count = openscores_status.get("league_count_returned")
                if league_count is not None:
                    st.metric("Leagues returned by OpenScores", league_count)
                st.caption(f"Checked at {openscores_status['retrieved_at_utc']} (UTC). This check does not import fixtures or alter predictions.")
            except OpenScoresError as exc:
                st.error("OpenScores connection failed. Check that OPENSCORES_API_KEY is valid and saved in this app's Streamlit secrets.")
                st.caption(f"Diagnostic category: {type(exc).__name__}. No credential values are displayed.")
            except Exception as exc:
                st.error("OpenScores connection could not be completed. Check the app logs and secret configuration.")
                st.caption(f"Diagnostic category: {type(exc).__name__}. No credential values are displayed.")
        run_provider_diagnostics = st.button("Run provider health & coverage check", use_container_width=True)
        test_provider_database = st.button("Test CockroachDB connection", use_container_width=True)
        test_provider_storage = st.button("Verify CockroachDB write/read", use_container_width=True)
        initialize_football_repository = st.button(
            "Initialize central football database", use_container_width=True,
            help="Creates the normalized CockroachDB tables. Does not import or delete football records."
        )
        verify_repository_reads = st.button(
            "Verify central repository reads", use_container_width=True,
            help="Reads leagues, seasons, teams, fixtures and a team's verified completed-match history from CockroachDB."
        )
        audit_all_team_histories = st.button(
            "Audit all teams' 10-match histories", use_container_width=True,
            help="Checks every canonical team's latest 10 completed matches, home/away identity, season consistency, scores and duplicate fixtures."
        )
        audit_fixture_statistics = st.button(
            "Audit fixture statistics integrity", use_container_width=True,
            help="Checks all stored fixture statistics for orphan rows, participant mismatches, missing values, duplicates and coverage."
        )
        investigate_fixture_statistics_coverage = st.button(
            "Investigate missing fixture statistics", use_container_width=True,
            help="Read-only breakdown of missing statistics by fixture status, season and stored Sportmonks payload."
        )
        backfill_missing_sportmonks_statistics = st.button(
            "Backfill Sportmonks statistics for next 25 fixtures", use_container_width=True,
            help="Fetches and stores provider-confirmed statistics for up to 25 completed fixtures missing statistics in season sportmonks:27965. Repeated runs safely move to the next batch. Does not change predictions or the Neon ledger."
        )
        upload_fixture_report = st.button(
            "Generate and upload fixture diagnostic report",
            use_container_width=True,
            help="Writes the latest fixture status and score diagnostic to diagnostics/fixture_history_report.json in GitHub."
        )
        if not PROVIDER_DATABASE_URL:
            st.caption("CockroachDB is not configured yet. Add PROVIDER_DATABASE_URL in Streamlit Secrets.")

        st.divider()
        st.markdown("**Stage free-fixture provider observations**")
        st.caption(
            "Fetch source schedules into the immutable CockroachDB observation archive. "
            "This does not publish fixtures to the prediction catalogue or alter predictions."
        )
        stage_provider = st.selectbox(
            "Free fixture source",
            ["openligadb", "openfootball", "open_matchday", "livescore_football", "bzzoiro", "highlightly", "api_ninjas"],
            key="free_fixture_stage_provider",
        )
        bzzoiro_configured = bool(st.secrets.get("BZZOIRO_API_TOKEN", "")) if stage_provider == "bzzoiro" else False
        if stage_provider == "bzzoiro":
            st.caption("Bzzoiro API token: " + ("configured" if bzzoiro_configured else "not configured"))
        with st.form("free_fixture_observation_stage_form"):
            if stage_provider == "openligadb":
                stage_league_shortcut = st.text_input(
                    "OpenLigaDB league shortcut", value="bl1", key="stage_openligadb_shortcut"
                )
                stage_season = st.number_input(
                    "OpenLigaDB season", min_value=2000, max_value=2100,
                    value=2026, step=1, key="stage_openligadb_season"
                )
            elif stage_provider == "openfootball":
                stage_season_file = st.text_input(
                    "football.json season file",
                    value="2026-27/en.1.json",
                    key="stage_openfootball_file",
                )
                stage_competition = st.text_input(
                    "Competition display name", value="Premier League",
                    key="stage_openfootball_competition"
                )
            elif stage_provider == "open_matchday":
                stage_csv_url = st.text_input(
                    "Open Matchday fixtures CSV URL",
                    value="https://raw.githubusercontent.com/oladeeayo/open-matchday/master/data/ENG_1_premier-league/fixtures_2627.csv",
                    key="stage_openmatchday_url",
                )
                stage_competition = st.text_input(
                    "Competition display name", value="Premier League",
                    key="stage_openmatchday_competition"
                )
                stage_season = st.text_input(
                    "Dataset season label", value="2627",
                    key="stage_openmatchday_season"
                )
            elif stage_provider == "livescore_football":
                stage_league_slug = st.text_input(
                    "LiveScoreFootball league slug", value="eng.1",
                    key="stage_livescore_slug"
                )
                stage_date_from = st.date_input(
                    "Start date (UTC)", value=datetime.now(timezone.utc).date(),
                    key="stage_livescore_date_from"
                )
                stage_date_to = st.date_input(
                    "End date (UTC)", value=datetime.now(timezone.utc).date() + timedelta(days=7),
                    key="stage_livescore_date_to"
                )
            submit_fixture_stage = st.form_submit_button(
                "Fetch and archive observations",
                use_container_width=True,
                disabled=not bool(PROVIDER_DATABASE_URL),
            )

        if submit_fixture_stage:
            st.session_state.pop("free_fixture_stage_result", None)
            try:
                with st.spinner(f"Collecting {stage_provider} fixture observations..."):
                    if stage_provider == "openligadb":
                        stage_result = collect_openligadb_observations(
                            PROVIDER_DATABASE_URL,
                            [{"league_shortcut": stage_league_shortcut, "season": int(stage_season)}],
                        )
                    elif stage_provider == "openfootball":
                        stage_result = collect_openfootball_observations(
                            PROVIDER_DATABASE_URL,
                            [{"season_file": stage_season_file, "competition": stage_competition}],
                        )
                    elif stage_provider == "open_matchday":
                        stage_result = collect_openmatchday_observations(
                            PROVIDER_DATABASE_URL,
                            [{"url": stage_csv_url, "competition": stage_competition,
                              "season": stage_season}],
                        )
                    elif stage_provider == "livescore_football":
                        if stage_date_to < stage_date_from:
                            raise ValueError("End date must not be earlier than start date.")
                        stage_result = collect_livescore_observations(
                            PROVIDER_DATABASE_URL, [stage_league_slug],
                            date_from=stage_date_from.isoformat(),
                            date_to=stage_date_to.isoformat(),
                        )
                    else:
                        bzz_token = st.secrets.get("BZZOIRO_API_TOKEN", "")
                        if bzz_token:
                            with BzzoiroAdapter(token=bzz_token) as bzz_client:
                                stage_result = collect_bzzoiro_observations(
                                    PROVIDER_DATABASE_URL, client=bzz_client
                                )
                        else:
                            stage_result = collect_bzzoiro_observations(PROVIDER_DATABASE_URL)
                st.session_state["free_fixture_stage_result"] = stage_result
            except Exception as exc:
                st.error(f"Fixture observation staging failed ({type(exc).__name__}).")
                st.caption(str(exc))

        stage_result = st.session_state.get("free_fixture_stage_result")
        if stage_result:
            st.write(
                f"Provider: {stage_result.get('provider')} · "
                f"Archived: {stage_result.get('archived', False)} · "
                f"Observations: {stage_result.get('observation_count', 0)} · "
                f"Eligible for crosswalk review: {stage_result.get('eligible_for_review_count', 0)}"
            )
            if stage_result.get("snapshot_id"):
                st.caption(f"Snapshot ID: {stage_result['snapshot_id']}")
            if stage_result.get("errors"):
                st.warning(f"{len(stage_result['errors'])} provider scope(s) reported errors.")
                st.dataframe(stage_result["errors"], use_container_width=True, hide_index=True)
            st.caption(
                "This operation writes provider observation snapshots only: "
                "0 canonical fixture writes and 0 prediction-ledger writes."
            )

        st.divider()
        st.markdown("**Free-fixture provider entity crosswalk review**")
        st.caption(
            "Review archived source IDs against existing canonical leagues, seasons and teams. "
            "Exact matches are suggestions only; every saved link requires an explicit selection and reason."
        )
        crosswalk_providers = [
            "openligadb", "openfootball", "open_matchday", "livescore_football",
            "bzzoiro", "highlightly", "api_ninjas", "football_data_org",
        ]
        if st.session_state.get("free_fixture_crosswalk_provider") not in crosswalk_providers:
            st.session_state.pop("free_fixture_crosswalk_provider", None)
        crosswalk_provider = st.selectbox(
            "Provider observations to review",
            crosswalk_providers,
            key="free_fixture_crosswalk_provider",
        )
        build_crosswalk_review = st.button(
            "Build crosswalk review",
            use_container_width=True,
            disabled=not bool(PROVIDER_DATABASE_URL),
        )
        if build_crosswalk_review:
            try:
                # Keep optional crosswalk tooling out of the application startup path.
                from provider_crosswalk_review_report import build_provider_crosswalk_review_report
                for entity_type in ("leagues", "seasons", "teams"):
                    st.session_state.pop(
                        f"free_fixture_crosswalk_editor_{crosswalk_provider}_{entity_type}", None
                    )
                with st.spinner("Loading archived provider observations and canonical entities..."):
                    ensure_football_repository(PROVIDER_DATABASE_URL)
                    st.session_state["free_fixture_crosswalk_review_report"] = (
                        build_provider_crosswalk_review_report(
                            PROVIDER_DATABASE_URL, provider=crosswalk_provider, snapshot_limit=10
                        )
                    )
                st.success("Crosswalk review report is ready.")
            except Exception as exc:
                st.error(f"Crosswalk review could not be built ({type(exc).__name__}).")
                st.caption("Check CockroachDB connectivity and the archived observation batches.")

        crosswalk_report = st.session_state.get("free_fixture_crosswalk_review_report")
        if crosswalk_report and crosswalk_report.get("provider") == crosswalk_provider:
            st.write(
                f"Snapshots: {crosswalk_report['snapshot_count']} · "
                f"Observations: {crosswalk_report['observation_count']} · "
                f"Source entities: {crosswalk_report['source_entity_counts']}"
            )
            st.warning(
                "Do not approve a suggestion unless the provider entity and canonical entity "
                "are the same real-world competition, season or team. Manual selections are also allowed."
            )
            for entity_type, label in (
                ("leagues", "Leagues"),
                ("seasons", "Seasons"),
                ("teams", "Teams"),
            ):
                candidates = crosswalk_report["candidates"].get(entity_type, [])
                st.markdown(f"**{label}**")
                if not candidates:
                    st.caption("No source entities are available for this category yet.")
                    continue
                editor_rows = []
                for candidate in candidates:
                    editor_rows.append({
                        "provider_entity_id": candidate.get("provider_entity_id") or "",
                        "provider_name": candidate.get("provider_name") or "",
                        "provider_country": candidate.get("provider_country") or "",
                        "provider_parent_id": candidate.get("provider_parent_id") or "",
                        "provider_parent_name": candidate.get("provider_parent_name") or "",
                        "suggested_canonical_id": candidate.get("canonical_entity_id") or "",
                        "canonical_parent_id": candidate.get("canonical_parent_id") or "",
                        "canonical_entity_id": candidate.get("canonical_entity_id") or "",
                        "status": candidate.get("status") or "",
                        "reason": candidate.get("reason") or "",
                        "approve": False,
                    })
                canonical_options = [""] + crosswalk_report["canonical_options"].get(entity_type, [])
                edited = st.data_editor(
                    pd.DataFrame(editor_rows),
                    key=f"free_fixture_crosswalk_editor_{crosswalk_provider}_{entity_type}",
                    use_container_width=True,
                    hide_index=True,
                    num_rows="fixed",
                    disabled=[
                        "provider_entity_id", "provider_name", "provider_country",
                        "provider_parent_id", "provider_parent_name",
                        "suggested_canonical_id", "canonical_parent_id", "status", "reason",
                    ],
                    column_config={
                        "canonical_entity_id": st.column_config.SelectboxColumn(
                            "Canonical entity ID", options=canonical_options, required=False
                        ),
                        "approve": st.column_config.CheckboxColumn(
                            "Approve this mapping", default=False
                        ),
                    },
                )
                approval_reason = st.text_input(
                    f"Approval reason for {label.lower()}",
                    key=f"free_fixture_crosswalk_reason_{crosswalk_provider}_{entity_type}",
                    placeholder="Explain how the identities were verified",
                )
                if st.button(
                    f"Save approved {label.lower()} mappings",
                    key=f"free_fixture_crosswalk_save_{crosswalk_provider}_{entity_type}",
                    use_container_width=True,
                ):
                    selected_links = [
                        {
                            "provider": crosswalk_provider,
                            "entity_type": entity_type[:-1] if entity_type != "leagues" else "league",
                            "provider_entity_id": str(row.get("provider_entity_id") or "").strip(),
                            "canonical_entity_id": str(row.get("canonical_entity_id") or "").strip(),
                        }
                        for row in edited.to_dict(orient="records")
                        if bool(row.get("approve", False))
                        and str(row.get("provider_entity_id") or "").strip()
                        and str(row.get("canonical_entity_id") or "").strip()
                    ]
                    if not selected_links:
                        st.info("Select at least one mapping and tick its approval checkbox.")
                    else:
                        try:
                            saved_count = save_explicit_provider_entity_links(
                                PROVIDER_DATABASE_URL,
                                links=selected_links,
                                approval_reason=approval_reason,
                            )
                            st.success(f"Saved {saved_count} explicitly approved {label.lower()} mappings.")
                            st.session_state.pop("free_fixture_crosswalk_review_report", None)
                            for entity_type in ("leagues", "seasons", "teams"):
                                st.session_state.pop(
                                    f"free_fixture_crosswalk_editor_{crosswalk_provider}_{entity_type}", None
                                )
                        except Exception as exc:
                            st.error(f"Mappings were not saved ({type(exc).__name__}).")
                            st.caption(str(exc))

with st.expander("Validate and publish approved free-source fixtures", expanded=False):
    st.caption(
        "Only fresh, scheduled fixtures with precise timezone-aware kickoffs and four "
        "explicit league/season/home-team/away-team crosswalks to existing Sportmonks "
        "canonical entities can be promoted. Conflicts are held for review."
    )
    promotion_providers = [
        "openligadb", "openfootball", "open_matchday", "livescore_football",
        "bzzoiro", "highlightly", "api_ninjas",
    ]
    if st.session_state.get("free_fixture_promotion_provider") not in promotion_providers:
        st.session_state.pop("free_fixture_promotion_provider", None)
    promotion_provider = st.selectbox(
        "Provider to validate",
        promotion_providers,
        key="free_fixture_promotion_provider",
    )
    promotion_licence_ack = True
    promotion_noncommercial_ack = True
    promotion_highlightly_non_betting_ack = True
    st.caption(
        "Project-owner authorization covers public and commercial use of publicly accessible sources. "
        "Promotion still requires valid credentials, exact canonical crosswalks, fresh evidence, "
        "confirmed kickoff, scheduled lifecycle and conflict-free technical validation."
    )
    preview_promotion = st.button(
        "Preview promotion eligibility",
        use_container_width=True,
        disabled=not bool(PROVIDER_DATABASE_URL),
        key="free_fixture_promotion_preview",
    )
    execute_promotion = st.button(
        "Promote validated fixtures to the app catalogue",
        use_container_width=True,
        disabled=(
            not bool(PROVIDER_DATABASE_URL)
            or not bool(DATABASE_URL)
        ),
        key="free_fixture_promotion_execute",
    )
    if preview_promotion or execute_promotion:
        try:
            with st.spinner(
                "Checking freshness, crosswalks, canonical identities and kickoff conflicts..."
            ):
                promotion_report = review_and_promote_free_fixture_observations(
                    PROVIDER_DATABASE_URL,
                    provider=promotion_provider,
                    promote=bool(execute_promotion),
                    licence_acknowledged=bool(promotion_licence_ack),
                    open_matchday_noncommercial_confirmed=bool(promotion_noncommercial_ack),
                    api_ninjas_noncommercial_confirmed=(promotion_provider == "api_ninjas"),
                    highlightly_non_betting_confirmed=bool(promotion_highlightly_non_betting_ack),
                    snapshot_limit=100,
                    max_age_hours=24,
                    window_days=7,
                )
            if execute_promotion:
                st.session_state["free_fixture_promotion_report"] = promotion_report
                staged_rows = [
                    row for row in (promotion_report.get("staging_fixtures") or [])
                    if row.get("source_provider") in {
                        "openligadb", "openfootball", "open_matchday",
                        "livescore_football", "bzzoiro", "highlightly", "api_ninjas",
                    }
                ]
                if staged_rows:
                    try:
                        # Import the additive promotion writer only when requested.
                        # A stale deployment missing this optional helper must not
                        # prevent the core fixture search and prediction app from starting.
                        from temporary_fixture_store import add_temporary_upcoming_fixtures
                        neon_stage_result = add_temporary_upcoming_fixtures(
                            DATABASE_URL, staged_rows
                        )
                        promotion_report["neon_staging"] = neon_stage_result
                        st.success(
                            f"Promotion complete: {promotion_report['decisions'].get('promoted', 0)} "
                            "new canonical fixtures; "
                            f"{neon_stage_result['fixtures_inserted']} added to the searchable app catalogue."
                        )
                    except Exception as staging_error:
                        promotion_report["neon_staging_error"] = type(staging_error).__name__
                        st.error(
                            "Canonical fixtures were promoted in CockroachDB, but Neon catalogue "
                            "staging failed. Rerun promotion after checking DATABASE_URL; exact "
                            "source links are idempotent."
                        )
                        st.caption(f"Neon staging error: {type(staging_error).__name__}")
                else:
                    st.info("No fixtures passed all promotion gates; no app-catalogue rows were added.")
                st.session_state["free_fixture_promotion_report"] = promotion_report
            else:
                st.session_state["free_fixture_promotion_preview"] = promotion_report
        except Exception as promotion_error:
            st.error(f"Fixture promotion check failed ({type(promotion_error).__name__}).")
            st.caption(str(promotion_error))

    report_key = (
        "free_fixture_promotion_report"
        if st.session_state.get("free_fixture_promotion_report", {}).get("provider") == promotion_provider
        else "free_fixture_promotion_preview"
    )
    promotion_report = st.session_state.get(report_key)
    if promotion_report and promotion_report.get("provider") == promotion_provider:
        st.write(
            f"Snapshots: {promotion_report.get('snapshot_count', 0)} · "
            f"Observations: {promotion_report.get('observation_count', 0)} · "
            f"Decisions: {promotion_report.get('decisions', {})}"
        )
        rows = promotion_report.get("rows") or []
        if rows:
            st.dataframe(
                [{
                    "Provider fixture ID": row.get("provider_fixture_id"),
                    "Decision": row.get("decision"),
                    "Reason": row.get("reason"),
                    "Canonical fixture ID": row.get("canonical_fixture_id") or row.get("fixture_id"),
                } for row in rows],
                use_container_width=True,
                hide_index=True,
            )
        st.caption(
            f"Canonical fixture writes: {promotion_report.get('canonical_fixture_writes', 0)} · "
            f"Prediction-ledger writes: {promotion_report.get('prediction_ledger_writes', 0)}"
        )

if test_provider_database:
    if not PROVIDER_DATABASE_URL:
        st.warning("Add PROVIDER_DATABASE_URL in Streamlit Secrets before testing CockroachDB.")
    else:
        try:
            with st.spinner("Testing CockroachDB and preparing provider storage tables..."):
                check_provider_storage_connection(PROVIDER_DATABASE_URL)
            st.success("CockroachDB connected. Provider storage tables are ready.")
        except Exception as exc:
            # Show only PostgreSQL's primary diagnostic, never the raw exception
            # or connection URL, which could contain credentials.
            diagnostic = getattr(getattr(exc, "diag", None), "message_primary", None)
            sqlstate = getattr(exc, "sqlstate", None)
            detail = f" SQLSTATE {sqlstate}." if sqlstate else ""
            if diagnostic:
                detail += f" {diagnostic}"
            st.error(
                f"CockroachDB connection test failed ({type(exc).__name__})."
                f"{detail} Check the connection string and TLS settings in Streamlit Secrets."
            )


if test_provider_storage:
    if not PROVIDER_DATABASE_URL:
        st.warning("Add PROVIDER_DATABASE_URL in Streamlit Secrets before testing CockroachDB storage.")
    else:
        try:
            with st.spinner("Writing a diagnostic snapshot and retrieving it from CockroachDB..."):
                storage_test = verify_provider_storage_round_trip(PROVIDER_DATABASE_URL)
            st.success("CockroachDB storage verified: the diagnostic record was written and read back successfully.")
            st.caption("A short-lived diagnostic snapshot was saved; it expires from the fresh-cache view after five minutes.")
        except Exception as exc:
            # Keep credentials and connection details out of the user-facing error.
            st.error(f"CockroachDB storage verification failed ({type(exc).__name__}). Check the storage tables and database permissions.")


if initialize_football_repository:
    if not PROVIDER_DATABASE_URL:
        st.warning("Add PROVIDER_DATABASE_URL in Streamlit Secrets before initializing the central football database.")
    else:
        try:
            with st.spinner("Creating and verifying the central football database tables..."):
                repository_status = ensure_football_repository(PROVIDER_DATABASE_URL)
                repository_counts = repository_table_counts(PROVIDER_DATABASE_URL)
            st.success(
                f"Central football database ready: {repository_status['table_count']} tables verified."
            )
            st.json({
                "tables": repository_status["tables_created_or_verified"],
                "record_counts": repository_counts,
                "records_imported": 0,
                "existing_provider_snapshots_preserved": True,
                "neon_prediction_ledger_modified": False,
            })
        except Exception as exc:
            st.error(
                f"Central football database initialization failed ({type(exc).__name__}). "
                "Check CockroachDB permissions and the provider database connection."
            )


if upload_fixture_report:
    if not PROVIDER_DATABASE_URL:
        st.warning("Add PROVIDER_DATABASE_URL in Streamlit Secrets before generating the report.")
    else:
        try:
            with st.spinner("Generating the fixture diagnostic and uploading it to GitHub..."):
                fixture_report = diagnose_repository_fixture_history(PROVIDER_DATABASE_URL)
                fixture_report["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
                fixture_report["repository"] = "OpenFooty-Data-Engine/football-prediction-app"
                github_report_result = _upload_fixture_diagnostic_to_github(fixture_report)
            st.success("Fixture diagnostic report archived in GitHub.")
            st.write(f"Latest report: {github_report_result['latest_path']}")
            st.write(f"Archived copy: {github_report_result['archive_path']}")
            if github_report_result.get("latest_url"):
                st.markdown(f"[Open latest fixture diagnostic]({github_report_result['latest_url']})")
            if github_report_result.get("archive_url"):
                st.markdown(f"[Open timestamped archive]({github_report_result['archive_url']})")
        except Exception as exc:
            st.error(f"Diagnostic report upload failed ({type(exc).__name__}): {exc}")


if verify_repository_reads:
    if not PROVIDER_DATABASE_URL:
        st.warning("Add PROVIDER_DATABASE_URL in Streamlit Secrets before verifying repository reads.")
    else:
        try:
            with st.spinner("Reading normalized football records from CockroachDB..."):
                repository_leagues = get_repository_leagues(PROVIDER_DATABASE_URL)
                repository_seasons = get_repository_seasons(PROVIDER_DATABASE_URL)
                repository_teams = get_repository_teams(PROVIDER_DATABASE_URL)
                repository_fixture_sample = get_repository_fixtures(
                    PROVIDER_DATABASE_URL, limit=5
                )
                fixture_history_diagnostics = diagnose_repository_fixture_history(
                    PROVIDER_DATABASE_URL
                )
                sample_history = []
                if repository_teams:
                    sample_history = get_repository_team_history(
                        PROVIDER_DATABASE_URL, repository_teams[0]["team_id"], limit=10
                    )
            repository_record_counts = repository_table_counts(PROVIDER_DATABASE_URL)
            repository_verification_report = {
                "verification_status": "success",
                "table_record_counts": repository_record_counts,
                "read_counts": {
                    "leagues": len(repository_leagues),
                    "seasons": len(repository_seasons),
                    "teams": len(repository_teams),
                    "fixture_sample_returned": len(repository_fixture_sample),
                    "sample_team_completed_history": len(sample_history),
                },
                "league_names": [row.get("name") for row in repository_leagues],
                "season_names": [row.get("name") for row in repository_seasons],
                "sample_team": (
                    repository_teams[0].get("name") if repository_teams else None
                ),
                "sample_fixtures": repository_fixture_sample,
                "fixture_history_diagnostics": fixture_history_diagnostics,
                "sample_team_history": sample_history,
                "prediction_engine_modified": False,
                "neon_prediction_ledger_modified": False,
            }
            st.success("Central repository read test completed successfully.")
            st.json(repository_verification_report)
            try:
                github_repository_report = _upload_report_once(
                    "central_repository_verification",
                    repository_verification_report,
                )
                if github_repository_report:
                    st.success("Central repository verification report archived in GitHub.")
                    st.markdown(
                        f"[Latest report]({github_repository_report['latest_url']}) · "
                        f"[Timestamped archive]({github_repository_report['archive_url']})"
                    )
                else:
                    st.caption("This unchanged verification report is already archived in GitHub.")
            except Exception as upload_exc:
                st.warning(
                    f"Verification completed, but GitHub report upload failed "
                    f"({type(upload_exc).__name__}). Check GITHUB_REPORT_TOKEN permissions."
                )
        except Exception as exc:
            st.error(
                f"Central repository read verification failed ({type(exc).__name__}). "
                "Check that the repository schema and CockroachDB connection are ready."
            )


if audit_all_team_histories:
    if not PROVIDER_DATABASE_URL:
        st.warning("Add PROVIDER_DATABASE_URL in Streamlit Secrets before auditing team histories.")
    else:
        try:
            with st.spinner("Auditing the latest 10 verified completed matches for every repository team..."):
                team_history_audit = audit_all_repository_team_histories(
                    PROVIDER_DATABASE_URL, history_limit=10
                )
                team_history_audit["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
                team_history_audit["repository"] = "OpenFooty-Data-Engine/football-prediction-app"
            st.subheader("Multi-team history verification audit")
            st.write(
                f"Teams scanned: {team_history_audit['teams_scanned']} · "
                f"Passing all checks: {team_history_audit['teams_passing_all_checks']} · "
                f"Requiring review: {team_history_audit['teams_requiring_review']}"
            )
            st.dataframe([
                {
                    "Team": item["team_name"],
                    "Matches": item["history_matches_returned"],
                    "10-match target": item["history_target_met"],
                    "Home/away identity": item["team_identity_valid"],
                    "Valid scores": item["scores_valid"],
                    "Season consistent": item["season_consistent"],
                    "Status": item["history_status"],
                }
                for item in team_history_audit["teams"]
            ], use_container_width=True, hide_index=True)
            try:
                github_audit_report = _upload_report_once(
                    "multi_team_history_verification", team_history_audit
                )
                if github_audit_report:
                    st.success("Multi-team history audit archived in GitHub.")
                    st.markdown(
                        f"[Latest report]({github_audit_report['latest_url']}) · "
                        f"[Timestamped archive]({github_audit_report['archive_url']})"
                    )
                else:
                    st.caption("This unchanged multi-team audit is already archived in GitHub.")
            except Exception as upload_exc:
                st.error(
                    f"Audit completed, but GitHub report upload failed "
                    f"({type(upload_exc).__name__}): {upload_exc}"
                )
            with st.expander("Full audit evidence"):
                st.json(team_history_audit)
        except Exception as exc:
            st.error(f"Multi-team history audit failed ({type(exc).__name__}): {exc}")


if audit_fixture_statistics:
    if not PROVIDER_DATABASE_URL:
        st.warning("Add PROVIDER_DATABASE_URL in Streamlit Secrets before auditing fixture statistics.")
    else:
        try:
            with st.spinner("Auditing all normalized fixture-statistic records in CockroachDB..."):
                statistics_audit = audit_repository_fixture_statistics(PROVIDER_DATABASE_URL)
                statistics_audit["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
                statistics_audit["repository"] = "OpenFooty-Data-Engine/football-prediction-app"
                statistics_audit["report_name"] = "fixture_statistics_integrity"
            st.subheader("Fixture statistics integrity audit")
            status_message = (
                "No relational or duplicate-statistic integrity issues found."
                if statistics_audit["audit_status"] == "success"
                else "Integrity issues detected; inspect the evidence below."
            )
            if statistics_audit["audit_status"] == "success":
                st.success(status_message)
            else:
                st.warning(status_message)
            summary = statistics_audit["summary"]
            st.write(
                f"Statistic rows: {summary.get('statistic_rows', 0)} · "
                f"Fixtures with statistics: {summary.get('fixtures_with_statistics', 0)} · "
                f"Completed-fixture statistics coverage: "
                f"{statistics_audit.get('completed_fixture_statistics_coverage_percent')}%"
            )
            st.dataframe([
                {"Integrity check": label, "Affected rows/groups": value}
                for label, value in statistics_audit["integrity_issues"].items()
            ], use_container_width=True, hide_index=True)
            st.write(
                f"Fixtures without statistics: {summary.get('fixtures_without_statistics', 0)} · "
                f"Completed scored fixtures: {summary.get('completed_scored_fixtures', 0)}"
            )
            try:
                github_statistics_report = _upload_report_once(
                    "fixture_statistics_integrity", statistics_audit
                )
                if github_statistics_report:
                    st.success("Fixture statistics integrity report archived in GitHub.")
                    st.markdown(
                        f"[Latest report]({github_statistics_report['latest_url']}) · "
                        f"[Timestamped archive]({github_statistics_report['archive_url']})"
                    )
                else:
                    st.caption("This unchanged statistics integrity report is already archived in GitHub.")
            except Exception as upload_exc:
                st.error(
                    f"Statistics audit completed, but GitHub upload failed "
                    f"({type(upload_exc).__name__}): {upload_exc}"
                )
            with st.expander("Full statistics integrity evidence"):
                st.json(statistics_audit)
        except Exception as exc:
            st.error(f"Fixture statistics integrity audit failed ({type(exc).__name__}): {exc}")


if backfill_missing_sportmonks_statistics:
    if not PROVIDER_DATABASE_URL:
        st.warning("Add PROVIDER_DATABASE_URL in Streamlit Secrets before running this backfill.")
    else:
        try:
            from pathlib import Path
            import psycopg
            from football_repository import save_sportmonks_fixture_statistics

            with st.spinner("Selecting up to 25 missing fixtures and retrieving their statistics from Sportmonks..."):
                cert_path = Path(__file__).resolve().with_name("root.crt")
                if not cert_path.is_file():
                    raise FileNotFoundError("CockroachDB CA certificate is missing.")
                with psycopg.connect(
                    PROVIDER_DATABASE_URL,
                    connect_timeout=10,
                    sslmode="verify-full",
                    sslrootcert=str(cert_path),
                ) as connection:
                    with connection.cursor() as cursor:
                        cursor.execute(
                            """
                            SELECT f.fixture_id, f.starting_at, ht.name, at.name
                            FROM football_fixtures f
                            JOIN football_teams ht ON ht.team_id = f.home_team_id
                            JOIN football_teams at ON at.team_id = f.away_team_id
                            WHERE f.season_id = %s
                              AND f.source_provider = 'sportmonks'
                              AND f.status = '5'
                              AND f.home_goals IS NOT NULL
                              AND f.away_goals IS NOT NULL
                              AND NOT EXISTS (
                                  SELECT 1 FROM football_fixture_statistics fs
                                  WHERE fs.fixture_id = f.fixture_id
                              )
                            ORDER BY f.starting_at DESC, f.fixture_id
                            LIMIT 25
                            """,
                            ("sportmonks:27965",),
                        )
                        selected_rows = cursor.fetchall()

                provider_payloads = []
                provider_results = []
                with SportmonksClient() as sm_client:
                    for fixture_id, starting_at, home_team, away_team in selected_rows:
                        numeric_fixture_id = str(fixture_id).split(":")[-1]
                        try:
                            payload = sm_client.fixture(
                                numeric_fixture_id,
                                include="participants;scores;state;statistics.type",
                            )
                            stats = payload.get("statistics") if isinstance(payload, dict) else None
                            if not isinstance(stats, list) or not stats:
                                provider_results.append({
                                    "fixture_id": str(fixture_id),
                                    "home_team": home_team,
                                    "away_team": away_team,
                                    "statistics_returned": 0,
                                    "status": "provider_statistics_empty",
                                })
                                continue
                            provider_payloads.append(payload)
                            provider_results.append({
                                "fixture_id": str(fixture_id),
                                "home_team": home_team,
                                "away_team": away_team,
                                "statistics_returned": len(stats),
                                "status": "ready_to_store",
                            })
                        except Exception as fixture_exc:
                            provider_results.append({
                                "fixture_id": str(fixture_id),
                                "home_team": home_team,
                                "away_team": away_team,
                                "statistics_returned": 0,
                                "status": f"provider_error_{type(fixture_exc).__name__}",
                            })

            with st.spinner("Saving provider-confirmed statistics to CockroachDB..."):
                storage_result = save_sportmonks_fixture_statistics(
                    PROVIDER_DATABASE_URL, provider_payloads
                )
                coverage_after = diagnose_fixture_statistics_coverage(PROVIDER_DATABASE_URL)

            backfill_report = {
                "batch_size_limit": 25,
                "season_id": "sportmonks:27965",
                "provider_results": provider_results,
                "storage_result": storage_result,
                "coverage_after_backfill": coverage_after,
                "cockroachdb_updated": storage_result.get("statistics_rows_written", 0) > 0,
                "neon_prediction_ledger_modified": False,
                "prediction_engine_modified": False,
                "note": "Only provider-returned fixture statistics were inserted/upserted. Re-running the action selects the next fixtures that still have no statistic rows. Existing fixture scores, identities, prediction outputs and Neon ledger were not changed.",
            }
            _upload_report_to_github("sportmonks_statistics_backfill", backfill_report)
            st.success(
                f"Batch finished: prepared and upserted {storage_result.get('statistics_rows_written', 0)} "
                f"statistics rows across {len(provider_payloads)} fixture(s)."
            )
            st.markdown(
                "[Open the backfill report]"
                "(https://github.com/OpenFooty-Data-Engine/football-prediction-app/blob/main/reports/sportmonks_statistics_backfill/latest.json)"
            )
            st.json(backfill_report)
        except Exception as backfill_exc:
            st.error(
                f"Sportmonks statistics backfill failed ({type(backfill_exc).__name__}). "
                "Check the runtime report in GitHub before retrying."
            )


if investigate_fixture_statistics_coverage:
    if not PROVIDER_DATABASE_URL:
        st.warning("Add PROVIDER_DATABASE_URL in Streamlit Secrets before investigating fixture statistics.")
    else:
        try:
            with st.spinner("Classifying fixtures and checking their stored Sportmonks statistics payloads..."):
                coverage_diagnostic = diagnose_fixture_statistics_coverage(PROVIDER_DATABASE_URL)
                coverage_diagnostic["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
                coverage_diagnostic["repository"] = "OpenFooty-Data-Engine/football-prediction-app"
                coverage_diagnostic["report_name"] = "fixture_statistics_coverage_investigation"
            st.subheader("Fixture statistics coverage investigation")
            st.success("Read-only coverage investigation completed.")
            summary = coverage_diagnostic["summary"]
            st.write(
                f"Total fixtures: {summary.get('total_fixtures', 0)} · "
                f"Completed scored missing statistics: "
                f"{summary.get('completed_scored_missing_statistics', 0)} · "
                f"Upcoming fixtures: {summary.get('future_or_upcoming_fixtures', 0)}"
            )
            st.dataframe([
                {"Diagnostic": label.replace("_", " ").title(), "Fixtures": value}
                for label, value in summary.items()
            ], use_container_width=True, hide_index=True)
            st.markdown("**Breakdown by season, status and fixture cohort**")
            st.dataframe(
                coverage_diagnostic["cohort_breakdown"],
                use_container_width=True,
                hide_index=True,
            )
            try:
                github_coverage_report = _upload_report_once(
                    "fixture_statistics_coverage_investigation", coverage_diagnostic
                )
                if github_coverage_report:
                    st.success("Coverage investigation report archived in GitHub.")
                    st.markdown(
                        f"[Latest report]({github_coverage_report['latest_url']}) · "
                        f"[Timestamped archive]({github_coverage_report['archive_url']})"
                    )
                else:
                    st.caption("This unchanged coverage investigation is already archived in GitHub.")
            except Exception as upload_exc:
                st.error(
                    f"Coverage investigation completed, but GitHub upload failed "
                    f"({type(upload_exc).__name__}): {upload_exc}"
                )
            with st.expander("Missing fixture samples (up to 100)"):
                st.dataframe(
                    coverage_diagnostic["missing_fixture_samples"],
                    use_container_width=True,
                    hide_index=True,
                )
            with st.expander("Full coverage investigation evidence"):
                st.json(coverage_diagnostic)
        except Exception as exc:
            st.error(
                f"Fixture statistics coverage investigation failed "
                f"({type(exc).__name__}): {exc}"
            )


client = None
leagues = []
if int(season) <= 2024:
    try:
        client = APIFootballClient()
        leagues = get_leagues(client, int(season))
    except APIFootballError as exc:
        st.error(str(exc))
        st.markdown("**Setup:** add APISPORTS_API_KEY to Streamlit Secrets for historical seasons 2022–2024.")
        st.stop()

try:
    if run_provider_diagnostics:
        st.subheader("Provider health and competition coverage")
        try:
            if client is None:
                st.info("API-Football diagnostics skipped for this season; your account only supports seasons 2022–2024.")
            else:
                api_status = assess_api_football_status(client.status())
                st.write("**API-Football account status**")
                st.json(api_status)
        except APIFootballError as exc:
            st.warning(f"API-Football status could not be verified: {exc}")
        try:
            with APINinjasClient() as ninjas_client:
                ninjas_ok = ninjas_client.test_connection()
                ninjas_metadata = dict(ninjas_client.last_metadata)
            st.write("**API Ninjas connection test**")
            st.json({
                "transport_status": "responding" if ninjas_ok else "unknown",
                "credential_configured": True,
                "quota_metadata": ninjas_metadata,
                "opt_in_result_history_fallback_available": True,
                "enabled_by_default": False,
                "note": "Connection verified; exact completed results may be imported into Layer 2 only after Sportmonks fixture identity and full-time score agreement. Missing statistics, injuries and lineups remain unavailable from API Ninjas.",
            })
        except APINinjasError as exc:
            st.warning(f"API Ninjas connection could not be verified: {exc}")
        try:
            with HighlightlyClient() as highlightly_client:
                highlightly_status = highlightly_client.test_connection()
            st.write("**Highlightly connection test**")
            st.json({
                **highlightly_status,
                "credential_configured": True,
                "opt_in_fallbacks_available": [
                    "missing supported match statistics",
                    "exact-fixture lineups",
                    "Sportmonks-verified recent result history",
                ],
                "enabled_by_default": False,
                "note": "Connection verified; each opt-in fallback is restricted to exact competition, season, fixture and team identity. Existing Sportmonks values remain authoritative; injury/availability inference is not enabled.",
            })
        except HighlightlyError as exc:
            st.warning(f"Highlightly connection could not be verified: {exc}")
        try:
            with SportmonksClient() as sportmonks_client:
                sportmonks_status = sportmonks_client.test_connection()
            st.write("**Sportmonks Football API v3 connection test**")
            st.json({
                **sportmonks_status,
                "credential_configured": True,
                "current_season_primary": "active; selected league and season are validated before collection and prediction",
            })
        except SportmonksError as exc:
            st.warning(f"Sportmonks connection could not be verified: {exc}")
        try:
            with LiveScoreFootballClient() as live_client:
                live_health = live_client.health()
                live_meta = live_client.meta()
                live_competitions = live_client.leagues(kind="club", available=True)
            st.write("**LiveScoreFootball service health**")
            st.json({"health": live_health, "metadata_assessment": assess_livescore_metadata(live_meta)})
            if int(season) > 2024:
                crosswalk_source = get_sm_leagues()
                crosswalk_provider = "sportmonks"
            else:
                crosswalk_source = leagues
                crosswalk_provider = "api_football"
            crosswalk = build_competition_crosswalk(
                crosswalk_source,
                live_competitions,
                requested_season=int(season),
                source_provider=crosswalk_provider,
            )
            st.write(f"**{crosswalk_provider.replace('_', ' ').title()} → LiveScoreFootball competition crosswalk**")
            st.caption("The missing-score fallback is opt-in and disabled by default. It requires exact competition/country identity, matching season, active stored data, fresh global and per-competition sync metadata, and a fresh event update timestamp plus exact completed Sportmonks fixture identity before a score can be used.")
            if crosswalk:
                st.dataframe([
                    {key: row.get(key) for key in (
                        "source_provider", "source_competition_id", "name", "country",
                        "livescore_slug", "livescore_season", "coverage_freshness",
                        "verified", "reason"
                    )}
                    for row in crosswalk
                ], use_container_width=True, hide_index=True)
            else:
                st.info("No competition crosswalk candidates were returned.")
        except LiveScoreFootballError as exc:
            st.warning(f"LiveScoreFootball could not be verified: {exc}")
    sportmonks_mode = int(season) > 2024
    selected_season_id = None
    if sportmonks_mode:
        try:
            sm_leagues = get_sm_leagues()
            sm_seasons = get_sm_seasons()
        except SportmonksError as exc:
            st.error(f"Sportmonks competition discovery failed: {exc}")
            st.stop()

        discovered_registry = build_discovered_competition_registry(
            sm_leagues, sm_seasons, provider="sportmonks"
        )
        registry_persistence = {
            "status": "not_configured",
            "records_discovered": len(discovered_registry),
            "records_registered": 0,
            "prediction_ready": 0,
        }
        if PROVIDER_DATABASE_URL and discovered_registry:
            try:
                registered_count = save_discovered_competition_registry(
                    PROVIDER_DATABASE_URL, records=discovered_registry
                )
                registered_rows = load_competition_registry(
                    PROVIDER_DATABASE_URL, provider="sportmonks", limit=5000
                )
                registry_persistence = {
                    "status": "available",
                    "records_discovered": len(discovered_registry),
                    "records_registered": registered_count,
                    "records_in_registry": len(registered_rows),
                    "prediction_ready": sum(bool(row.get("prediction_ready")) for row in registered_rows),
                    "identity_policy": "Provider IDs remain namespaced; no cross-provider ID equality or name-only linking.",
                }
            except Exception as registry_error:
                registry_persistence = {
                    "status": "unavailable",
                    "records_discovered": len(discovered_registry),
                    "records_registered": 0,
                    "prediction_ready": 0,
                    "error_type": type(registry_error).__name__,
                    "note": "Live provider discovery remains available; persistent registration will retry on a later run.",
                }
        elif not PROVIDER_DATABASE_URL:
            registry_persistence["note"] = "Configure PROVIDER_DATABASE_URL to persist discovered competition-season registrations."
        with st.expander("Dynamic competition discovery and registration", expanded=False):
            st.caption(
                "The provider catalogue is paired only through its own exact league_id → season_id relationship. "
                "Registration records discovery, not verified cross-provider identity or prediction readiness."
            )
            st.json(registry_persistence)
            display_registry = [
                row for row in discovered_registry
                if (
                    str(row.get("season_start") or "")[:4] == str(int(season))
                    or str(row.get("season_name") or "").startswith(str(int(season)))
                )
            ]
            if display_registry:
                st.dataframe([
                    {
                        "competition": row["competition_name"],
                        "country": row["country"],
                        "season": row["season_name"],
                        "provider": row["provider"],
                        "provider_competition_id": row["provider_competition_id"],
                        "provider_season_id": row["provider_season_id"],
                        "crosswalk": row["crosswalk_status"],
                        "prediction_ready": row["prediction_ready"],
                    }
                    for row in discovered_registry
                ], use_container_width=True, hide_index=True)
        coverage_report = build_league_coverage_dashboard(
            discovered_registry, provider_readiness()
        )
        coverage_year_rows = [
            row for row in coverage_report["competitions"]
            if (
                str(row.get("season_start") or "")[:4] == str(int(season))
                or str(row.get("season_name") or "").startswith(str(int(season)))
            )
        ]
        coverage_year_summary = {
            "discovered": len(coverage_year_rows),
            "supported": sum(bool(row.get("supported")) for row in coverage_year_rows),
            "incomplete": sum(bool(row.get("incomplete")) for row in coverage_year_rows),
            "prediction_ready": sum(bool(row.get("prediction_ready")) for row in coverage_year_rows),
        }
        with st.expander("League coverage dashboard", expanded=True):
            st.caption(
                "Coverage is scoped to the selected season. Supported means the discovered provider has an implemented adapter and configured credentials; incomplete means supported but not explicitly prediction-ready. No readiness is inferred from discovery alone."
            )
            coverage_columns = st.columns(4)
            for column, label in zip(
                coverage_columns, ("Discovered", "Supported", "Incomplete", "Prediction-ready")
            ):
                key = label.lower().replace("-", "_")
                with column:
                    st.metric(label, coverage_year_summary[key])
            if coverage_year_rows:
                st.dataframe([
                    {
                        "competition": row["competition_name"],
                        "country": row["country"],
                        "season": row["season_name"],
                        "provider": row["provider"],
                        "coverage_status": row["coverage_status"],
                        "supported": row["supported"],
                        "incomplete": row["incomplete"],
                        "prediction_ready": row["prediction_ready"],
                        "readiness_reason": row["readiness_reason"],
                    }
                    for row in coverage_year_rows
                ], use_container_width=True, hide_index=True)
            else:
                st.info("No competition-season records were discovered for the selected year.")
            st.caption(
                f"All-provider registry total: {coverage_report['summary']['discovered']} discovered · "
                f"{coverage_report['summary']['supported']} supported · "
                f"{coverage_report['summary']['incomplete']} incomplete · "
                f"{coverage_report['summary']['prediction_ready']} prediction-ready."
            )

        league_by_id = {int(row["id"]): row for row in sm_leagues if row.get("id") is not None}
        eligible_seasons = [
            row for row in sm_seasons
            if row.get("league_id") is not None
            and (str(row.get("starting_at") or "")[:4].isdigit()
                 and int(str(row.get("starting_at"))[:4]) == int(season)
                 or str(row.get("name") or "").startswith(str(int(season))))
        ]
        eligible_league_ids = {int(row["league_id"]) for row in eligible_seasons}
        league_options = {}
        for league_id_value in sorted(eligible_league_ids):
            league = league_by_id.get(league_id_value)
            if not league:
                continue
            country = league.get("country") or {}
            league_options[f"{league.get('name', 'Unknown league')} — {country.get('name', 'Unknown country')} (Sportmonks ID {league_id_value})"] = league_id_value
        if not league_options:
            st.warning(f"Sportmonks returned no covered competitions with a season starting in {int(season)}. This is a coverage result, not a reason to substitute another competition.")
            st.stop()
        selected_league = st.selectbox("Sportmonks competition", list(league_options))
        league_id = int(league_options[selected_league])
        matching_seasons = [row for row in eligible_seasons if int(row["league_id"]) == league_id]
        season_options = {
            f"{row.get('name') or row.get('starting_at')} (season ID {row['id']})": int(row["id"])
            for row in matching_seasons if row.get("id") is not None
        }
        if not season_options:
            st.warning("No exact Sportmonks season ID was found for this competition and start year.")
            st.stop()
        selected_season_label = st.selectbox("Verified season", list(season_options))
        selected_season_id = season_options[selected_season_label]
        try:
            team_rows = get_sm_teams(selected_season_id)
        except SportmonksError as exc:
            st.error(f"Sportmonks team coverage could not be loaded: {exc}")
            st.stop()
        team_map = {str(row.get("name")): row for row in team_rows if row.get("id") is not None and row.get("name")}
        st.caption(f"Sportmonks source mapping: league ID {league_id} → season ID {selected_season_id}. Team IDs are retained from the same provider.")

        if st.button(
            "Import selected Sportmonks season into central database",
            use_container_width=True,
            help="Imports the selected league, season, teams, fixtures and available statistics for each team’s ten most recent completed matches into CockroachDB. Existing records are updated safely; Neon is not touched."
        ):
            if not PROVIDER_DATABASE_URL:
                st.warning("Configure PROVIDER_DATABASE_URL before importing into the central database.")
            else:
                try:
                    selected_season_row = next(
                        row for row in matching_seasons
                        if int(row.get("id")) == int(selected_season_id)
                    )
                    selected_team_ids = tuple(sorted(
                        int(row["id"]) for row in team_rows if row.get("id") is not None
                    ))
                    with st.spinner("Collecting and importing the selected Sportmonks season..."):
                        print(
                            f"[Sportmonks] Season {selected_season_id}: import action entered; "
                            f"{len(selected_team_ids)} team IDs selected.",
                            flush=True,
                        )
                        season_fixtures = get_sm_fixtures(
                            int(selected_season_id), True, selected_team_ids
                        )
                        print(
                            f"[Sportmonks] Season {selected_season_id}: provider collection returned; "
                            f"starting CockroachDB import for {len(season_fixtures)} fixtures.",
                            flush=True,
                        )
                        import_started = time.monotonic()
                        import_status = st.empty()
                        import_status.info("Starting CockroachDB import...")
                        import_report = import_sportmonks_season(
                            PROVIDER_DATABASE_URL,
                            league=league_by_id[int(league_id)],
                            season=selected_season_row,
                            teams=team_rows,
                            fixtures=season_fixtures,
                            progress_callback=lambda message: import_status.info(f"**Import diagnostics:** {message}"),
                        )
                        import_status.success("Database import completed.")
                        print(
                            f"[Sportmonks] Season {selected_season_id}: CockroachDB import completed "
                            f"in {time.monotonic() - import_started:.2f}s.",
                            flush=True,
                        )
                        print(
                            f"[Sportmonks] Season {selected_season_id}: reading central table counts.",
                            flush=True,
                        )
                        current_counts = repository_table_counts(PROVIDER_DATABASE_URL)
                        print(
                            f"[Sportmonks] Season {selected_season_id}: central table counts returned.",
                            flush=True,
                        )
                    statistics_import_report = {
                        "generated_at": datetime.now(timezone.utc).isoformat(),
                        "season_id": int(selected_season_id),
                        "league": selected_league,
                        "teams_requested": len(selected_team_ids),
                        "fixtures_collected": len(season_fixtures),
                        "fixtures_with_statistics": sum(
                            bool(row.get("statistics"))
                            for row in season_fixtures if isinstance(row, dict)
                        ),
                        "statistics_rows_imported": import_report.get("upserted", {}).get("statistics", 0),
                        "central_statistics_table_rows": current_counts.get("football_fixture_statistics", 0),
                        "statistics_import_mode": "ten most recent completed fixtures per selected team",
                        "prediction_engine_modified": False,
                        "neon_prediction_ledger_modified": False,
                    }
                    st.success("Sportmonks season and available recent-match statistics imported into the central football database.")
                    st.json({
                        "import_report": import_report,
                        "statistics_report": statistics_import_report,
                        "central_table_counts": current_counts,
                    })
                    try:
                        statistics_archive = _upload_report_once(
                            "central_repository_statistics_import",
                            statistics_import_report,
                        )
                        if statistics_archive:
                            st.success("Statistics import report archived in GitHub.")
                            st.markdown(
                                f"[Latest report]({statistics_archive['latest_url']}) · "
                                f"[Timestamped archive]({statistics_archive['archive_url']})"
                            )
                        else:
                            st.caption("This unchanged statistics import report is already archived in GitHub.")
                    except Exception as report_error:
                        st.error(
                            "Statistics were imported, but the GitHub report upload failed: "
                            f"{type(report_error).__name__}. Check GITHUB_REPORT_TOKEN."
                        )
                except SportmonksError as exc:
                    st.error(f"Sportmonks season collection failed: {exc}")
                except Exception as exc:
                    st.error(
                        f"Central season import failed ({type(exc).__name__}). "
                        "No prediction ledger changes were made. Check the selected season data and CockroachDB."
                    )
    else:
        league_options = {f"{x['league']['name']} — {x.get('country',{}).get('name','')}": x['league']['id']
                          for x in leagues if x.get('league',{}).get('id')}
        if not league_options:
            st.warning("No competitions were returned for this season under the API-Football account.")
            st.stop()
        selected_league = st.selectbox("API-Football competition", list(league_options))
        league_id = int(league_options[selected_league])
        team_rows = get_teams(client, league_id, int(season))
        team_map = {x['team']['name']: x['team'] for x in team_rows if x.get('team',{}).get('id')}
    if len(team_map) < 2:
        st.warning("The selected provider returned fewer than two teams for this competition and season.")
        st.stop()
    selected_discovered_fixture_id = None
    selected_fixture_provider = None
    selected_fixture_row = None
    if sportmonks_mode:
        st.subheader("Search upcoming fixtures")
        st.caption(
            "Search the automatically collected fixture catalogue across competitions. "
            "Filter by competition and team, then select the exact provider-confirmed fixture. "
            "Only fixtures in the next seven days are shown."
        )
        if not DATABASE_URL:
            st.error(
                "Upcoming fixture search requires DATABASE_URL. "
                "Configure the Neon connection used for temporary fixture staging."
            )
            st.stop()
        fixture_search_term = st.text_input(
            "Search by home team, away team, competition or country",
            key="layer11_upcoming_fixture_search",
            placeholder="e.g. Arsenal, Barcelona, Premier League",
        )
        try:
            upcoming_fixture_rows = search_temporary_upcoming_fixtures(
                DATABASE_URL,
                search_term=fixture_search_term,
                window_days=7,
                limit=500,
            )
        except Exception as fixture_search_error:
            st.error(
                "Could not search the automatically collected fixture catalogue: "
                f"{type(fixture_search_error).__name__}. Check Neon DATABASE_URL connectivity."
            )
            st.stop()
        if not upcoming_fixture_rows:
            st.info(
                "No matching upcoming fixtures are currently stored across the collected competitions "
                "within the next seven days. Automatic collection runs every six hours; "
                "check the fixture-collection workflow and its Sportmonks, CockroachDB and Neon secrets."
            )
            st.stop()

        competition_options = sorted({
            f"{row.get('competition', 'Unknown competition')} — {row.get('country') or 'Country unknown'}"
            for row in upcoming_fixture_rows
        })
        selected_competition = st.selectbox(
            "Filter by competition",
            ["All competitions", *competition_options],
            key="layer11_fixture_competition_filter",
        )
        if selected_competition != "All competitions":
            upcoming_fixture_rows = [
                row for row in upcoming_fixture_rows
                if (
                    f"{row.get('competition', 'Unknown competition')} — "
                    f"{row.get('country') or 'Country unknown'}"
                ) == selected_competition
            ]
        if not upcoming_fixture_rows:
            st.info("No upcoming fixtures match this competition filter. Choose another competition or select All competitions.")
            st.stop()

        fixture_options = {}
        for fixture_row in upcoming_fixture_rows:
            kickoff_label = pd.to_datetime(
                fixture_row.get("starting_at"), utc=True, errors="coerce"
            )
            kickoff_text = (
                kickoff_label.strftime("%a %d %b %H:%M UTC")
                if not pd.isna(kickoff_label) else "Kickoff time unavailable"
            )
            fixture_label = (
                f"{fixture_row.get('home_team', 'Unknown home')} vs "
                f"{fixture_row.get('away_team', 'Unknown away')} · "
                f"{kickoff_text} · {fixture_row.get('competition', 'Unknown competition')} "
                f"· {fixture_row.get('fixture_id', 'unknown ID')}"
            )
            fixture_options[fixture_label] = fixture_row

        selected_fixture_label = st.selectbox(
            "Upcoming fixture",
            list(fixture_options),
            key="layer11_selected_upcoming_fixture",
        )
        selected_fixture_row = fixture_options[selected_fixture_label]
        selected_discovered_fixture_id = str(selected_fixture_row["fixture_id"])
        selected_fixture_provider = str(
            selected_fixture_row.get("source_provider") or "sportmonks"
        ).strip().casefold()
        # Resolve the exact competition-season from the selected staged fixture,
        # rather than relying on the unrelated catalogue defaults above.
        try:
            league_id = int(str(selected_fixture_row["league_id"]).rsplit(":", 1)[-1])
            selected_season_id = int(str(selected_fixture_row["season_id"]).rsplit(":", 1)[-1])
            team_rows = get_sm_teams(selected_season_id)
        except (KeyError, TypeError, ValueError, SportmonksError) as fixture_context_error:
            st.error(
                "The selected fixture's competition or season could not be resolved "
                f"from Sportmonks ({type(fixture_context_error).__name__}). Refresh fixture collection before predicting."
            )
            st.stop()
        team_map = {
            str(row.get("name")): row
            for row in team_rows
            if row.get("id") is not None and row.get("name")
        }
        selected_competition_name = str(selected_fixture_row.get("competition") or "Unknown competition")
        selected_country_value = str(selected_fixture_row.get("country") or "")
        selected_league = (
            f"{selected_competition_name} — {selected_country_value}"
            if selected_country_value else selected_competition_name
        )
        season_label = str(selected_fixture_row.get("season_name") or "").strip()
        season_start_year = season_label[:4]
        if season_start_year.isdigit():
            season = int(season_start_year)
        selected_home_provider_id = str(selected_fixture_row["home_team_id"]).rsplit(":", 1)[-1]
        selected_away_provider_id = str(selected_fixture_row["away_team_id"]).rsplit(":", 1)[-1]
        home_name = next(
            (
                name for name, team in team_map.items()
                if str(team.get("id")) == selected_home_provider_id
            ),
            None,
        )
        away_name = next(
            (
                name for name, team in team_map.items()
                if str(team.get("id")) == selected_away_provider_id
            ),
            None,
        )
        if not home_name or not away_name or home_name == away_name:
            st.error(
                "The selected fixture's team IDs do not match the selected Sportmonks "
                "season roster. Refresh the fixture collection before predicting."
            )
            st.stop()
        st.caption(
            f"Selected provider fixture: {selected_discovered_fixture_id}. "
            "Team selection is locked to the provider-confirmed home/away pairing."
        )
    else:
        st.caption(
            "Historical API-Football seasons use the legacy team selectors; "
            "automatic upcoming-fixture search is for current Sportmonks seasons."
        )
        c1, c2 = st.columns(2)
        with c1:
            home_name = st.selectbox("Home team", list(team_map))
        with c2:
            away_name = st.selectbox(
                "Away team", [x for x in team_map if x != home_name]
            )
    with st.expander("Opta Supercomputer benchmark (optional)"):
        st.caption("Enter published Opta Analyst match probabilities as a separate benchmark. Do not treat Opta as ground truth or copy market odds into these fields.")
        record_opta_benchmark = st.checkbox("Record Opta probabilities for this fixture", value=False)
        opta_home = opta_draw = opta_away = None
        opta_source_url = ""
        if record_opta_benchmark:
            oc1, oc2, oc3 = st.columns(3)
            with oc1:
                opta_home = st.number_input("Opta home win %", min_value=0.0, max_value=100.0, value=None, placeholder="Unknown", key="opta_home")
            with oc2:
                opta_draw = st.number_input("Opta draw %", min_value=0.0, max_value=100.0, value=None, placeholder="Unknown", key="opta_draw")
            with oc3:
                opta_away = st.number_input("Opta away win %", min_value=0.0, max_value=100.0, value=None, placeholder="Unknown", key="opta_away")
            opta_source_url = st.text_input("Opta Analyst source URL", placeholder="Paste the public match-prediction article URL", key="opta_source_url")
            if all(value is not None for value in (opta_home, opta_draw, opta_away)):
                if abs(opta_home + opta_draw + opta_away - 100.0) > 0.6:
                    st.warning("Opta probabilities must sum to 100%. They will not be saved until corrected.")
                elif not opta_source_url.strip():
                    st.warning("Add the Opta Analyst source URL so this benchmark can be audited.")
    # TVD inputs are collected before the action button so Streamlit reruns retain them.
    use_tvd = st.checkbox("Use manually evidenced TVD ratings instead of automatic statistical TVD", value=False)
    tvd_profiles = None
    if use_tvd:
        st.info("Enter evidence-backed scores only. Blank fields remain unknown and are excluded.")
        vulnerabilities = ["space_behind","press_resistance","aerial_defence","transition_recovery","central_compactness","wide_defending","central_penetration"]
        weapons = ["pace_through_balls","pressing_intensity","aerial_threat","counterattack_threat","midfield_overloads","wing_threat","between_lines_threat"]
        def profile_inputs(name, prefix):
            profile={"name":name,"vulnerabilities":{},"weapons":{}}
            confidence=st.slider(f"{name} TVD evidence confidence",0,100,60,5,key=f"{prefix}_conf")
            left,right=st.columns(2)
            with left:
                st.markdown("**Defensive vulnerabilities**")
                for key in vulnerabilities:
                    value = st.number_input(
                        f"{key}", min_value=0, max_value=100, value=None,
                        placeholder="Unknown", key=f"{prefix}_v_{key}"
                    )
                    if value is not None:
                        profile["vulnerabilities"][key] = {
                            "score": value, "confidence": confidence
                        }
            with right:
                st.markdown("**Attacking weapons**")
                for key in weapons:
                    value=st.number_input(f"{key}",min_value=0,max_value=100,value=None,placeholder="Unknown",key=f"{prefix}_w_{key}")
                    if value is not None: profile["weapons"][key]={"score":value,"confidence":confidence}
            return profile
        left,right=st.columns(2)
        with left: home_tvd=profile_inputs(home_name,"home")
        with right: away_tvd=profile_inputs(away_name,"away")
        tvd_profiles=(home_tvd,away_tvd)

    if st.button("Collect data and predict", type="primary", use_container_width=True):
        prediction_timing_started = time.perf_counter()
        prediction_stage_timings = {}
        prediction_stage_started = prediction_timing_started
        player_report = None
        selected_match_fixture = None
        prediction_fixture = None
        highlightly_enrichment = None
        corroboration = None
        with st.spinner("Collecting recent results, standings and available match statistics..."):
            if sportmonks_mode:
                def _timed_provider_collection(collection_fn, *collection_args):
                    collection_started = time.perf_counter()
                    try:
                        return (
                            collection_fn(*collection_args),
                            round(time.perf_counter() - collection_started, 3),
                            None,
                        )
                    except Exception as collection_error:
                        return (
                            None,
                            round(time.perf_counter() - collection_started, 3),
                            collection_error,
                        )

                fixture_team_ids = [
                    int(team_map[home_name]["id"]),
                    int(team_map[away_name]["id"]),
                ]
                # These provider reads are independent. Run them concurrently,
                # while keeping separate durations and the existing cached loaders.
                with ThreadPoolExecutor(max_workers=2) as provider_pool:
                    standings_future = provider_pool.submit(
                        _timed_provider_collection,
                        get_sm_standings,
                        selected_season_id,
                    )
                    fixtures_future = provider_pool.submit(
                        _timed_provider_collection,
                        get_sm_fixtures,
                        selected_season_id,
                        include_stats,
                        fixture_team_ids,
                    )
                    standings, standings_seconds, standings_error = standings_future.result()
                    fixtures, fixtures_seconds, fixtures_error = fixtures_future.result()

                prediction_stage_timings["standings_collection_seconds"] = standings_seconds
                prediction_stage_timings["live_fixture_collection_seconds"] = fixtures_seconds
                if standings_error is not None:
                    if isinstance(standings_error, SportmonksError):
                        st.error(f"Sportmonks standings collection failed: {standings_error}")
                        st.stop()
                    raise standings_error
                if fixtures_error is not None:
                    if isinstance(fixtures_error, SportmonksError):
                        st.error(f"Sportmonks fixture collection failed: {fixtures_error}")
                        st.stop()
                    raise fixtures_error
                # Fixture details are independent of repository history/profile construction.
                # Start the provider request now so it runs while the season snapshot and
                # both team profiles are being assembled.
                selected_match_diagnostic = diagnose_upcoming_match_fixture(
                    fixtures,
                    home_team_id=int(team_map[home_name]["id"]),
                    away_team_id=int(team_map[away_name]["id"]),
                    season_id=int(selected_season_id),
                )
                selected_match_fixture = selected_match_diagnostic["fixture"]
                if selected_discovered_fixture_id and selected_fixture_provider == "sportmonks":
                    expected_fixture_id = selected_discovered_fixture_id.rsplit(":", 1)[-1]
                    selected_match_fixture = next(
                        (row for row in fixtures if str(row.get("id")) == expected_fixture_id),
                        None,
                    )
                    if (
                        selected_match_fixture is None
                        or find_exact_match_fixture(
                            [selected_match_fixture],
                            home_team_id=int(team_map[home_name]["id"]),
                            away_team_id=int(team_map[away_name]["id"]),
                            season_id=int(selected_season_id),
                        ) is None
                    ):
                        st.error(
                            "The selected Sportmonks fixture is not present with the same exact "
                            "home/away teams and season in the live Sportmonks response. "
                            "Refresh automatic collection before predicting; the app will "
                            "not silently substitute another match."
                        )
                        st.stop()
                    selected_match_diagnostic["selected_fixture_id"] = selected_discovered_fixture_id
                    selected_match_diagnostic["selected_fixture_exact_match"] = True
                elif selected_discovered_fixture_id:
                    # Free-source fixture IDs are not Sportmonks event IDs. Use
                    # Sportmonks only as optional match-detail corroboration:
                    # exact canonical teams/season plus kickoff within five minutes.
                    corroborating_fixture = find_exact_match_fixture(
                        fixtures,
                        home_team_id=int(team_map[home_name]["id"]),
                        away_team_id=int(team_map[away_name]["id"]),
                        season_id=int(selected_season_id),
                    )
                    selected_kickoff = pd.to_datetime(
                        selected_fixture_row.get("starting_at"), utc=True, errors="coerce"
                    )
                    corroborating_kickoff = pd.to_datetime(
                        (corroborating_fixture or {}).get("starting_at"),
                        utc=True, errors="coerce",
                    )
                    kickoff_matches = (
                        not pd.isna(selected_kickoff)
                        and not pd.isna(corroborating_kickoff)
                        and abs((selected_kickoff - corroborating_kickoff).total_seconds()) <= 300
                    )
                    selected_match_fixture = corroborating_fixture if kickoff_matches else None
                    selected_match_diagnostic = {
                        "verified": bool(kickoff_matches),
                        "selected_fixture_id": selected_discovered_fixture_id,
                        "selected_fixture_provider": selected_fixture_provider,
                        "canonical_team_season_match": bool(corroborating_fixture),
                        "sportmonks_kickoff_corroborated_within_5_minutes": bool(kickoff_matches),
                        "sportmonks_fixture_id": (
                            str(corroborating_fixture.get("id")) if kickoff_matches else None
                        ),
                        "note": (
                            "Sportmonks corroborated the selected fixture; its match detail may enrich lineups and player availability."
                            if kickoff_matches else
                            "No exact Sportmonks kickoff corroboration was found. The selected provider fixture remains authoritative; Sportmonks lineup and player-availability enrichment will be unavailable."
                        ),
                    }
                with st.expander(
                    "Exact fixture verification diagnostics",
                    expanded=not selected_match_diagnostic["verified"],
                ):
                    st.json({
                        key: value
                        for key, value in selected_match_diagnostic.items()
                        if key != "fixture"
                    })
                fixture_detail_executor = None
                fixture_detail_future = None
                squad_future_by_side = {}
                if selected_match_fixture:
                    def _fetch_selected_fixture_detail():
                        detail_started = time.perf_counter()
                        detail_payload = get_sm_fixture_detail(
                            selected_match_fixture["id"],
                            "participants;state;lineups.details.type;formations;sidelined.player;sidelined.type;sidelined.sideline",
                            ttl_seconds=300,
                        )
                        return detail_payload, round(time.perf_counter() - detail_started, 3)

                    fixture_detail_executor = ThreadPoolExecutor(max_workers=3)
                    fixture_detail_future = fixture_detail_executor.submit(
                        _fetch_selected_fixture_detail
                    )
                    for side, selected_team_name in (("home", home_name), ("away", away_name)):
                        squad_future_by_side[side] = fixture_detail_executor.submit(
                            _timed_provider_collection,
                            get_sm_extended_squad_by_team,
                            selected_season_id,
                            int(team_map[selected_team_name]["id"]),
                        )

                prediction_stage_started = time.perf_counter()
                repository_profile_report = {
                    "generated_at": datetime.now(timezone.utc).isoformat(),
                    "season_id": int(selected_season_id),
                    "home_team": home_name,
                    "away_team": away_name,
                    "profiles": {},
                    "prediction_engine_modified": False,
                    "neon_prediction_ledger_modified": False,
                }

                repository_profiles = {}
                repository_profiles_error = None
                try:
                    if not PROVIDER_DATABASE_URL:
                        raise ValueError("PROVIDER_DATABASE_URL is required for central repository history.")
                    database_fingerprint = hashlib.sha256(
                        PROVIDER_DATABASE_URL.encode("utf-8")
                    ).hexdigest()
                    season_snapshot = _cached_repository_season_snapshot(
                        database_fingerprint,
                        f"sportmonks:{int(selected_season_id)}",
                    )
                    repository_profiles = collect_repository_team_profiles(
                        PROVIDER_DATABASE_URL,
                        [
                            f"sportmonks:{int(team_map[home_name]['id'])}",
                            f"sportmonks:{int(team_map[away_name]['id'])}",
                        ],
                        f"sportmonks:{int(selected_season_id)}",
                        standings,
                        season_snapshot=season_snapshot,
                    )
                except Exception as shared_repository_error:
                    repository_profiles_error = shared_repository_error
                prediction_stage_timings["season_snapshot_and_shared_profile_build_seconds"] = round(time.perf_counter() - prediction_stage_started, 3)
                prediction_stage_started = time.perf_counter()

                def _load_team_profile_with_repository(team_name):
                    provider_team = team_map[team_name]
                    try:
                        if repository_profiles_error is not None:
                            raise repository_profiles_error
                        profile = repository_profiles[
                            f"sportmonks:{int(provider_team['id'])}"
                        ]
                        # Keep CockroachDB as the prediction-history source, but
                        # rebuild missing automatic TVD evidence from the already
                        # collected live Sportmonks fixture payloads. This fallback
                        # supplies TVD only; it does not replace repository history.
                        if not isinstance(profile.get("tactical_evidence"), dict):
                            try:
                                tactical_fallback_profile = collect_sportmonks_team_profile(
                                    provider_team, selected_season_id, fixtures, standings
                                )
                                tactical_fallback_evidence = tactical_fallback_profile.get(
                                    "tactical_evidence"
                                )
                                if isinstance(tactical_fallback_evidence, dict):
                                    profile["tactical_evidence"] = tactical_fallback_evidence
                                    profile.setdefault("data_quality", {})[
                                        "tactical_evidence_source"
                                    ] = "live_sportmonks_fixture_statistics_fallback"
                                else:
                                    profile["tactical_evidence_error"] = (
                                        "Live Sportmonks fallback returned no tactical evidence object."
                                    )
                            except Exception as tactical_error:
                                profile["tactical_evidence_error"] = (
                                    f"{type(tactical_error).__name__}: {tactical_error}"
                                )
                        if len(profile.get("matches") or []) < 5:
                            raise ValueError(
                                f"Central repository returned only {len(profile.get('matches') or [])} "
                                "verified completed matches; at least 5 are required."
                            )
                        repository_profile_report["profiles"][team_name] = {
                            "source": "cockroachdb_central_repository",
                            "completed_matches": len(profile.get("matches") or []),
                            "repository_fixture_rows": profile.get("data_quality", {}).get(
                                "repository_fixture_rows", 0
                            ),
                            "fallback_used": False,
                        }
                        return profile
                    except Exception as repository_error:
                        profile = collect_sportmonks_team_profile(
                            provider_team, selected_season_id, fixtures, standings
                        )
                        repository_profile_report["profiles"][team_name] = {
                            "source": "live_sportmonks_fallback",
                            "completed_matches": len(profile.get("matches") or []),
                            "fallback_used": True,
                            "fallback_reason": str(repository_error),
                        }
                        return profile

                home = _load_team_profile_with_repository(home_name)
                away = _load_team_profile_with_repository(away_name)

                try:
                    repository_profile_archive = _upload_report_once(
                        "central_repository_prediction_inputs",
                        repository_profile_report,
                    )
                    if repository_profile_archive:
                        st.caption(
                            "Prediction input-source report archived in GitHub: "
                            f"[latest]({repository_profile_archive['latest_url']}) · "
                            f"[archive]({repository_profile_archive['archive_url']})"
                        )
                except Exception as report_error:
                    st.error(
                        "Prediction input-source report could not be uploaded to GitHub: "
                        f"{report_error}"
                    )

                # Upload only non-sensitive provider cache metadata after a prediction run.
                cache_events = st.session_state.get("_provider_cache_telemetry_events", [])
                uploaded_count = int(st.session_state.get("_provider_cache_telemetry_uploaded_count", 0))
                pending_cache_events = cache_events[uploaded_count:]
                if pending_cache_events:
                    try:
                        cache_report = {
                            "event_count": len(pending_cache_events),
                            "events": pending_cache_events,
                            "privacy_note": "Only provider/resource names, outcomes, timestamps, durations, row counts and error types. No cache keys, request parameters, payloads, team names, credentials or prediction data.",
                        }
                        cache_archive = _upload_report_once("provider_cache_telemetry", cache_report)
                        if cache_archive:
                            st.caption(
                                "Provider cache telemetry archived in GitHub: "
                                f"[latest]({cache_archive['latest_url']}) · "
                                f"[archive]({cache_archive['archive_url']})"
                            )
                        st.session_state["_provider_cache_telemetry_uploaded_count"] = len(cache_events)
                    except Exception as telemetry_error:
                        st.warning(
                            "Provider cache telemetry could not be uploaded to GitHub: "
                            f"{type(telemetry_error).__name__}. It will be retried on a later run."
                        )

                # Ledger identity uses the closest exact pairing in this season,
                # including live/completed fixtures. Lineup enrichment stays upcoming-only.
                if selected_discovered_fixture_id and selected_fixture_provider == "sportmonks":
                    prediction_fixture = selected_match_fixture
                elif selected_discovered_fixture_id:
                    # Keep the selected source's fixture identity in the ledger.
                    # A corroborating Sportmonks event is used only for optional
                    # match-detail enrichment and is never substituted as the pick.
                    prediction_fixture = {
                        "id": selected_discovered_fixture_id,
                        "starting_at": selected_fixture_row.get("starting_at"),
                        "status": selected_fixture_row.get("status") or "scheduled",
                        "source_provider": selected_fixture_provider,
                    }
                else:
                    prediction_fixture = find_exact_match_fixture(
                        fixtures,
                        home_team_id=int(team_map[home_name]["id"]),
                        away_team_id=int(team_map[away_name]["id"]),
                        season_id=int(selected_season_id),
                    )
                fixture_detail_processing_started = time.perf_counter()
                fixture_detail_fetch_seconds = 0.0
                squad_enrichment_seconds = 0.0
                squad_fetch_diagnostics = {}
                if selected_match_fixture:
                    try:
                        match_detail, fixture_detail_fetch_seconds = fixture_detail_future.result()
                        if match_detail:
                            selected_match_fixture["fixture_details_fetched_at"] = datetime.now(timezone.utc).isoformat()
                            match_details = extract_sportmonks_match_details(
                                match_detail,
                                home_team_id=int(team_map[home_name]["id"]),
                                away_team_id=int(team_map[away_name]["id"]),
                                season_id=int(selected_season_id),
                                expected_fixture_id=selected_match_fixture.get("id"),
                            )
                            home["lineups"] = match_details["teams"]["home"]
                            away["lineups"] = match_details["teams"]["away"]
                            home["availability"] = match_details["availability"]["home"]
                            away["availability"] = match_details["availability"]["away"]
                        else:
                            st.info("Sportmonks returned no detail record for the exact selected fixture; lineups and player availability remain unknown.")
                    except Exception as exc:
                        st.warning(f"Fixture-specific Sportmonks lineups/sidelined data unavailable: {exc}. Prediction inputs remain unchanged.")
                    for side, selected_team_name in (("home", home_name), ("away", away_name)):
                        try:
                            squad_rows, squad_seconds, squad_error = squad_future_by_side[side].result()
                            squad_enrichment_seconds = max(squad_enrichment_seconds, float(squad_seconds or 0.0))
                            squad_fetch_diagnostics[selected_team_name] = {
                                "status": "error" if squad_error else "retrieved",
                                "rows_returned": len(squad_rows or []) if not squad_error else 0,
                                "elapsed_seconds": squad_seconds,
                                "error": str(squad_error) if squad_error else None,
                            }
                            if squad_error:
                                st.warning(f"Season squad data for {selected_team_name} is unavailable: {squad_error}. Player availability remains unknown.")
                                continue
                            profile = home if side == "home" else away
                            existing_availability = profile.get("availability") or {}
                            profile["availability"] = build_sportmonks_availability_evidence(
                                squad_rows=squad_rows,
                                sidelined_rows=existing_availability.get("reported_sidelined"),
                                sidelined_feed_available=existing_availability.get("sidelined_feed_available") is True,
                                team_id=int(team_map[selected_team_name]["id"]),
                                season_id=int(selected_season_id),
                                fixture_id=selected_match_fixture.get("id"),
                                kickoff=selected_match_fixture.get("starting_at"),
                            )
                            availability_evidence = profile["availability"]
                            squad_fetch_diagnostics[selected_team_name].update({
                                "roster_complete": availability_evidence.get("roster_complete"),
                                "players_assessed": availability_evidence.get("players_assessed", 0),
                                "current_squad_players": availability_evidence.get("current_squad_rows_seen", 0),
                                "matching_team_season_statistics_rows": availability_evidence.get("matching_team_season_statistics_rows", 0),
                                "players_without_season_statistics": availability_evidence.get("players_without_season_statistics", []),
                                "players_with_multiple_season_statistics_rows": availability_evidence.get("players_with_multiple_season_statistics_rows", []),
                                "players_with_minutes_detail": availability_evidence.get("players_with_minutes_detail", 0),
                                "players_with_zero_minutes_inferred": availability_evidence.get("players_with_zero_minutes_inferred", []),
                                "minutes_type_ids_seen": availability_evidence.get("minutes_type_ids_seen", []),
                                "players_missing_minutes_detail": availability_evidence.get("players_missing_minutes_detail", []),
                                "player_statistic_values": availability_evidence.get("player_statistic_values", []),
                                "sample_detail_shapes": availability_evidence.get("sample_detail_shapes", []),
                                "reason": availability_evidence.get("reason"),
                            })
                        except Exception as squad_exc:
                            squad_fetch_diagnostics[selected_team_name] = {
                                "status": "error",
                                "rows_returned": 0,
                                "error": f"{type(squad_exc).__name__}: {squad_exc}",
                            }
                            st.warning(f"Season squad enrichment for {selected_team_name} failed: {squad_exc}. Player availability remains unknown.")
                    if fixture_detail_executor is not None:
                        fixture_detail_executor.shutdown(wait=True)
                else:
                    fixture_detail_fetch_seconds = 0.0
                    st.info("No exact upcoming Sportmonks fixture was found for this home/away pairing. Lineups and player availability remain unknown.")
                prediction_stage_timings["fixture_detail_enrichment_seconds"] = round(
                    float(fixture_detail_fetch_seconds)
                    + time.perf_counter() - fixture_detail_processing_started,
                    3,
                )
                prediction_stage_timings["squad_enrichment_seconds"] = round(
                    squad_enrichment_seconds, 3
                )
                prediction_stage_started = time.perf_counter()
                livescore_fallback_report = None

                if cross_check_recent_results or use_verified_result_history_fallback or cross_check_highlightly_details or cross_check_highlightly_players or use_highlightly_statistics_fallback or use_highlightly_lineups_fallback:
                    selected_league_row = league_by_id.get(league_id, {})
                    selected_country = selected_league_row.get("country") or {}
                    selected_country_name = selected_country.get("name") if isinstance(selected_country, dict) else str(selected_country or "")
                    hl_client = ninjas_client = None
                    corroboration_errors = {}
                    if highlightly_use_allowed:
                        try:
                            hl_client = _new_cached_highlightly_client()
                        except HighlightlyError as exc:
                            corroboration_errors["highlightly"] = str(exc)
                    if api_ninjas_use_allowed and (
                        cross_check_recent_results or use_verified_result_history_fallback
                    ):
                        try:
                            ninjas_client = APINinjasClient()
                        except APINinjasError as exc:
                            corroboration_errors["api_ninjas"] = str(exc)

                    # Cache raw optional-provider responses separately from prediction data.
                    if hl_client is not None:
                        _install_optional_provider_cache(hl_client, "highlightly", "_get", ttl_seconds=300)
                    if ninjas_client is not None:
                        _install_optional_provider_cache(ninjas_client, "api_ninjas", "_request", ttl_seconds=300)

                    corroboration = None
                    highlightly_enrichment = None
                    try:
                        if cross_check_recent_results or use_verified_result_history_fallback:
                            corroboration = collect_recent_result_corroboration(
                                sportmonks_fixtures=fixtures,
                                competition=str(selected_league_row.get("name") or selected_league),
                                country=selected_country_name,
                                season=int(season),
                                sportmonks_season_id=int(selected_season_id),
                                home_team_name=home_name,
                                away_team_name=away_name,
                                highlightly_client=hl_client,
                                highlightly_client_factory=(
                                    _new_cached_highlightly_client if highlightly_use_allowed else None
                                ),
                                api_ninjas_client=ninjas_client,
                                api_ninjas_client_factory=(
                                    _new_cached_api_ninjas_client if api_ninjas_use_allowed else None
                                ),
                            )
                            corroboration["errors"].update(corroboration_errors)

                            # Target each unmatched secondary-provider result by its UTC calendar date.
                            # The verifier remains fail-closed; a separate opt-in step below may
                            # append only one exact completed Sportmonks result with an agreeing
                            # Highlightly or API Ninjas score. Unverified candidates remain diagnostic-only.
                            candidate_rows = []
                            seen_candidate_keys = set()
                            for team_report in (corroboration.get("team_history_coverage") or {}).values():
                                candidate_sources = (
                                    ("highlightly", team_report.get("unmatched_completed_candidates") or [], "highlightly_match_id"),
                                    ("api_ninjas", team_report.get("api_ninjas_unmatched_candidates") or [], "api_ninjas_match_id"),
                                )
                                for candidate_provider, provider_candidates, id_field in candidate_sources:
                                    for raw_candidate in provider_candidates:
                                        candidate = dict(raw_candidate)
                                        candidate["candidate_provider"] = candidate_provider
                                        source_id = str(candidate.get(id_field) or "")
                                        candidate_key = (
                                            f"{candidate_provider}:{source_id}"
                                            if source_id
                                            else "|".join((
                                                candidate_provider,
                                                str(candidate.get("kickoff_utc") or ""),
                                                str(candidate.get("home") or ""),
                                                str(candidate.get("away") or ""),
                                            ))
                                        )
                                        if candidate_key not in seen_candidate_keys:
                                            seen_candidate_keys.add(candidate_key)
                                            candidate_rows.append(candidate)

                            candidate_verification = []
                            candidate_verification_diagnostics = {
                                "candidates_checked": len(candidate_rows),
                                "selected_season_fixture_date_hits": 0,
                                "targeted_date_endpoint_requests": 0,
                                "targeted_date_endpoint_cache_hits": 0,
                                "targeted_date_endpoint_limit_reached": 0,
                                "max_targeted_date_endpoint_requests": 10,
                                "verified_from_selected_season_fixtures": 0,
                                "verified_from_targeted_date_endpoint": 0,
                            }
                            candidate_verification_started = time.perf_counter()
                            targeted_date_fixtures_cache = {}
                            if candidate_rows:
                                try:
                                    with SportmonksClient() as verifier_client:
                                        for candidate in candidate_rows:
                                            try:
                                                candidate_kickoff = datetime.fromisoformat(
                                                    str(candidate.get("kickoff_utc")).replace("Z", "+00:00")
                                                )
                                                if candidate_kickoff.tzinfo is None:
                                                    candidate_kickoff = candidate_kickoff.replace(tzinfo=timezone.utc)
                                                candidate_date = candidate_kickoff.astimezone(timezone.utc).date().isoformat()
                                            except (TypeError, ValueError):
                                                candidate_verification.append({
                                                    "highlightly_match_id": candidate.get("highlightly_match_id"),
                                                    "verification_status": "invalid_highlightly_kickoff",
                                                })
                                                continue

                                            # Reuse the complete selected-season fixture collection first.
                                            # Only call the date endpoint when that collection cannot verify
                                            # the candidate, avoiding repeated network requests for fixtures
                                            # already fetched during the main data-collection stage.
                                            date_fixtures = fixtures_for_utc_date(
                                                fixtures or [], candidate_date
                                            )
                                            verification_source = "selected_season_fixture_collection"
                                            if date_fixtures:
                                                candidate_verification_diagnostics["selected_season_fixture_date_hits"] += 1

                                            def resolve_candidate_identity(candidate_team_name, resolution_fixtures):
                                                target_name = normalize_team_name(candidate_team_name or "")
                                                matches = [
                                                    row for name, row in team_map.items()
                                                    if normalize_team_name(name) == target_name
                                                ]
                                                if len(matches) == 1:
                                                    return {
                                                        "team_id": int(matches[0]["id"]),
                                                        "status": "exact_name_resolved_from_selected_season_team_list",
                                                        "matched_provider_names": [str(matches[0].get("name") or "")],
                                                    }
                                                return resolve_candidate_team_id(
                                                    candidate_team_name,
                                                    resolution_fixtures,
                                                )

                                            def verify_candidate(candidate_fixtures, source):
                                                candidate_team_mapping = {
                                                    str(candidate.get("home") or ""): resolve_candidate_identity(
                                                        candidate.get("home"), candidate_fixtures
                                                    ),
                                                    str(candidate.get("away") or ""): resolve_candidate_identity(
                                                        candidate.get("away"), candidate_fixtures
                                                    ),
                                                }
                                                result = verify_highlightly_candidate(
                                                    candidate,
                                                    candidate_fixtures,
                                                    season_id=int(selected_season_id),
                                                    league_id=int(league_id),
                                                    home_team_id=candidate_team_mapping[str(candidate.get("home") or "")]["team_id"],
                                                    away_team_id=candidate_team_mapping[str(candidate.get("away") or "")]["team_id"],
                                                )
                                                result["team_mapping_details"] = candidate_team_mapping
                                                result["verification_source"] = source
                                                result["verification_completed_at"] = datetime.now(timezone.utc).isoformat()
                                                return result

                                            report = verify_candidate(
                                                date_fixtures, verification_source
                                            ) if date_fixtures else {
                                                "highlightly_match_id": candidate.get("highlightly_match_id"),
                                                "verification_status": "no_selected_season_fixture_for_candidate_date",
                                                "verification_source": verification_source,
                                            }

                                            # Reuse one targeted Sportmonks date response across providers
                                            # and teams. Cap unique-date requests to protect latency and quota.
                                            if report.get("verification_status") != "exact_fixture_and_score_agree":
                                                if candidate_date in targeted_date_fixtures_cache:
                                                    targeted_fixtures = targeted_date_fixtures_cache[candidate_date]
                                                    candidate_verification_diagnostics["targeted_date_endpoint_cache_hits"] += 1
                                                elif candidate_verification_diagnostics["targeted_date_endpoint_requests"] < candidate_verification_diagnostics["max_targeted_date_endpoint_requests"]:
                                                    targeted_fixtures = get_sm_fixtures_between(
                                                        candidate_date,
                                                        candidate_date,
                                                        "participants;state;scores",
                                                        ttl_seconds=300,
                                                    ) or []
                                                    targeted_date_fixtures_cache[candidate_date] = targeted_fixtures
                                                    candidate_verification_diagnostics["targeted_date_endpoint_requests"] += 1
                                                else:
                                                    targeted_fixtures = None
                                                    candidate_verification_diagnostics["targeted_date_endpoint_limit_reached"] += 1

                                                if targeted_fixtures:
                                                    targeted_report = verify_candidate(
                                                        targeted_fixtures,
                                                        "targeted_date_endpoint_fallback",
                                                    )
                                                    targeted_report["sportmonks_request_metadata"] = dict(
                                                        verifier_client.last_metadata or {}
                                                    )
                                                    if targeted_report.get("verification_status") == "exact_fixture_and_score_agree":
                                                        targeted_report["selected_season_fixture_collection_verification"] = report
                                                        report = targeted_report
                                                    else:
                                                        report["targeted_date_endpoint_fallback"] = targeted_report
                                                elif targeted_fixtures is None:
                                                    report["targeted_date_endpoint_fallback"] = {
                                                        "verification_status": "targeted_date_request_limit_reached",
                                                        "verification_source": "targeted_date_endpoint_fallback",
                                                    }
                                                else:
                                                    report["targeted_date_endpoint_fallback"] = {
                                                        "verification_status": "no_fixtures_returned",
                                                        "verification_source": "targeted_date_endpoint_fallback",
                                                        "sportmonks_request_metadata": dict(
                                                            verifier_client.last_metadata or {}
                                                        ),
                                                    }

                                            if report.get("verification_status") == "exact_fixture_and_score_agree":
                                                if str(report.get("verification_source") or "").startswith("selected_season_fixture_collection"):
                                                    candidate_verification_diagnostics["verified_from_selected_season_fixtures"] += 1
                                                else:
                                                    candidate_verification_diagnostics["verified_from_targeted_date_endpoint"] += 1
                                            candidate_verification.append(report)
                                except SportmonksError as exc:
                                    corroboration["errors"]["sportmonks_candidate_verification"] = str(exc)
                            candidate_verification_diagnostics["elapsed_seconds"] = round(
                                time.perf_counter() - candidate_verification_started, 3
                            )
                            corroboration["candidate_verification"] = candidate_verification
                            corroboration["candidate_verification_diagnostics"] = candidate_verification_diagnostics
                            if use_verified_result_history_fallback:
                                try:
                                    corroboration["layer2_history_fallback"] = (
                                        apply_verified_result_candidates_to_profiles(
                                            [home, away],
                                            candidate_verification,
                                            expected_season_id=int(selected_season_id),
                                        )
                                    )
                                except Exception as fallback_error:
                                    corroboration["layer2_history_fallback"] = {
                                        "status": "error",
                                        "error_type": type(fallback_error).__name__,
                                        "profiles_changed": False,
                                    }

                        if cross_check_highlightly_details or cross_check_highlightly_players or use_highlightly_statistics_fallback or use_highlightly_lineups_fallback:
                            if hl_client is None:
                                corroboration_errors["highlightly_details"] = corroboration_errors.get(
                                    "highlightly", "Highlightly client unavailable."
                                )
                            else:
                                highlightly_enrichment = collect_highlightly_match_enrichment(
                                    client=hl_client,
                                    sportmonks_fixtures=fixtures,
                                    competition=str(selected_league_row.get("name") or selected_league),
                                    country=selected_country_name,
                                    season=int(season),
                                    home_team_name=home_name,
                                    away_team_name=away_name,
                                    selected_upcoming_fixture=(
                                        selected_match_fixture
                                        if cross_check_highlightly_details or cross_check_highlightly_players or use_highlightly_lineups_fallback
                                        else None
                                    ),
                                    history_per_team=(
                                        10
                                        if cross_check_highlightly_details or use_highlightly_statistics_fallback
                                        else 0
                                    ),
                                )
                                if use_highlightly_statistics_fallback:
                                    fallback_report = apply_highlightly_statistics_fallback(
                                        [home, away], highlightly_enrichment
                                    )
                                    highlightly_enrichment["layer2_fallback"] = fallback_report
                                    highlightly_enrichment["note"] = (
                                        "Opt-in Layer 2 fallback was requested. Only exact-match missing "
                                        "statistics may be filled from Highlightly; Sportmonks values remain "
                                        "authoritative, and TVD tactical_evidence is unchanged."
                                    )
                                if use_highlightly_lineups_fallback:
                                    lineup_fallback_report = apply_highlightly_lineups_fallback(
                                        [home, away],
                                        highlightly_enrichment,
                                        expected_fixture_id=(
                                            selected_match_fixture.get("id")
                                            if selected_match_fixture else None
                                        ),
                                    )
                                    highlightly_enrichment["layer2_lineup_fallback"] = lineup_fallback_report
                    except Exception as exc:
                        st.warning(f"Optional Highlightly enrichment could not be completed: {exc}. Sportmonks prediction inputs remain unchanged.")
                    finally:
                        if hl_client is not None:
                            hl_client.close()
                        if ninjas_client is not None:
                            ninjas_client.close()

                    if cross_check_recent_results or use_verified_result_history_fallback:
                        if corroboration is not None:
                            st.subheader("Layer 3 — provider reliability")
                            st.caption(
                                "Reliability is measured against the selected season's primary provider "
                                "using exact-identity, freshness-eligible full-time score pairs. "
                                "At least 30 paired fixtures are required before a descriptive score is shown. "
                                "These diagnostics do not change provider priority or prediction inputs."
                            )
                            with st.expander("Provider reliability evidence", expanded=True):
                                history_status = (source_reliability_report.get("history") or {}).get("persistence_status")
                                if history_status == "available":
                                    history = source_reliability_report["history"]
                                    st.caption(
                                        f"Rolling 90-day history: {history.get('unique_fixture_observations', 0)} unique exact fixtures "
                                        f"across {history.get('collection_runs_loaded', 0)} saved collection runs. "
                                        "Repeated fixtures are deduplicated before calculating agreement."
                                    )
                                elif history_status == "unavailable":
                                    st.warning("Persistent reliability history is temporarily unavailable; the report below uses this collection run only.")
                                else:
                                    st.caption("Reliability history accumulates only when exact cross-provider fixture comparisons are available.")
                                st.json(source_reliability_report)

                            st.subheader("Independent result corroboration")
                            st.caption(
                                "Only exact competition/season/team/kickoff matches are considered. "
                                + (
                                    "When enabled, only exact completed Sportmonks results with an agreeing Highlightly or API Ninjas score are added to recent form/goals; match statistics and TVD evidence are unchanged."
                                    if use_verified_result_history_fallback
                                    else "This diagnostic does not change prediction inputs."
                                )
                            )
                            st.json({
                                key: value for key, value in corroboration.items()
                                if key not in {"matches", "team_history_coverage"}
                            })
                            st.markdown("**Independent team-history check (Highlightly and API Ninjas)**")
                            st.caption(
                                "Compares completed, score-valid results by exact competition, season, team orientation and kickoff. "
                                + (
                                    "Only candidates with a single exact Sportmonks fixture and agreeing full-time score are eligible for the opt-in history fallback; all others remain diagnostic."
                                    if use_verified_result_history_fallback
                                    else "Unmatched Highlightly/API Ninjas results remain review candidates and are not added to model history."
                                )
                            )
                            history_checks = corroboration.get("team_history_coverage") or {}
                            history_columns = st.columns(2)
                            for history_column, team_label in zip(history_columns, (home_name, away_name)):
                                with history_column:
                                    st.markdown(f"**{team_label}**")
                                    history_check = history_checks.get(team_label)
                                    if history_check:
                                        st.metric(
                                            "Highlightly completed matches",
                                            history_check.get("highlightly_completed_score_valid", 0),
                                            help="Completed Highlightly results with a valid home-away score in the exact selected competition and season.",
                                        )
                                        st.metric(
                                            "API Ninjas completed matches",
                                            history_check.get("api_ninjas_completed_score_valid", 0),
                                            help="Completed API Ninjas results with a valid home-away score in the exact selected competition and season.",
                                        )
                                        st.write(
                                            f"Sportmonks: {history_check.get('sportmonks_completed_score_valid', 0)}; "
                                            f"Highlightly exact matches: {history_check.get('highlightly_exact_matches', 0)}; "
                                            f"API Ninjas exact matches: {history_check.get('api_ninjas_exact_matches', 0)}; "
                                            f"Highlightly unmatched: {history_check.get('highlightly_unmatched_count', 0)}; "
                                            f"API Ninjas unmatched: {history_check.get('api_ninjas_unmatched_count', 0)}."
                                        )
                                        if history_check.get("unmatched_completed_candidates") or history_check.get("api_ninjas_unmatched_candidates"):
                                            st.info("Secondary-provider results that did not match the initial Sportmonks history are checked against exact-date Sportmonks fixtures. Only exact completed fixtures with agreeing full-time scores are eligible for the opt-in history fallback.")
                                        st.json(history_check)
                                    else:
                                        st.info("No independent Highlightly history report was available for this team.")
                            if corroboration.get("candidate_verification"):
                                with st.expander("Targeted Sportmonks verification of secondary-provider candidates", expanded=True):
                                    st.caption("Each Highlightly/API Ninjas candidate is checked against Sportmonks fixtures returned for its UTC date, using exact season, competition, home/away team IDs, kickoff, completion and score. Only exact score-agreeing candidates can be imported when the opt-in fallback is enabled.")
                                    st.json(corroboration["candidate_verification"])
                        if corroboration is None:
                            st.warning("Cross-provider result corroboration did not complete; Sportmonks prediction data remains unchanged.")
                        elif corroboration.get("matches"):
                            with st.expander("Matched source records and field-level result conflicts", expanded=True):
                                for match_record in corroboration["matches"]:
                                    st.write(
                                        f"{match_record.get('home', {}).get('name')} vs "
                                        f"{match_record.get('away', {}).get('name')} — "
                                        f"{match_record.get('kickoff_utc')}"
                                    )
                                    st.json({
                                        "selected_score": [match_record.get("home_score"), match_record.get("away_score")],
                                        "source_ids": match_record.get("source_ids"),
                                        "diagnostic_status": match_record.get("diagnostic_status"),
                                        "agreement_fields": match_record.get("agreement_fields"),
                                        "conflict_fields": match_record.get("conflict_fields"),
                                        "providers_seen": match_record.get("providers_seen"),
                                        "field_observations": match_record.get("field_observations"),
                                        "reconciliation": match_record.get("reconciliation"),
                                    })
                        elif corroboration_errors or corroboration.get("errors"):
                            st.warning("No cross-provider fixture could be reconciled. Check provider errors and exact competition/team identity mapping.")
                        else:
                            st.info("No exact cross-provider fixture matches were found. No substitute data was used.")

                    if cross_check_highlightly_details:
                        st.subheader("Highlightly match-statistics and lineup corroboration")
                        st.caption(
                            "Only exact competition, country, season, home/away and kickoff matches are accepted. "
                            + (
                                "The opt-in Layer 2 fallback fills missing supported metrics or lineups only; existing Sportmonks values remain authoritative and availability is not inferred."
                                if use_highlightly_statistics_fallback or use_highlightly_lineups_fallback
                                else "Highlightly values remain diagnostic and do not change prediction inputs."
                            )
                        )
                        if highlightly_enrichment is not None:
                            st.json({
                                key: value for key, value in highlightly_enrichment.items()
                                if key not in {"statistics", "lineups"}
                            })
                            with st.expander("Highlightly statistics: source observations and disagreements", expanded=True):
                                st.json(highlightly_enrichment.get("statistics", []))
                            with st.expander("Highlightly selected-fixture lineups"):
                                if highlightly_enrichment.get("lineups"):
                                    st.json(highlightly_enrichment["lineups"])
                                else:
                                    st.info("No exact Highlightly lineup record was available. The selected fixture's lineup remains unknown from this provider.")
                            if highlightly_enrichment.get("errors"):
                                st.warning(highlightly_enrichment["errors"])
                        else:
                            st.warning("Highlightly statistics and lineup corroboration did not complete. No substitute data was used.")

                    if use_highlightly_statistics_fallback and not cross_check_highlightly_details:
                        st.subheader("Highlightly Layer 2 missing-stat fallback")
                        if highlightly_enrichment is not None:
                            st.json(highlightly_enrichment.get("layer2_fallback", {
                                "status": "not_applied",
                                "reason": "No fallback report was produced.",
                            }))
                        else:
                            st.warning("Highlightly fallback did not complete. Sportmonks values remain unchanged.")

                    if use_highlightly_lineups_fallback and not cross_check_highlightly_details:
                        st.subheader("Highlightly Layer 2 lineup fallback")
                        if highlightly_enrichment is not None:
                            st.json(highlightly_enrichment.get("layer2_lineup_fallback", {
                                "status": "not_applied",
                                "reason": "No lineup fallback report was produced.",
                            }))
                        else:
                            st.warning("Highlightly lineup fallback did not complete. Existing lineup and availability values remain unchanged.")

                    if use_livescore_missing_result_fallback:
                        st.subheader("LiveScoreFootball verified missing-score fallback")
                        livescore_fallback_report = None
                        source_competition = league_by_id.get(league_id, {})
                        selected_team_ids = {
                            int(profile.get("id"))
                            for profile in (home, away)
                            if isinstance(profile.get("id"), int)
                            and not isinstance(profile.get("id"), bool)
                            and profile.get("id") > 0
                        }
                        try:
                            with LiveScoreFootballClient() as livescore_client:
                                livescore_fallback_report = collect_livescore_verified_result_fallback(
                                    livescore_client,
                                    source_competition=source_competition,
                                    sportmonks_fixtures=fixtures,
                                    selected_team_ids=selected_team_ids,
                                    competition_key=str(source_competition.get("name") or selected_league),
                                    season=int(season),
                                    season_id=int(selected_season_id),
                                )
                                if livescore_fallback_report.get("verified_matches"):
                                    livescore_fallback_report["layer2_fallback"] = (
                                        apply_livescore_verified_result_fallback_to_profiles(
                                            [home, away],
                                            livescore_fallback_report["verified_matches"],
                                            history_limit=10,
                                        )
                                    )
                                else:
                                    livescore_fallback_report["layer2_fallback"] = {
                                        "status": "not_applied",
                                        "reason": "No verified missing-score matches were returned.",
                                        "profiles_updated": 0,
                                    }
                        except LiveScoreFootballError as livescore_error:
                            livescore_fallback_report = {
                                "status": "error",
                                "error_type": type(livescore_error).__name__,
                                "profiles_changed": False,
                            }
                        except Exception as livescore_error:
                            livescore_fallback_report = {
                                "status": "error",
                                "error_type": type(livescore_error).__name__,
                                "profiles_changed": False,
                            }
                        if livescore_fallback_report is not None:
                            st.json(livescore_fallback_report)
                            try:
                                livescore_archive = _upload_report_once(
                                    "livescore_layer2_fallback", livescore_fallback_report
                                )
                                if livescore_archive:
                                    st.caption(
                                        "LiveScore Layer 2 fallback report archived in GitHub: "
                                        + str(livescore_archive.get("latest_url", ""))
                                    )
                            except Exception as livescore_archive_error:
                                st.warning(
                                    "LiveScore fallback report could not be archived ("
                                    + type(livescore_archive_error).__name__
                                    + ")."
                                )
                        st.caption(
                            "LiveScoreFootball is used only when its global sync and exact competition-season crosswalk are fresh. "
                            "Only missing full-time results on already-known completed Sportmonks fixtures can be filled; "
                            "Sportmonks scores, statistics, TVD evidence and player availability are not overwritten."
                        )

                    if cross_check_highlightly_players:
                        st.subheader("Highlightly player and team-season performance")
                        st.caption("Player statistics are matched by Highlightly player ID, exact club, competition and season. Only provider-reported starters are queried; no names-only joins or availability inferences are made.")
                        if highlightly_enrichment is not None:
                            try:
                                with HighlightlyClient() as player_client:
                                    selected_lineups = highlightly_enrichment.get("lineups")
                                    quota_preflight = (
                                        player_client.test_connection()
                                        if selected_lineups else {"metadata": {}}
                                    )
                                    player_report = collect_highlightly_player_enrichment(
                                        client=player_client,
                                        lineups=selected_lineups,
                                        competition=str(selected_league_row.get("name") or selected_league),
                                        season=int(season),
                                        home_team_name=home_name,
                                        away_team_name=away_name,
                                        from_date=f"{int(season)}-01-01",
                                        timezone_name="Africa/Nairobi",
                                        max_players=22,
                                        require_quota_metadata=True,
                                    )
                                    player_report["quota_preflight"] = quota_preflight.get("metadata", {})
                                st.json({
                                    key: value for key, value in player_report.items()
                                    if key not in {"players", "teams", "unknown_players", "errors"}
                                })
                                with st.expander("Exact player season statistics", expanded=True):
                                    st.json(player_report.get("players", []))
                                with st.expander("Team season statistics"):
                                    st.json(player_report.get("teams", {}))
                                if player_report.get("unknown_players"):
                                    st.json({"players_without_exact_statistics": player_report["unknown_players"]})
                                if player_report.get("errors"):
                                    st.warning(player_report["errors"])
                            except Exception as exc:
                                st.warning(f"Highlightly player statistics unavailable: {exc}. No player data was inferred.")
                        else:
                            st.info("Player statistics were not requested because the exact selected-fixture Highlightly lineup was unavailable.")

                prediction_stage_timings["optional_provider_corroboration_seconds"] = round(time.perf_counter() - prediction_stage_started, 3)
                prediction_stage_started = time.perf_counter()
            else:
                standings = get_standings(client, league_id, int(season))
                home = get_profile(client, team_map[home_name], league_id, int(season), standings, include_stats)
                away = get_profile(client, team_map[away_name], league_id, int(season), standings, include_stats)
        prediction_stage_timings["data_collection_total_seconds"] = round(time.perf_counter() - prediction_timing_started, 3)
        prediction_stage_started = time.perf_counter()
        # Player availability is scored only when the provider supplies a complete
        # roster, known statuses and evidenced player-importance weights.
        for profile in (home, away):
            availability_evidence = profile.get("availability") or {}
            assessment = assess_player_availability(availability_evidence)
            profile["player_availability_assessment"] = assessment
            profile["player_availability"] = assessment["score"]

        st.subheader("Data validation")
        if st.session_state.get("_latest_collection_report_github_url"):
            st.caption("Full data-collection evidence is archived in GitHub.")
            st.markdown(
                f"[Open latest collection report]({st.session_state['_latest_collection_report_github_url']})"
                + (
                    f" · [Open timestamped archive]({st.session_state['_latest_collection_report_github_archive_url']})"
                    if st.session_state.get("_latest_collection_report_github_archive_url") else ""
                )
            )
        for profile in (home, away):
            quality = profile["data_quality"]
            st.write(f"**{profile['name']}** — source: {quality.get('provider', 'api_football')}; {quality['matches_returned']} completed matches; {quality['opponent_strength_matches']} with opponent-strength data; {quality['statistics_matches']} with match statistics; {quality.get('statistics_observations', 0)} normalized statistic observations.")

        with st.expander("History Collection Diagnostics", expanded=True):
            st.caption(
                "Shows how each selected team's season fixtures were screened. "
                "Counters follow the collection pipeline; missing season IDs are reported separately "
                "and are not silently described as confirmed same-season records."
            )
            history_columns = st.columns(2)
            for column, profile in zip(history_columns, (home, away)):
                with column:
                    st.markdown(f"**{profile['name']}**")
                    history_report = profile.get("history_collection_diagnostics")
                    if history_report:
                        st.metric(
                            "Valid completed matches",
                            f"{history_report.get('fixtures_with_valid_scores', 0)}",
                            help="Finished fixtures for this team with both home and away scores available.",
                        )
                        st.json(history_report)
                    else:
                        st.info(
                            "Detailed fixture-screening counters are not supplied by this data path."
                        )

        readiness = build_prediction_readiness(
            home,
            away,
            selected_fixture=selected_match_fixture,
            home_team_id=int(team_map[home_name]["id"]),
            away_team_id=int(team_map[away_name]["id"]),
            season_id=int(selected_season_id) if selected_season_id is not None else None,
            exact_pairing_fixture=prediction_fixture,
        )
        input_quality_report = build_prediction_input_quality_report(
            home,
            away,
            home_team_id=int(team_map[home_name]["id"]),
            away_team_id=int(team_map[away_name]["id"]),
            minimum_matches=5,
            fixture_readiness=readiness.get("fixture"),
        )
        statistics_reports = {
            profile["name"]: build_statistics_coverage(profile.get("matches", []))
            for profile in (home, away)
        }
        diagnostic_report = build_system_diagnostics(
            season=int(season),
            competition=selected_league,
            home_profile=home,
            away_profile=away,
            readiness=readiness,
            statistics_coverage=statistics_reports,            provider_configuration=provider_readiness(),
            corroboration=corroboration,
            input_quality_report=input_quality_report,
            model_weights=WEIGHTS,
        )
        source_reliability_report = (
            build_source_reliability_report(
                corroboration,
                primary_provider="sportmonks",
                minimum_score_samples=30,
            )
            if int(season) > 2024
            else {
                "status": "not_applicable",
                "reason": "The current corroboration collector is anchored to Sportmonks; historical API-Football seasons are not scored against that source.",
                "prediction_inputs_modified": False,
                "provider_priority_modified": False,
            }
        )
        if int(season) > 2024 and corroboration and corroboration.get("matches"):
            try:
                save_provider_reliability_snapshot(
                    PROVIDER_DATABASE_URL,
                    competition=str(selected_league),
                    season=int(season),
                    primary_provider="sportmonks",
                    matches=corroboration.get("matches") or [],
                )
                reliability_history = load_provider_reliability_history(
                    PROVIDER_DATABASE_URL,
                    competition=str(selected_league),
                    season=int(season),
                    limit=500,
                )
                source_reliability_report = build_rolling_source_reliability_report(
                    reliability_history,
                    primary_provider="sportmonks",
                    minimum_score_samples=30,
                )
            except Exception as reliability_storage_error:
                source_reliability_report["history"] = {
                    "persistence_status": "unavailable",
                    "rolling_sample": False,
                    "error_type": type(reliability_storage_error).__name__,
                    "note": "Current-run reliability remains available; historical accumulation will resume when provider storage is reachable.",
                }
        elif int(season) > 2024:
            source_reliability_report["history"] = {
                "persistence_status": "no_comparable_matches",
                "rolling_sample": False,
                "note": "No exact cross-provider fixture comparisons were available to archive in this collection run.",
            }
        conflict_audit_report = {
            "status": "not_available",
            "events_saved": 0,
            "events": [],
            "note": "Conflict audit events are created only from exact reconciled fixtures.",
        }
        if corroboration and corroboration.get("matches"):
            try:
                conflict_events = build_conflict_resolution_audit(
                    corroboration.get("matches") or [],
                    competition=str(selected_league),
                    season=int(season),
                )
                if conflict_events:
                    saved_count = save_conflict_resolution_audit(
                        PROVIDER_DATABASE_URL, events=conflict_events
                    )
                    persisted_events = load_conflict_resolution_audit(
                        PROVIDER_DATABASE_URL,
                        competition=str(selected_league),
                        season=int(season),
                        limit=200,
                    )
                    conflict_audit_report = {
                        "status": "available",
                        "events_saved": saved_count,
                        "events_loaded": len(persisted_events),
                        "events": persisted_events,
                        "policy": "Configured provider priority only; no human override, averaging or model-input mutation.",
                    }
                else:
                    conflict_audit_report = {
                        "status": "no_conflicts",
                        "events_saved": 0,
                        "events": [],
                        "note": "No field-level conflicts were found in the exact reconciled fixtures.",
                    }
            except Exception as conflict_audit_error:
                conflict_audit_report = {
                    "status": "unavailable",
                    "events_saved": 0,
                    "events": [],
                    "error_type": type(conflict_audit_error).__name__,
                    "note": "The current-run conflict diagnostics remain visible; persistent audit storage will resume when provider storage is reachable.",
                }
        with st.expander("Conflict triage and immutable audit history", expanded=True):
            st.caption(
                "Each conflicted field is recorded with its fixture identity, all source observations, "
                "selected value/provider, configured-priority reason and timestamp. A priority selection "
                "is a policy resolution, not a human override. Unresolved fields remain unknown."
            )
            st.json(conflict_audit_report)

        for profile in (home, away):
            team_name = profile.get("name")
            if team_name in squad_fetch_diagnostics:
                squad_fetch_diagnostics[team_name] = build_squad_fetch_diagnostics(
                    squad_fetch_diagnostics[team_name],
                    profile.get("availability"),
                    profile.get("player_availability_assessment"),
                )
        collection_evidence_report = {
            "season": int(season),
            "competition": selected_league,
            "selected_fixture": selected_match_fixture,
            "squad_fetch_diagnostics": squad_fetch_diagnostics,
            "teams": {
                profile["name"]: {
                    "data_quality": profile.get("data_quality"),
                    "history_collection_diagnostics": profile.get("history_collection_diagnostics"),
                    "player_availability_assessment": profile.get("player_availability_assessment"),
                    "player_availability_evidence": {
                        "roster_complete": bool((profile.get("availability") or {}).get("roster_complete")),
                        "players_assessed": (profile.get("availability") or {}).get("players_assessed", 0),
                        "current_squad_players": (profile.get("availability") or {}).get("current_squad_rows_seen", 0),
                        "matching_team_season_statistics_rows": (profile.get("availability") or {}).get("matching_team_season_statistics_rows", 0),
                        "players_without_season_statistics": (profile.get("availability") or {}).get("players_without_season_statistics", []),
                        "players_with_multiple_season_statistics_rows": (profile.get("availability") or {}).get("players_with_multiple_season_statistics_rows", []),
                        "players_with_minutes_detail": (profile.get("availability") or {}).get("players_with_minutes_detail", 0),
                        "players_with_zero_minutes_inferred": (profile.get("availability") or {}).get("players_with_zero_minutes_inferred", []),
                        "minutes_type_ids_seen": (profile.get("availability") or {}).get("minutes_type_ids_seen", []),
                        "players_missing_minutes_detail": (profile.get("availability") or {}).get("players_missing_minutes_detail", []),
                        "player_statistic_values": (profile.get("availability") or {}).get("player_statistic_values", []),
                        "sample_detail_shapes": (profile.get("availability") or {}).get("sample_detail_shapes", []),
                        "importance_method": (profile.get("availability") or {}).get("importance_method"),
                        "sidelined_feed_available": (profile.get("availability") or {}).get("sidelined_feed_available", False),
                        "reported_sidelined_count": (profile.get("availability") or {}).get("reported_sidelined_count"),
                        "reason": (profile.get("availability") or {}).get("reason"),
                    },
                    "tactical_evidence": profile.get("tactical_evidence"),
                    "statistics_integrity": {
                        "conflicts": [
                            {"fixture_id": match.get("fixture_id"), "conflicts": match.get("statistics_conflicts", [])}
                            for match in (profile.get("matches") or [])
                            if isinstance(match, dict) and match.get("statistics_conflicts")
                        ],
                        "invalid_observations": [
                            {"fixture_id": match.get("fixture_id"), "invalid_rows": match.get("statistics_invalid_rows", [])}
                            for match in (profile.get("matches") or [])
                            if isinstance(match, dict) and match.get("statistics_invalid_rows")
                        ],
                    },
                    "counter_attack_source_diagnostics": build_counter_attack_source_diagnostics(profile.get("matches", [])),
                }
                for profile in (home, away)
            },
            "statistics_coverage": statistics_reports,
            "prediction_readiness": readiness,
            "prediction_input_quality": input_quality_report,
            "corroboration": corroboration,
            "source_reliability": source_reliability_report,
            "player_enrichment": player_report,
            "system_diagnostics": diagnostic_report,
        }
        report_upload_results = _upload_reports_once_parallel({
            "data_collection_evidence": collection_evidence_report,
            "system_diagnostics": diagnostic_report,
        })
        github_collection_report = report_upload_results.get("data_collection_evidence")
        if isinstance(github_collection_report, Exception):
            st.warning(f"Data collection evidence report could not be archived to GitHub ({type(github_collection_report).__name__}). Check GITHUB_REPORT_TOKEN and GitHub permissions.")
        elif github_collection_report:
            st.session_state["_latest_collection_report_github_url"] = github_collection_report.get("latest_url")
            st.session_state["_latest_collection_report_github_archive_url"] = github_collection_report.get("archive_url")

        github_system_report = report_upload_results.get("system_diagnostics")
        if isinstance(github_system_report, Exception):
            st.warning(f"System report could not be archived to GitHub ({type(github_system_report).__name__}). Check GITHUB_REPORT_TOKEN and GitHub permissions.")
        elif github_system_report:
            st.session_state["_latest_system_report_github_url"] = github_system_report.get("latest_url")
            st.session_state["_latest_system_report_github_archive_url"] = github_system_report.get("archive_url")
        prediction_stage_timings["validation_and_report_archiving_seconds"] = round(time.perf_counter() - prediction_stage_started, 3)
        prediction_stage_started = time.perf_counter()
        st.subheader("Automated System Health & Diagnostics")
        if st.session_state.get("_latest_system_report_github_url"):
            st.caption("System report is archived in GitHub automatically.")
            st.markdown(
                f"[Open latest system report]({st.session_state['_latest_system_report_github_url']})"
                + (
                    f" · [Open timestamped archive]({st.session_state['_latest_system_report_github_archive_url']})"
                    if st.session_state.get("_latest_system_report_github_archive_url") else ""
                )
            )
        st.caption("Automatically generated after each data collection. Provider credentials are shown only as configured/not configured; actual connectivity is tested separately using the provider health button. This report is read-only.")
        diagnostic_status = diagnostic_report["overall_status"]
        if diagnostic_status == "healthy":
            st.success("System diagnostics: healthy")
        elif diagnostic_status == "blocked":
            st.error("System diagnostics: blocked — critical data or configuration checks failed")
        else:
            st.warning("System diagnostics: attention required — review the checks below")
        summary_columns = st.columns(4)
        summary_columns[0].metric("Checks", diagnostic_report["summary"]["checks_total"])
        summary_columns[1].metric("Passed", diagnostic_report["summary"]["passed"])
        summary_columns[2].metric("Warnings", diagnostic_report["summary"]["warnings"])
        summary_columns[3].metric("Failed", diagnostic_report["summary"]["failed"])
        st.subheader("Recommended next steps")
        st.caption(
            "The diagnostic report is analyzed automatically in memory after collection. "
            "You do not need to download or upload the JSON to get these recommendations."
        )
        recommended_actions = diagnostic_report.get("recommended_actions", [])
        if recommended_actions:
            for index, action in enumerate(recommended_actions, start=1):
                priority_label = "URGENT" if action["priority"] == "urgent" else "NEXT"
                st.markdown(f"**{index}. {priority_label} — {action['issue']}**")
                st.write(action["action"])
        else:
            st.success("No corrective actions are currently recommended by the available checks.")
        with st.expander("Diagnostic checks and recommended actions", expanded=False):
            st.dataframe(
                pd.DataFrame(diagnostic_report["checks"]),
                use_container_width=True,
                hide_index=True,
            )
            st.json({
                "selected_context": diagnostic_report["selected_context"],
                "providers": diagnostic_report["providers"],
                "fixture": diagnostic_report["fixture"],
                "teams": diagnostic_report["teams"],
                "corroboration": diagnostic_report["corroboration"],
                "model_configuration": diagnostic_report["model_configuration"],
            })
        with report_download_slot.container():
            st.success(f"System report ready — {diagnostic_report['overall_status'].replace('_', ' ').title()}")
            st.download_button(
                "⬇️ Download system report (JSON)",
                data=json.dumps(diagnostic_report, indent=2, default=str).encode("utf-8"),
                file_name="football_prediction_system_diagnostics.json",
                mime="application/json",
                use_container_width=True,
                key="top_system_diagnostics_download",
                on_click="ignore",
            )
        st.download_button(
            "Download complete system diagnostic (JSON)",
            data=json.dumps(diagnostic_report, indent=2, default=str).encode("utf-8"),
            file_name="football_prediction_system_diagnostics.json",
            mime="application/json",
            use_container_width=True,
            on_click="ignore",
        )
        st.subheader("Upcoming fixture & prediction readiness")
        st.caption("A transparent diagnostic of exact fixture identity, recent-history depth and evidence coverage. Unknown data remains unknown; this report does not alter the model.")
        status_labels = {
            "ready": "Ready — exact fixture verified and both teams meet the five-match minimum",
            "limited_history": "Limited sample — prediction allowed; at least one team has 5–9 completed matches (10 preferred)",
            "fixture_unverified": "Fixture unverified — matchup comparison may be possible, but no exact upcoming fixture is confirmed",
            "insufficient_history": "Insufficient history — at least one team has fewer than five completed matches",
        }
        st.info(status_labels.get(readiness["overall_status"], readiness["overall_status"]))
        fixture_diagnostic = readiness["fixture"]
        freshness = fixture_diagnostic.get("source_freshness", "unknown")
        if freshness == "fresh":
            st.success("Fixture data is fresh — retrieved less than 24 hours ago.")
        elif freshness == "stale":
            st.warning("Fixture data is stale — retrieved 24 hours ago or earlier. Refresh it before relying on it.")
        else:
            st.info("Fixture data freshness is unknown — no valid retrieval age is available.")
        if fixture_diagnostic.get("source_fetched_at"):
            if fixture_diagnostic.get("source_age_minutes") is not None:
                st.caption(
                    "Sportmonks detailed fixture retrieved at "
                    f"{fixture_diagnostic['source_fetched_at']} (UTC) — "
                    f"{fixture_diagnostic['source_age_minutes']} minutes ago. "
                    "Freshness threshold: 24 hours."
                )
            else:
                st.caption(
                    "Sportmonks retrieval timestamp: "
                    f"{fixture_diagnostic['source_fetched_at']} (UTC). "
                    "Its age cannot be measured because the timestamp is later than the diagnostic clock."
                )
        else:
            st.caption("Sportmonks detailed-fixture retrieval time is unavailable; source age remains unknown.")
        st.json(readiness)
        st.subheader("Layer 3 — prediction input quality control")
        if input_quality_report["status"] == "blocked":
            st.error("Prediction input quality gate: blocked")
        elif input_quality_report["status"] == "attention":
            st.warning("Prediction input quality gate: passed with upstream data-quality warnings")
        else:
            st.success("Prediction input quality gate: passed")
        st.json(input_quality_report)
        if not input_quality_report["prediction_allowed"]:
            st.error("Prediction stopped: core match history failed identity, score, timestamp, duplicate or recency-order validation. No data was repaired or imputed.")
            st.stop()
        if not readiness["prediction_minimum_history_met"]:
            st.error("Prediction stopped: at least one team has fewer than five completed matches. No missing matches or ratings will be fabricated.")
            st.stop()
        st.subheader("Recent form and data coverage")
        st.json({home_name:home["form_summary"], away_name:away["form_summary"]})
        selected_tvd_profiles = tvd_profiles
        automatic_tvd = False
        if selected_tvd_profiles is None:
            home_evidence = home.get("tactical_evidence")
            away_evidence = away.get("tactical_evidence")
            if home_evidence and away_evidence:
                selected_tvd_profiles = (home_evidence, away_evidence)
                automatic_tvd = True
        tvd_result = (
            run_tvd(
                selected_tvd_profiles[0],
                selected_tvd_profiles[1],
                automatic=automatic_tvd,
            )
            if selected_tvd_profiles else None
        )
        overrides = {}
        minimum_automatic_tvd_coverage = 70.0
        if tvd_result:
            home_direction = tvd_result["team_a_attacks_b"]
            away_direction = tvd_result["team_b_attacks_a"]
            home_score = home_direction["compatibility_score"]
            away_score = away_direction["compatibility_score"]
            if not automatic_tvd or (
                home_score is not None
                and home_direction["data_coverage"] >= minimum_automatic_tvd_coverage
            ):
                if home_score is not None:
                    overrides["home"] = home_score
            if not automatic_tvd or (
                away_score is not None
                and away_direction["data_coverage"] >= minimum_automatic_tvd_coverage
            ):
                if away_score is not None:
                    overrides["away"] = away_score

        tactical_matchup_report = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "competition": selected_league,
            "season": int(season),
            "home_team": home_name,
            "away_team": away_name,
            "analysis_mode": (
                "automatic_statistical_evidence" if automatic_tvd
                else "manual_evidence" if tvd_result else "unavailable"
            ),
            "tvd_result": tvd_result,
            "model_compatibility_overrides": overrides,
            "automatic_model_integration_minimum_coverage_pct": minimum_automatic_tvd_coverage,
            "prediction_engine_modified": False,
            "neon_prediction_ledger_modified": False,
            "model_weights": WEIGHTS,
        }
        try:
            tactical_archive = _upload_report_once(
                "tactical_matchup_evidence", tactical_matchup_report
            )
            if tactical_archive:
                st.caption(
                    "Tactical matchup evidence archived in GitHub: "
                    f"[latest]({tactical_archive['latest_url']}) · "
                    f"[timestamped archive]({tactical_archive['archive_url']})"
                )
        except Exception as report_error:
            st.warning(
                "Tactical matchup report could not be uploaded to GitHub: "
                f"{type(report_error).__name__}. Check GITHUB_REPORT_TOKEN."
            )
        if automatic_tvd and tvd_result:
            st.caption(
                "Automatic TVD uses league-season empirical percentiles from observed "
                "team and opponent statistics. A direction enters the model only at "
                f"{minimum_automatic_tvd_coverage:.0f}% evidence coverage or higher."
            )
        elif automatic_tvd and not tvd_result:
            st.info("Automatic TVD evidence is insufficient for this team pairing; tactical compatibility remains unknown.")
        component_readiness = build_prediction_component_readiness(home, away, tactical_compatibility=overrides)
        component_readiness["evaluated_at_utc"] = datetime.now(timezone.utc).isoformat()
        st.session_state["last_prediction_readiness"] = component_readiness
        try:
            _upload_report_once("prediction_readiness", component_readiness)
        except Exception as readiness_report_error:
            st.warning("Readiness decision could not be archived: " f"{type(readiness_report_error).__name__}.")
        try:
            openfooty_gate_freshness_limits = load_openfooty_freshness_limits(
                os.environ, st.secrets
            )
        except Exception as openfooty_freshness_error:
            openfooty_gate_freshness_limits = {}
            st.warning(
                "OpenFooty freshness settings are invalid; its prediction gate will fail closed: "
                f"{type(openfooty_freshness_error).__name__}."
            )
        openfooty_fixture_provider = (
            selected_fixture_provider
            or (prediction_fixture or {}).get("source_provider")
        )
        openfooty_data_result = st.session_state.get("openfooty_fixture_data_result")
        if (
            str(openfooty_fixture_provider or "").strip().casefold() == "openfooty"
            and isinstance(openfooty_data_result, dict)
        ):
            preflight_response = openfooty_data_result.get("preflight_response")
            openfooty_payload = openfooty_data_result.get("data_response")
            openfooty_request_id = (
                preflight_response.get("request_id")
                if isinstance(preflight_response, dict) else None
            )
            openfooty_selected_id = (
                str((prediction_fixture or {}).get("id") or selected_discovered_fixture_id or "")
                or None
            )
            try:
                openfooty_evidence_snapshot = build_openfooty_evidence_snapshot(
                    openfooty_payload,
                    expected_request_id=openfooty_request_id,
                    selected_fixture_id=openfooty_selected_id,
                    captured_at_utc=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                    feature_contracts=openfooty_data_result.get("feature_contracts"),
                    feature_bundle=openfooty_data_result.get("feature_bundle"),
                )
                st.session_state["last_openfooty_evidence_snapshot"] = openfooty_evidence_snapshot
                component_readiness["openfooty_evidence_snapshot"] = {
                    "status": openfooty_evidence_snapshot["status"],
                    "snapshot_sha256": openfooty_evidence_snapshot["snapshot_sha256"],
                    "blockers": openfooty_evidence_snapshot["blockers"],
                    "prediction_execution_enabled": False,
                    "ledger_write_performed": False,
                }
                if (
                    openfooty_evidence_snapshot["status"] != "EVIDENCE_SNAPSHOT_CREATED"
                    or openfooty_evidence_snapshot["blockers"]
                ):
                    component_readiness["eligible"] = False
                    component_readiness["status"] = "blocked"
                    component_readiness["blockers"] = sorted(set(
                        component_readiness.get("blockers", [])
                        + openfooty_evidence_snapshot["blockers"]
                        + ["openfooty_evidence_snapshot_incomplete"]
                    ))
                try:
                    snapshot_archive = _upload_report_once(
                        "openfooty_feature_evidence", openfooty_evidence_snapshot
                    )
                    if snapshot_archive:
                        st.caption(
                            "OpenFooty feature-evidence snapshot archived in GitHub: "
                            + str(snapshot_archive.get("latest_url", ""))
                        )
                except Exception as snapshot_archive_error:
                    st.warning(
                        "OpenFooty feature-evidence snapshot could not be archived: "
                        f"{type(snapshot_archive_error).__name__}."
                    )
            except (TypeError, ValueError, KeyError) as snapshot_error:
                snapshot_blocker = (
                    f"openfooty_evidence_snapshot_failed:{type(snapshot_error).__name__}"
                )
                component_readiness["openfooty_evidence_snapshot"] = {
                    "status": "blocked",
                    "blockers": [snapshot_blocker],
                    "prediction_execution_enabled": False,
                    "ledger_write_performed": False,
                }
                component_readiness["eligible"] = False
                component_readiness["status"] = "blocked"
                component_readiness["blockers"] = sorted(set(
                    component_readiness.get("blockers", []) + [snapshot_blocker]
                ))
        openfooty_prediction_gate = assess_openfooty_prediction_action(
            fixture_provider=(
                selected_fixture_provider
                or (prediction_fixture or {}).get("source_provider")
            ),
            selected_fixture_id=(
                str((prediction_fixture or {}).get("id") or selected_discovered_fixture_id or "")
                or None
            ),
            data_result=st.session_state.get("openfooty_fixture_data_result"),
            freshness_limits_hours=openfooty_gate_freshness_limits,
            now_utc=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        )
        component_readiness["openfooty_prediction_gate"] = openfooty_prediction_gate
        if openfooty_prediction_gate["applicable"] and not openfooty_prediction_gate["prediction_action_enabled"]:
            component_readiness["eligible"] = False
            component_readiness["status"] = "blocked"
            component_readiness.setdefault("blockers", []).extend(
                openfooty_prediction_gate["blockers"]
            )
            st.session_state["last_prediction_readiness"] = component_readiness
            st.error(
                "OpenFooty-backed standard prediction blocked: the selected fixture must "
                "match a validated response, pass freshness and provenance checks, and "
                "provide all approved model component scores. OpenFooty v1 does not yet "
                "supply those scores; no model scoring or ledger write was performed."
            )
            st.json(component_readiness)
            st.stop()
        if not component_readiness["eligible"]:
            st.error("Standard prediction blocked: all seven agreed components and all four tactical subcomponents must be available for both teams. Missing evidence is not imputed and weights are not redistributed.")
            st.json(component_readiness)
            st.stop()
        selected_fixture_context = {}
        if isinstance(selected_match_fixture, dict):
            selected_fixture_context.update(selected_match_fixture)
        if isinstance(selected_fixture_row, dict):
            selected_fixture_context.update(selected_fixture_row)
        engine_competition_gate = load_engine_competition_readiness(
            app_competition_id=(
                selected_fixture_context.get("app_canonical_competition_id")
                or selected_fixture_context.get("canonical_competition_id")
            ),
            app_season_id=(
                selected_fixture_context.get("app_canonical_season_id")
                or selected_fixture_context.get("canonical_season_id")
            ),
        )
        component_readiness["engine_competition_season_gate"] = engine_competition_gate
        standard_prediction_gate = assess_standard_prediction_action(
            fixture_provider=(
                selected_fixture_provider
                or (prediction_fixture or {}).get("source_provider")
                or ("sportmonks" if sportmonks_mode else None)
            ),
            selected_fixture_id=selected_discovered_fixture_id,
            prediction_fixture=prediction_fixture,
            fixture_readiness=readiness.get("fixture"),
            selected_match_diagnostic=selected_match_diagnostic,
            input_quality_report=input_quality_report,
            component_readiness=component_readiness,
            engine_competition_gate=engine_competition_gate,
            now_utc=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        )
        component_readiness["standard_prediction_action_gate"] = standard_prediction_gate
        st.session_state["last_prediction_readiness"] = component_readiness
        try:
            _upload_report_once("standard_prediction_action_gate", standard_prediction_gate)
        except Exception as gate_report_error:
            st.warning(
                "Standard prediction action-gate report could not be archived: "
                f"{type(gate_report_error).__name__}."
            )
        if not standard_prediction_gate["prediction_action_enabled"]:
            st.error(
                "Standard prediction blocked: an explicitly selected, exact, future and "
                "freshly verified fixture is required. Team-history provenance and all "
                "seven model components must also pass. No model score or ledger write "
                "was performed."
            )
            st.json(component_readiness)
            st.stop()
        try:
            result=predict_match(home,away,tactical_compatibility=overrides)
        except ValueError as exc:
            st.error(str(exc)); st.stop()
        prediction_stage_timings["tactical_analysis_and_prediction_seconds"] = round(time.perf_counter() - prediction_stage_started, 3)
        prediction_stage_started = time.perf_counter()
        selected_league_row = league_by_id.get(league_id, {}) if sportmonks_mode else {}
        selected_country = selected_league_row.get("country") or {}
        selected_country_name = selected_country.get("name") if isinstance(selected_country, dict) else str(selected_country or "")
        if not selected_country_name:
            selected_country_name = selected_league.rsplit(" — ", 1)[-1] if " — " in selected_league else ""
        opta_values = None
        if record_opta_benchmark and all(value is not None for value in (opta_home, opta_draw, opta_away)) and abs(opta_home + opta_draw + opta_away - 100.0) <= 0.6 and opta_source_url.strip():
            opta_values = {"home_win": opta_home, "draw": opta_draw, "away_win": opta_away}
        player_snapshot = player_report if isinstance(player_report, dict) else None
        availability_snapshot = None
        if sportmonks_mode and selected_match_fixture:
            availability_snapshot = build_availability_snapshot(
                home_profile=home,
                away_profile=away,
                fixture_id=selected_match_fixture.get("id"),
                season_id=int(selected_season_id),
                home_team_id=int(team_map[home_name]["id"]),
                away_team_id=int(team_map[away_name]["id"]),
                captured_at=datetime.now(timezone.utc).isoformat(),
            )
        prediction_captured_at = datetime.now(timezone.utc).isoformat()
        feature_snapshot = build_prediction_feature_snapshot(
            home, away, result, tactical_compatibility=overrides,
            captured_at=prediction_captured_at,
            fixture_context=prediction_fixture,
        )
        prediction_row = build_prediction_record(
            competition=str(selected_league_row.get("name") or selected_league.split(" — ")[0]),
            country=selected_country_name,
            season=int(season),
            home_team=home_name,
            away_team=away_name,
            probabilities=result["probabilities"],
            predicted_at=prediction_captured_at,
            kickoff_at=(prediction_fixture or {}).get("starting_at") or (prediction_fixture or {}).get("starting_at_at") or (datetime.fromtimestamp(int(prediction_fixture["starting_at_timestamp"]), timezone.utc).isoformat() if prediction_fixture and prediction_fixture.get("starting_at_timestamp") else None),
            fixture_id=(prediction_fixture or {}).get("id"),
            fixture_provider=(
                selected_fixture_provider or "sportmonks"
            ) if prediction_fixture else "",
            league_id=f"sportmonks:{league_id}" if sportmonks_mode and league_id else "",
            season_id=f"sportmonks:{selected_season_id}" if sportmonks_mode and selected_season_id else "",
            home_team_id=(
                f"sportmonks:{team_map[home_name]['id']}"
                if sportmonks_mode and home_name in team_map else ""
            ),
            away_team_id=(
                f"sportmonks:{team_map[away_name]['id']}"
                if sportmonks_mode and away_name in team_map else ""
            ),
            opta_probabilities=opta_values,
            opta_source_url=opta_source_url.strip() if opta_values else "",
            opta_captured_at=datetime.now(timezone.utc).isoformat() if opta_values else "",
            player_snapshot=player_snapshot,
            availability_snapshot=availability_snapshot,
            feature_snapshot=feature_snapshot,
            readiness_decision=standard_prediction_gate,
            component_readiness=component_readiness,
        )
        st.session_state["prediction_ledger"] = merge_prediction_records(
            st.session_state["prediction_ledger"], [prediction_row]
        )
        _persist_database_ledger()
        prediction_stage_timings["prediction_ledger_write_seconds"] = round(time.perf_counter() - prediction_stage_started, 3)
        prediction_runtime_report = {
            "report_name": "prediction_runtime",
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "competition": selected_league,
            "season": int(season),
            "stages_seconds": prediction_stage_timings,
            "elapsed_seconds_before_runtime_report_upload": round(time.perf_counter() - prediction_timing_started, 3),
            "note": "Diagnostic timings only. No prediction inputs, model weights, recency rules, TVD calculations or ledger contents are changed.",
        }
        try:
            runtime_archive = _upload_report_once("prediction_runtime", prediction_runtime_report)
            if runtime_archive:
                st.caption("Prediction runtime breakdown archived in GitHub: " + str(runtime_archive.get("latest_url", "")))
        except Exception as runtime_error:
            st.warning(f"Prediction runtime report could not be archived ({type(runtime_error).__name__}).")
        st.subheader(f"{home_name} vs {away_name}")
        probabilities=result["probabilities"]
        outcome = most_likely_outcome(probabilities, home_name, away_name)
        st.success(outcome["label"])
        st.caption(f"Model's most likely 1X2 outcome: {outcome['probability']:.1f}% — an estimate, not a guaranteed result.")
        if not prediction_fixture:
            st.warning("No exact Sportmonks fixture was found for this home/away pairing and season. This prediction is saved but cannot be auto-linked for result collection or fixture-based backtesting.")
        elif prediction_row.get("prediction_before_kickoff") is False:
            st.warning("This prediction was recorded at or after kickoff. Its fixture is linked, but it will not be counted as a pre-match forecast in accuracy reports.")
        st.subheader("1X2 outcome probabilities")
        st.caption(
            "The bars compare the model's estimated home-win, draw and away-win "
            "probabilities. They are model estimates, not betting odds or guarantees."
        )
        probability_columns = st.columns(3)
        for column, label, field in zip(
            probability_columns,
            (f"{home_name} win", "Draw", f"{away_name} win"),
            ("home_win", "draw", "away_win"),
        ):
            probability_pct = float(probabilities[field])
            column.metric(label, f"{probability_pct:.1f}%")
            column.progress(
                int(round(probability_pct)),
                text=f"{probability_pct:.1f}% probability",
            )
        st.subheader("Goals market")
        cols=st.columns(4)
        cols[0].metric("Home expected goals",result["home_expected_goals"])
        cols[1].metric("Away expected goals",result["away_expected_goals"])
        cols[2].metric("Over 2.5 goals",f"{probabilities['over_2_5']}%")
        cols[3].metric("BTTS — Yes",f"{probabilities['btts_yes']}%")
        st.subheader("Most likely correct scores")
        st.dataframe(result["most_likely_scores"],use_container_width=True,hide_index=True)
        st.subheader("Team ratings and coverage")
        left,right=st.columns(2)
        left.metric(f"{home_name} rating",result["home_rating"],f"Known model weight: {result['data_coverage']['home_known_weight']*100:.0f}%")
        right.metric(f"{away_name} rating",result["away_rating"],f"Known model weight: {result['data_coverage']['away_known_weight']*100:.0f}%")
        st.caption(result["note"])
        with st.expander("Detailed component ratings"):
            st.json(result["component_ratings"]); st.json(result["tactical_component_ratings"])
        with st.expander("Tactical indicators and match statistics"):
            st.json({home_name:home["tactical_summary"],away_name:away["tactical_summary"]})
            st.subheader("Statistics coverage dashboard")
            st.caption("Coverage is calculated across each team's most recent completed matches. 'Missing' means the provider did not supply a usable value for that match; it is not filled with zero or estimated.")
            coverage_columns = st.columns(2)
            for column, profile in zip(coverage_columns, (home, away)):
                report = statistics_reports[profile["name"]]
                with column:
                    st.markdown(f"**{profile['name']}**")
                    st.metric(
                        "Core metrics with any data",
                        f"{report['core_metrics_with_any_data']}/{report['core_metrics_total']}",
                        help="Number of the eight model inputs present in at least one recent match.",
                    )
                    st.metric(
                        "Metrics present in every match",
                        f"{report['core_metrics_complete']}/{report['core_metrics_total']}",
                        help="A strict coverage measure across the matches checked.",
                    )
                    st.caption(
                        f"{report['fixtures_checked']} matches checked • "
                        f"{report['mapping_visibility']} for raw alias diagnostics"
                    )
                    st.dataframe(
                        pd.DataFrame(report["metrics"]),
                        use_container_width=True,
                        hide_index=True,
                    )
                    st.markdown("**Automatic TVD evidence coverage**")
                    st.dataframe(
                        pd.DataFrame(report.get("tactical_evidence_metrics", [])),
                        use_container_width=True,
                        hide_index=True,
                    )
                    if report["unmapped_statistics"]:
                        st.markdown("**Unmapped provider statistic names**")
                        st.dataframe(
                            pd.DataFrame(report["unmapped_statistics"]),
                            use_container_width=True,
                            hide_index=True,
                        )
                    else:
                        st.caption("No unmapped raw statistic names were reported in this sample.")
            st.caption("Only the eight existing tactical model inputs are counted in the core coverage score. Other provider statistics remain visible as diagnostics and are not automatically added to the prediction model.")
            st.caption("Normalized values and source provenance are shown alongside every raw Sportmonks statistic row for each team. Unmapped names are diagnostic only and never enter tactical ratings or prediction inputs.")
            st.json({
                home_name: [
                    {"fixture_id": row.get("fixture_id"), "date": row.get("date"),
                     "statistics": row.get("statistics"),
                     "statistics_provenance": row.get("statistics_provenance", []),
                     "statistics_raw_diagnostics": row.get("statistics_raw_diagnostics", [])}
                    for row in home.get("matches", [])
                ],
                away_name: [
                    {"fixture_id": row.get("fixture_id"), "date": row.get("date"),
                     "statistics": row.get("statistics"),
                     "statistics_provenance": row.get("statistics_provenance", [])}
                    for row in away.get("matches", [])
                ],
            })
        with st.expander("Reported sidelined players, lineups and availability scoring evidence (when provider data exists)"):
            st.json({
                home_name: {
                    "availability_assessment": home.get("player_availability_assessment"),
                    "availability_evidence": home["availability"],
                    "reported_sidelined": home["availability"].get("reported_sidelined", []),
                    "lineups": home["lineups"],
                },
                away_name: {
                    "availability_assessment": away.get("player_availability_assessment"),
                    "availability_evidence": away["availability"],
                    "reported_sidelined": away["availability"].get("reported_sidelined", []),
                    "lineups": away["lineups"],
                },
            })
            st.caption("The 5% player-availability component is used only when a complete squad roster, known player statuses and evidenced importance weights are supplied. Partial sidelined lists and unconfirmed lineups remain unknown.")
        if tvd_result:
            st.subheader("Tactical Vulnerability Detector")
            st.caption(
                "Mode: "
                + ("Automatic statistical evidence" if automatic_tvd else "Manual evidence")
                + ". Scores are matchup diagnostics, not win probabilities."
            )
            if automatic_tvd:
                for direction_name, direction in (
                    (f"{home_name} attacks {away_name}", tvd_result["team_a_attacks_b"]),
                    (f"{away_name} attacks {home_name}", tvd_result["team_b_attacks_a"]),
                ):
                    if direction["data_coverage"] < minimum_automatic_tvd_coverage:
                        st.warning(
                            f"{direction_name}: evidence coverage is "
                            f"{direction['data_coverage']:.1f}%; this direction was not "
                            "included in the prediction's tactical-compatibility input."
                        )
            st.json(tvd_result)
        else:
            st.subheader("Tactical Vulnerability Detector")
            st.warning(
                "Automatic TVD could not be generated because one or both team evidence "
                "profiles are missing. Check the tactical evidence source details below; "
                "no compatibility score has been assumed."
            )
            st.json({
                home_name: {
                    "tactical_evidence_available": isinstance(home.get("tactical_evidence"), dict),
                    "tactical_evidence_error": home.get("tactical_evidence_error"),
                    "data_quality": home.get("data_quality", {}),
                },
                away_name: {
                    "tactical_evidence_available": isinstance(away.get("tactical_evidence"), dict),
                    "tactical_evidence_error": away.get("tactical_evidence_error"),
                    "data_quality": away.get("data_quality", {}),
                },
            })
        st.caption(f"Model weights: {WEIGHTS}. Latest five matches carry 60% of recent-history weight; previous five carry 40%.")

except APIFootballError as exc:
    st.error(f"Data provider error: {exc}")
except Exception as exc:
    st.error(f"Unexpected data-collection error: {exc}")

with st.expander("Prediction tracking, Opta comparison and performance evaluation", expanded=True):
    db_status = st.session_state.get("_ledger_db_status", "not_configured")
    if db_status == "connected":
        st.success(st.session_state.get("_ledger_db_message", "Neon database connected."))
    elif db_status == "error":
        st.warning(st.session_state.get("_ledger_db_message", "Neon connection needs attention."))
        if st.button("Retry Neon connection", key="retry_neon_connection"):
            st.session_state["_ledger_db_loaded"] = False
            _load_database_ledger()
            st.rerun()
    else:
        st.info(st.session_state.get("_ledger_db_message", "Neon is not configured; predictions remain in this browser session only."))
    st.caption("When Neon is connected, prediction records are saved across browser sessions and app restarts. CSV import/export remains available as a backup.")
    st.caption("Automatic result collection checks each unique completed Sportmonks fixture once, then applies its exact verified 90-minute score to every matching blank prediction record. Manual scores are never overwritten.")
    auto_result_checks = st.checkbox(
        "Automatically check for completed results every 15 minutes while this app is open",
        value=True,
        key="automatic_result_collection_enabled",
        help="Checks run when the app opens and periodically while this browser session stays connected. The manual check remains available.",
    )
    _automatic_result_collection(auto_result_checks)
    if st.button("Check for completed match results", key="sync_verified_match_results"):
        try:
            with st.spinner("Checking eligible completed Sportmonks fixtures..."):
                sync_report = _sync_completed_sportmonks_results()
            st.success(
                f"Checked {sync_report['eligible_checked']} unique fixture(s); "
                f"updated {sync_report['updated']} prediction record(s) with verified result(s)."
            )
            if sync_report["not_verified_or_not_finished"]:
                st.info(f"{sync_report['not_verified_or_not_finished']} fixture(s) were not confirmed as completed with an exact, valid score.")
            if sync_report["errors"]:
                st.warning(f"{sync_report['errors']} provider request(s) failed. No unverified result was saved.")
            if sync_report["limit_reached"]:
                st.info("The safety limit of 10 fixtures per check was reached. Run the check again for remaining fixtures.")
            if sync_report["updated"]:
                st.rerun()
        except SportmonksError as exc:
            st.error(f"Sportmonks result check failed: {exc}")
    uploaded_ledger = st.file_uploader("Import a saved prediction ledger CSV", type=["csv"], key="prediction_ledger_upload")
    if uploaded_ledger is not None:
        try:
            imported = pd.read_csv(uploaded_ledger)
            imported_records = imported.where(pd.notna(imported), "").to_dict("records")
            st.session_state["prediction_ledger"] = merge_prediction_records(
                st.session_state["prediction_ledger"], imported_records
            )
            _persist_database_ledger()
            st.success(f"Imported {len(imported_records)} ledger rows. Duplicate record IDs were merged.")
        except Exception as exc:
            st.error(f"Could not import prediction ledger: {exc}")
    ledger = st.session_state["prediction_ledger"]
    if ledger:
        display_columns = [
            "record_id", "predicted_at", "competition", "home_team", "away_team",
            "model_home_win", "model_draw", "model_away_win",
            "opta_home_win", "opta_draw", "opta_away_win",
            "actual_home_goals", "actual_away_goals",
        ]
        frame = pd.DataFrame(ledger)
        for column in display_columns:
            if column not in frame:
                frame[column] = ""
        edited = st.data_editor(
            frame[display_columns],
            key="prediction_ledger_editor",
            hide_index=True,
            use_container_width=True,
            disabled=display_columns[:-2],
            column_config={
                "actual_home_goals": st.column_config.NumberColumn("Final home goals", min_value=0, step=1, format="%d"),
                "actual_away_goals": st.column_config.NumberColumn("Final away goals", min_value=0, step=1, format="%d"),
            },
        )
        edited_records = edited.where(pd.notna(edited), "").to_dict("records")
        st.session_state["prediction_ledger"] = merge_prediction_records(ledger, edited_records)
        _persist_database_ledger()
        report = evaluate_prediction_ledger(st.session_state["prediction_ledger"])
        if st.button("Refresh TipMaster benchmark now", key="refresh_tipmaster_benchmark"):
            _refresh_tipmaster_benchmark(force=True)
        tipmaster_report = evaluate_tipmaster_benchmark(
            st.session_state["prediction_ledger"],
            st.session_state.get("tipmaster_benchmark_records", []),
        )
        try:
            github_performance_report = _upload_report_once("prediction_performance", report)
            if github_performance_report:
                st.session_state["_latest_performance_report_github_url"] = github_performance_report.get("latest_url")
                st.session_state["_latest_performance_report_github_archive_url"] = github_performance_report.get("archive_url")
        except Exception as upload_error:
            st.warning(f"Prediction performance report could not be archived to GitHub ({type(upload_error).__name__}). Check GITHUB_REPORT_TOKEN and GitHub permissions.")
        st.subheader("Prediction performance summary")
        st.caption(
            "This evaluates saved pre-kickoff forecasts as verified results arrive; "
            "it is not a retrospective historical walk-forward backtest."
        )
        if st.session_state.get("_latest_performance_report_github_url"):
            st.caption("Prediction performance report is archived in GitHub automatically.")
            st.markdown(
                f"[Open latest performance report]({st.session_state['_latest_performance_report_github_url']})"
                + (
                    f" · [Open timestamped archive]({st.session_state['_latest_performance_report_github_archive_url']})"
                    if st.session_state.get("_latest_performance_report_github_archive_url") else ""
                )
            )
        st.write(f"Pre-match forecasts: {report['pre_match_predictions']} • Completed and scored: {report['completed_pre_match_predictions']}")
        st.subheader("Prediction eligibility audit")
        audit = report["eligibility_audit"]
        audit_rows = [
            {"Category": "Total saved records", "Count": audit["records_total"]},
            {"Category": "Valid pre-kickoff records", "Count": audit["valid_pre_kickoff_records"]},
            {"Category": "Missing prediction timestamp", "Count": audit["missing_prediction_timestamp"]},
            {"Category": "Missing kickoff timestamp", "Count": audit["missing_kickoff_timestamp"]},
            {"Category": "Recorded at/after kickoff", "Count": audit["at_or_after_kickoff"]},
            {"Category": "Invalid probability sets", "Count": audit["invalid_probabilities"]},
            {"Category": "Unidentifiable pre-match records", "Count": audit["unidentifiable_pre_match_records"]},
            {"Category": "Duplicate records excluded", "Count": audit["duplicate_records_excluded"]},
            {"Category": "Unique pre-match fixtures", "Count": audit["unique_pre_match_fixtures"]},
            {"Category": "Awaiting a final score", "Count": audit["awaiting_valid_score"]},
            {"Category": "Score entered but not independently verified", "Count": audit["scores_present_but_unverified"]},
            {"Category": "Completed with independently verified scores", "Count": audit["completed_with_verified_scores"]},
        ]
        st.dataframe(pd.DataFrame(audit_rows), use_container_width=True, hide_index=True)
        st.caption("Only final scores carrying the exact Sportmonks fixture, team, competition, season and verification timestamp trail are included in accuracy, Brier and log-loss metrics. Manually entered or otherwise unverified scores remain visible in the ledger but are excluded.")
        if report["duplicate_records_excluded"]:
            st.caption(f"Excluded {report['duplicate_records_excluded']} repeated forecast record(s); only the latest valid pre-kickoff forecast per identifiable fixture is scored.")
        if report["unidentifiable_pre_match_records"]:
            st.warning(f"{report['unidentifiable_pre_match_records']} pre-kickoff record(s) lack enough fixture identity to be scored safely.")
        st.subheader("Historical performance dashboard")
        history = report.get("performance_history", [])
        with st.expander("Archived historical coverage validation", expanded=True):
            archive_dir = Path(__file__).resolve().parent / "reports" / "prediction_performance" / "archive"
            latest_report_path = archive_dir.parent / "latest.json"
            archived_reports, archive_load_audit = load_archived_performance_reports(
                archive_dir, latest_report_path=latest_report_path
            )
            historical_validation = build_historical_coverage_validation(
                archived_reports,
                archive_load_audit=archive_load_audit,
                minimum_verified_fixtures=30,
            )
            validation = historical_validation["summary"]
            st.caption(
                "Archived reports are repeated snapshots, not independent matches. "
                "Fixtures are deduplicated by competition, kickoff and home/away teams; "
                "only forecasts recorded before kickoff with a score-consistent verified outcome count."
            )
            validation_columns = st.columns(4)
            for column, label, key in zip(
                validation_columns,
                ("Reports scanned", "Unique verified fixtures", "Repeated snapshots", "Invalid rows"),
                ("reports_scanned", "unique_verified_fixtures", "duplicate_snapshot_rows", "invalid_history_rows"),
            ):
                with column:
                    column.metric(label, validation[key])
            if validation["sample_status"] == "sample_sufficient_descriptive_only":
                st.success(
                    f"{validation['unique_verified_fixtures']} unique verified fixtures meet the "
                    "minimum descriptive sample. This is not permission to alter provider priorities or model weights."
                )
            else:
                st.warning(
                    f"Only {validation['unique_verified_fixtures']} unique verified fixtures are available; "
                    f"{max(0, 30 - validation['unique_verified_fixtures'])} more are needed to reach the "
                    "30-fixture descriptive minimum. No historical reliability claim is made."
                )
            st.caption(
                f"Ambiguous fixtures excluded: {validation['ambiguous_fixtures_excluded']} · "
                f"Report load errors: {validation['archive_load_errors']} · "
                f"Reported-vs-observed count mismatches: {validation['report_count_mismatches']}"
            )
            st.json({
                "sample_status": validation["sample_status"],
                "accuracy_pct": historical_validation["metrics"]["accuracy_pct"],
                "accuracy_95pct_wilson_interval": historical_validation["metrics"]["accuracy_95pct_wilson_interval"],
                "historical_validation_passed": historical_validation["historical_validation_passed"],
                "provider_priority_modified": historical_validation["provider_priority_modified"],
                "prediction_weights_modified": historical_validation["prediction_weights_modified"],
            })
        if history:
            history_frame = pd.DataFrame(history)
            history_frame["kickoff_date"] = pd.to_datetime(
                history_frame["kickoff_at"], utc=True, errors="coerce"
            )
            history_frame = history_frame.dropna(subset=["kickoff_date"]).sort_values("kickoff_date")
            if not history_frame.empty:
                history_frame["cumulative_accuracy_pct"] = (
                    history_frame["correct"].astype(float).expanding().mean() * 100
                )
                history_frame["cumulative_brier"] = history_frame["brier"].astype(float).expanding().mean()
                h1, h2, h3 = st.columns(3)
                h1.metric("Verified pre-match fixtures", len(history_frame))
                h2.metric("Correct predictions", int(history_frame["correct"].sum()))
                h3.metric(
                    "Historical accuracy",
                    f"{history_frame['correct'].mean() * 100:.1f}%",
                )
                st.caption("Each point represents one unique fixture, using the latest valid pre-kickoff forecast and an exact verified final score. Lower Brier score is better.")
                st.write("Cumulative prediction accuracy")
                st.line_chart(
                    history_frame.set_index("kickoff_date")[["cumulative_accuracy_pct"]]
                )
                st.write("Cumulative multiclass Brier score")
                st.line_chart(
                    history_frame.set_index("kickoff_date")[["cumulative_brier"]]
                )
                st.write("Verified match-by-match history")
                st.dataframe(
                    history_frame[[
                        "kickoff_at", "competition", "home_team", "away_team",
                        "score", "predicted_outcome", "actual_outcome", "correct",
                        "top_confidence_pct", "brier", "log_loss",
                    ]],
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.info("No completed pre-match fixtures have a usable kickoff date for the history chart.")
        else:
            st.info("The historical dashboard will populate as eligible pre-match forecasts receive verified final scores.")

        market_metrics = report.get("market_metrics", {})
        if market_metrics:
            market_rows = [
                {
                    "Market": market.replace("_", " ").upper(),
                    "Verified matches": metrics.get("matches", 0),
                    "Accuracy (%)": metrics.get("accuracy_pct"),
                    "Brier score": metrics.get("brier"),
                    "Log loss": metrics.get("log_loss"),
                    "Mean confidence (%)": metrics.get("mean_binary_confidence_pct"),
                }
                for market, metrics in market_metrics.items()
            ]
            st.subheader("Additional market performance")
            st.dataframe(pd.DataFrame(market_rows), use_container_width=True, hide_index=True)
        calibration = report.get("top_outcome_calibration", {})
        st.subheader("Confidence calibration")
        st.caption(
            "Top-outcome confidence compared with observed hit rate, using only "
            "deduplicated pre-kickoff forecasts with independently verified final scores. "
            "Sparse bins are descriptive and are not proof of calibration."
        )
        if calibration.get("matches"):
            st.dataframe(
                pd.DataFrame(calibration.get("bins", [])),
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.info("Calibration bins will populate as forecasts receive independently verified final scores.")

        sample_assessment = report.get("evaluation_sample_assessment", {})
        if sample_assessment.get("status") == "insufficient_sample":
            st.warning(sample_assessment.get("message", "Evaluation sample is too small for reliability claims."))
        elif sample_assessment.get("status") == "no_verified_results":
            st.info(sample_assessment.get("message", "No verified completed predictions are available yet."))
        elif sample_assessment.get("status") == "descriptive_sample":
            st.caption(sample_assessment.get("message", "Evaluation metrics remain descriptive."))

        model_metrics = report["model"]
        opta_metrics = report["opta_same_fixtures"]
        m1, m2, m3 = st.columns(3)
        m1.metric("Model accuracy", f"{model_metrics['accuracy_pct']}%" if model_metrics["accuracy_pct"] is not None else "—")
        m2.metric("Model Brier score", f"{model_metrics['multiclass_brier']}" if model_metrics["multiclass_brier"] is not None else "—", help="Lower is better; multiclass score over home/draw/away.")
        m3.metric("Model log loss", f"{model_metrics['log_loss']}" if model_metrics["log_loss"] is not None else "—", help="Lower is better; penalizes confident incorrect forecasts.")
        st.subheader("Independent TipMaster consensus benchmark")
        st.caption(
            "TipMaster crowd shares are agreement distributions, not calibrated probabilities. "
            "They are scored descriptively only on uniquely matched fixtures with verified "
            "Sportmonks results; they never enter prediction generation or TVD."
        )
        st.markdown("[TipMaster source and methodology](https://tipmaster.de/agents/)")
        stored_tipmaster_records = st.session_state.get("tipmaster_benchmark_records", [])
        fetch_status = st.session_state.get("_tipmaster_fetch_status", "not_fetched")
        storage_status = st.session_state.get("_tipmaster_storage_status", "not_configured")
        last_attempt = st.session_state.get("_tipmaster_last_attempt", "not attempted")
        last_success = st.session_state.get("_tipmaster_last_success", "not yet refreshed")
        refresh_counts = st.session_state.get("_tipmaster_refresh_counts", {})
        d1, d2, d3 = st.columns(3)
        d1.metric("Stored benchmark records", len(stored_tipmaster_records))
        d2.metric(
            "Neon persistence",
            "Connected" if storage_status == "connected" else storage_status.replace("_", " ").title(),
        )
        d3.metric("Feed refresh", fetch_status.replace("_", " ").title())
        st.caption(
            f"Last refresh attempt: {last_attempt} · Last successful fetch: {last_success}"
        )
        if refresh_counts:
            st.caption(f"Latest feed counts: {refresh_counts}")
        if storage_status == "not_configured":
            st.warning(
                "Neon persistence is not configured in this deployment. Add DATABASE_URL "
                "to the app's Streamlit secrets before expecting benchmark records to survive restarts."
            )
        elif str(storage_status).startswith("storage_error:"):
            st.error(
                f"Neon storage check failed ({storage_status}). The benchmark may only be available "
                "in this browser session until the database connection is fixed."
            )
        if str(fetch_status).startswith("error:"):
            st.error(
                f"TipMaster feed refresh failed ({fetch_status}). Check the app logs for the underlying error."
            )
        st.write(
            f"Verified fixtures matched to TipMaster: "
            f"{tipmaster_report['matched_verified_fixtures']} / "
            f"{tipmaster_report['completed_verified_model_fixtures']}"
        )
        if tipmaster_report["groups"]:
            tipmaster_rows = []
            for group_id, metrics in tipmaster_report["groups"].items():
                tipmaster_rows.append({
                    "TipMaster cohort": group_id,
                    "Matched fixtures": metrics["matches"],
                    "Mean cohort size": metrics["mean_cohort_size"],
                    "Consensus accuracy (%)": metrics["crowd_consensus_accuracy_pct"],
                    "Distributional Brier": metrics["distributional_brier"],
                    "Distributional log loss": metrics["distributional_log_loss"],
                    "Model Brier on same fixtures": metrics["model_same_fixtures"]["multiclass_brier"],
                    "Model log loss on same fixtures": metrics["model_same_fixtures"]["log_loss"],
                })
            st.dataframe(pd.DataFrame(tipmaster_rows), use_container_width=True, hide_index=True)
        else:
            st.info(
                "No TipMaster matches are currently eligible for same-fixture scoring. "
                "The comparison will populate only when exact team/competition/kickoff "
                "matches receive independently verified final scores."
            )
        st.caption(
            f"Unmatched verified fixtures: {tipmaster_report['unmatched_verified_fixtures']} · "
            f"Ambiguous matches excluded: {tipmaster_report['ambiguous_fixture_matches_excluded']} · "
            f"Invalid benchmark rows excluded: {tipmaster_report['invalid_benchmark_records_excluded']}. "
            "Lower distributional Brier/log loss is better, but these are not calibration claims."
        )
        if report["opta_comparable_fixtures"]:
            st.write(f"Opta comparison on the same {report['opta_comparable_fixtures']} completed fixtures")
            o1, o2, o3 = st.columns(3)
            o1.metric("Opta accuracy", f"{opta_metrics['accuracy_pct']}%")
            o2.metric("Opta Brier score", f"{opta_metrics['multiclass_brier']}")
            o3.metric("Opta log loss", f"{opta_metrics['log_loss']}")
        else:
            st.info("No Opta benchmark has been captured for a completed fixture yet. Add published Opta probabilities before kickoff to enable a fair same-match comparison.")
        st.write("Player-stat snapshots captured before kickoff:", report["player_snapshots_pre_kickoff"])
        st.write("Team-season snapshots captured before kickoff:", report["team_snapshots_pre_kickoff"])
        st.write(
            "Complete Sportmonks player-availability snapshots captured before kickoff:",
            report["availability_snapshots_pre_kickoff"],
        )
        if report["availability_snapshot_coverage_by_competition"]:
            st.json(report["availability_snapshot_coverage_by_competition"])
        if report["player_snapshot_coverage_by_competition"]:
            st.json(report["player_snapshot_coverage_by_competition"])
        if report["model_metrics_by_competition"]:
            st.write("Model results by competition")
            st.dataframe(pd.DataFrame(report["model_metrics_by_competition"]).T, use_container_width=True)
        st.download_button(
            "Download prediction ledger CSV",
            data=pd.DataFrame(st.session_state["prediction_ledger"]).to_csv(index=False).encode("utf-8"),
            file_name="football_prediction_ledger.csv",
            mime="text/csv",
            use_container_width=True,
            on_click="ignore",
        )
        st.caption("Only forecasts timestamped before kickoff are scored. Player-stat snapshots after kickoff are excluded from validation to prevent future-data leakage. No weights are changed by this report.")
    else:
        st.info("No predictions have been logged in this session yet. Make a prediction to start the ledger, or import an existing CSV.")

with st.expander("Layer 2 data rules"):
    st.markdown("""
    - Data providers: Sportmonks for current seasons; API-Football for supported historical seasons (2022–2024).
    - Optional Highlightly and API Ninjas recent-result corroboration is diagnostic only; it does not replace Layer 2 inputs.
    - Ten most recent completed matches are requested per team.
    - Latest five matches carry 60% of history weight; matches 6–10 carry 40%.
    - Home and away performance are calculated from matches at that venue.
    - Opponent strength is derived from competition standings; unavailable ranks stay unknown.
    - Injuries are displayed, but no arbitrary availability score is assigned.
    - Tactical indicators use returned statistics only; absent metrics remain unknown.
    - Existing Layer 1 component weights and TVD logic are retained.
    - Standard predictions require all seven agreed top-level components and all four tactical subcomponents for both teams. Missing required evidence blocks the standard prediction; weights are never redistributed and missing data is never imputed.
    """)