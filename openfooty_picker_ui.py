"""Read-only OpenFooty v2 fixture-picker UI, extracted from the Streamlit entry point."""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from openfooty_client import OpenFootyTriggerClient
from openfooty_freshness_policy import load_openfooty_freshness_limits
from openfooty_prediction_gate import (
    assess_openfooty_prediction_action,
    openfooty_stage_mapping_fitted,
)
from picker_filters import (
    ALL_COMPETITIONS,
    SORT_OPTIONS,
    catalogue_counts,
    competition_options,
    filter_rows,
    sort_rows,
)


def render_openfooty_picker(st, *, token=None, client_factory=OpenFootyTriggerClient):
    """Render the read-only picker.

    ``token`` and ``client_factory`` let tests render the configured path without
    Streamlit secrets or a live engine workflow.
    """
    def new_client():
        return client_factory(openfooty_token, max_wait_seconds=180)

    with st.expander("OpenFooty canonical fixture picker — v2 read-only", expanded=True):
        st.caption(
            "Uses the engine's versioned v2 selection catalogue. Only fixtures with reviewed "
            "canonical identity, schedule confirmation, exact kickoff, valid provenance and "
            "freshness are selectable. No provider fallback or prediction execution occurs here."
        )
        if token is None:
            try:
                openfooty_token = st.secrets.get("OPENFOOTY_GITHUB_TOKEN", "")
            except Exception:
                openfooty_token = ""
        else:
            openfooty_token = token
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
            of_stage = st.selectbox(
                "Forecast stage", ["early", "updated", "final"], index=0,
                key="openfooty_forecast_stage",
                help=(
                    "Early = seven or more days before kickoff; updated = T-3 to T-1; "
                    "final = after confirmed team sheets. Each stage is assessed separately."
                ),
            )
            if st.button("Refresh OpenFooty v2 fixtures", key="openfooty_catalogue_search_button"):
                of_client = None
                try:
                    st.session_state["openfooty_unmatched_candidate_pages"] = []
                    st.session_state.pop("openfooty_unmatched_candidate_error", None)
                    st.session_state.pop("openfooty_unmatched_candidate_result", None)
                    of_client = new_client()
                    of_request_id = f"catalogue-{time.time_ns()}"
                    with st.spinner("Requesting the OpenFooty v2 fixture catalogue…"):
                        st.session_state["openfooty_catalogue_result"] = of_client.search_fixtures(
                            request_id=of_request_id,
                            search_term=of_search_term,
                            window_days=int(of_window_days),
                        )
                    st.session_state["openfooty_unmatched_candidate_pages"] = []
                    st.session_state.pop("openfooty_unmatched_candidate_error", None)
                    st.session_state.pop("openfooty_unmatched_candidate_result", None)
                    try:
                        with st.spinner("Requesting unmatched-candidate diagnostics…"):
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
                of_total, of_selectable = catalogue_counts(of_rows)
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
                    f"{of_total} candidate(s) · {of_selectable} selectable"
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
                of_visible = []
                if of_rows:
                    of_filter_columns = st.columns(2)
                    with of_filter_columns[0]:
                        of_competition = st.selectbox(
                            "Competition",
                            [ALL_COMPETITIONS, *competition_options(of_rows)],
                            key="openfooty_catalogue_competition_filter",
                        )
                    with of_filter_columns[1]:
                        of_team_filter = st.text_input(
                            "Filter loaded fixtures by team",
                            key="openfooty_catalogue_team_filter",
                        )
                    of_toggle_columns = st.columns(2)
                    with of_toggle_columns[0]:
                        of_selectable_only = st.toggle(
                            "Selectable only",
                            key="openfooty_catalogue_selectable_only",
                        )
                    with of_toggle_columns[1]:
                        of_sort_option = st.selectbox(
                            "Sort fixtures",
                            SORT_OPTIONS,
                            key="openfooty_catalogue_sort",
                        )
                    of_visible = sort_rows(
                        filter_rows(
                            of_rows,
                            competition=(
                                None if of_competition == ALL_COMPETITIONS else of_competition
                            ),
                            team=of_team_filter,
                            selectable_only=of_selectable_only,
                        ),
                        of_sort_option,
                    )
                    st.caption(f"Showing {len(of_visible)} of {of_total} fixture(s)")
                    if of_visible:
                        st.dataframe(pd.DataFrame([
                            {
                                "Home": row.get("home_team_name"),
                                "Away": row.get("away_team_name"),
                                "Kickoff UTC": row.get("kickoff", {}).get("kickoff_at_utc"),
                                "Competition": row.get("competition_id"),
                                "Source date": row.get("source_calendar_date"),
                                "Selectable": row.get("selection_ready"),
                                "Identity": row.get("canonical_identity", {}).get("status"),
                                "Schedule": row.get("lifecycle", {}).get("confirmation_status"),
                                "Freshness": row.get("freshness", {}).get("status"),
                                "Blockers": "; ".join(row.get("blockers", [])),
                            }
                            for row in of_visible
                        ]), use_container_width=True, hide_index=True)
                    else:
                        st.info(
                            "No fixture matches these filters. Clear the team filter or choose "
                            f"{ALL_COMPETITIONS}."
                        )
                else:
                    st.info("The catalogue returned no fixtures for this search and horizon.")
                of_ready_rows = [
                    row for row in of_visible if row.get("selection_ready") is True
                ]
                if of_visible and not of_ready_rows:
                    st.caption(
                        "None of the fixtures in view are selectable yet. The Blockers column "
                        "shows what the engine is still waiting for."
                    )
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
                            of_client = new_client()
                            of_request = {
                                "request_id": f"fixture-{time.time_ns()}",
                                "competition_id": of_selected_row["competition_id"],
                                "season_id": of_selected_row["season_id"],
                                "home_team": of_selected_row["home_team_name"],
                                "away_team": of_selected_row["away_team_name"],
                                "kickoff_date": of_selected_row["source_calendar_date"],
                            }
                            with st.spinner("Requesting the selected fixture's v2 evidence…"):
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
                            next_client = new_client()
                            with st.spinner("Loading the next unmatched-candidate page…"):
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
                of_contract_version = str(of_data.get("contract_version") or "")
                st.subheader("Selected fixture evidence")
                st.write(f"Response status: **{of_data.get('response_status', 'unknown')}**")
                st.write(
                    f"Canonical fixture: {of_identity.get('fixture_id') or 'unresolved'} · "
                    f"selection ready: {of_data.get('fixture_readiness', {}).get('selection_ready', False)}"
                )
                if of_contract_version == "openfooty-prediction-data-v2":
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
                else:
                    st.caption(
                        "The v2 app identity bridge is not applied to this response contract; "
                        "v3 canonical team IDs are shown directly."
                    )
                component_evidence = of_data_result.get("model_component_evidence")
                st.subheader("Model component evidence — read-only")
                if not isinstance(component_evidence, dict):
                    st.info(
                        "The Engine has not supplied the versioned model-component evidence "
                        "artifact for this fixture. Component readiness remains unknown; "
                        "the app does not infer scores or treat missing evidence as zero."
                    )
                else:
                    component_rows = [
                        {
                            "Component": name.replace("_", " ").title(),
                            "Weight": f"{item.get('weight_percent')}%",
                            "Evidence status": item.get("status", "unknown"),
                            "Score": item.get("score") if item.get("score") is not None else "—",
                            "Evidence references": len(item.get("evidence_refs", [])),
                            "Blockers": "; ".join(item.get("blockers", [])),
                        }
                        for name, item in component_evidence.get("components", {}).items()
                    ]
                    st.dataframe(
                        pd.DataFrame(component_rows),
                        use_container_width=True,
                        hide_index=True,
                    )
                    st.caption(
                        f"Contract: {component_evidence.get('contract_version')} · "
                        f"scoring enabled: {component_evidence.get('scoring_enabled')} · "
                        "This evidence display does not authorize prediction execution."
                    )
                    if component_evidence.get("blockers"):
                        st.warning(
                            "Model-component blockers: "
                            + "; ".join(component_evidence["blockers"])
                        )
                try:
                    if of_contract_version == "openfooty-prediction-data-v3":
                        from openfooty_v3_compatibility import (
                            adapt_openfooty_v3_response_to_model_profiles as _adapt,
                        )
                    else:
                        from openfooty_v2_compatibility import (
                            adapt_openfooty_v2_response_to_model_profiles as _adapt,
                        )

                    of_adapted = _adapt(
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
                        stage=of_stage,
                        mapping_fitted=openfooty_stage_mapping_fitted(of_stage),
                    )
                    st.subheader("Prediction action gate")
                    st.json(of_gate)
                    if of_gate.get("stage_readiness"):
                        stage_readiness = of_gate["stage_readiness"]
                        st.subheader(f"Forecast readiness — {stage_readiness.get('stage')}")
                        st.write(
                            f"**{stage_readiness.get('status')}** · "
                            f"evidence level: {stage_readiness.get('evidence_level')} · "
                            f"policy: {stage_readiness.get('policy_version')}"
                        )
                        if stage_readiness.get("blockers"):
                            st.warning(
                                "Readiness blockers: "
                                + "; ".join(stage_readiness["blockers"])
                            )
                        if stage_readiness.get("flags"):
                            st.info(
                                "Readiness warnings: "
                                + "; ".join(stage_readiness["flags"])
                            )
                    st.warning(
                        "Standard prediction remains disabled. The engine response supplies "
                        "evidence, not a fitted probability mapping; the app does not derive "
                        "scores or probabilities in the picker."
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
