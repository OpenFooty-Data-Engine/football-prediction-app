"""Evidence aggregation scoped to the selected fixture. Missing evidence is never imputed."""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any


def _block_if(condition: bool, blockers: list[str], reason: str) -> None:
    if condition:
        blockers.append(reason)


def _identity(row: dict, *keys: str) -> str | None:
    for key in keys:
        value = row.get(key)
        if value not in (None, ""):
            return str(value)
    return None


def _selected_team_rows(teams: list, fixture_teams: dict) -> tuple[list[dict], list[str]]:
    """Match aggregate Layer 2 rows only by exact canonical team identity."""
    selected_ids = {
        _identity(fixture_teams.get(side, {}) if isinstance(fixture_teams.get(side), dict) else {},
                  "canonical_team_id", "team_id")
        for side in ("home", "away")
    }
    selected_ids.discard(None)
    if len(selected_ids) != 2:
        return [], ["layer2_fixture_team_identity_missing"]
    matched = [
        row for row in teams
        if isinstance(row, dict)
        and _identity(row, "canonical_team_id", "team_id") in selected_ids
    ]
    matched_ids = {
        _identity(row, "canonical_team_id", "team_id") for row in matched
    }
    if matched_ids != selected_ids:
        return matched, ["layer2_selected_team_evidence_missing"]
    return matched, []


def assess(payloads: dict[str, Any], reports: dict[str, dict], workstreams: dict[str, dict], fixture: dict | None) -> dict:
    blockers: list[str] = []
    partial: list[str] = []
    for name, report in reports.items():
        if report.get("status") != "current":
            blockers.append(f"report_{name}_{report.get('status', 'unverified')}")
    for name, status in workstreams.items():
        workstream_status = status.get("status", "unverified")
        if workstream_status in {"blocked", "invalid", "unverified", "missing", "stale"}:
            blockers.append(f"workstream_{name}_{workstream_status}")
        elif workstream_status != "current":
            partial.append(f"workstream_{name}_{workstream_status}")

    comp = payloads.get("competition_readiness") or {}
    comp_rows = comp.get("competitions") or comp.get("rows") or []
    if not isinstance(comp_rows, list) or not comp_rows:
        blockers.append("competition_season_evidence_rows_missing")
        comp_rows = []
    if fixture is None:
        summary = comp.get("summary") if isinstance(comp.get("summary"), dict) else {}
        if comp_rows and summary.get("prediction_ready", 0) == 0:
            blockers.append("no_competition_season_currently_prediction_ready")
        if any(isinstance(row, dict) and isinstance(row.get("readiness"), dict)
               and row["readiness"].get("prediction_ready") is False for row in comp_rows):
            blockers.append("one_or_more_competition_seasons_not_prediction_ready")
    else:
        f_comp = fixture.get("fixture") if isinstance(fixture.get("fixture"), dict) else {}
        competition_id = str(f_comp.get("competition_id") or "")
        season_id = str(f_comp.get("season_id") or "")
        selected_competitions = [
            row for row in comp_rows if isinstance(row, dict)
            and _identity(row, "canonical_competition_id", "competition_id") == competition_id
            and _identity(row, "canonical_season_id", "season_id") == season_id
        ]
        if not competition_id or not season_id or not selected_competitions:
            blockers.append("selected_competition_season_evidence_missing")
        elif any(
            (row.get("readiness") or {}).get("prediction_ready") is not True
            for row in selected_competitions if isinstance(row.get("readiness"), dict)
        ) or any(not isinstance(row.get("readiness"), dict) for row in selected_competitions):
            blockers.append("selected_competition_season_not_prediction_ready")
        if any(
            isinstance(row, dict)
            and _identity(row, "canonical_competition_id", "competition_id") != competition_id
            and isinstance(row.get("readiness"), dict)
            and row["readiness"].get("prediction_ready") is False
            for row in comp_rows
        ):
            partial.append("non_selected_competition_seasons_not_prediction_ready")

    layer2 = payloads.get("layer2_history_parity") or {}
    if layer2.get("selection_errors"):
        blockers.append("layer2_parity_selection_errors")
    teams = layer2.get("teams")
    if not isinstance(teams, list) or not teams:
        blockers.append("layer2_team_history_evidence_missing")
        teams = []
    if fixture is not None and teams:
        fixture_teams = fixture.get("teams") if isinstance(fixture.get("teams"), dict) else {}
        scoped_teams, scope_errors = _selected_team_rows(teams, fixture_teams)
        blockers.extend(scope_errors)
        selected_ids = {
            _identity(fixture_teams.get(side, {}) if isinstance(fixture_teams.get(side), dict) else {},
                      "canonical_team_id", "team_id")
            for side in ("home", "away")
        }
        selected_ids.discard(None)
        non_selected = [
            row for row in teams if isinstance(row, dict)
            and _identity(row, "canonical_team_id", "team_id") not in selected_ids
        ]
        if any(
            row.get("canonical_history_count", 0) < 5
            or row.get("canonical_history_diagnostics", {}).get("history_integrity_status") not in (None, "ok")
            or any(row.get("canonical_history_diagnostics", {}).get(key, 0) for key in (
                "statistics_conflict_count", "statistics_invalid_value_count",
                "opponent_statistics_conflict_count",
            ))
            or row.get("canonical_history_diagnostics", {}).get("matches_with_complete_core_statistics", 0) < 10
            for row in non_selected
        ):
            partial.append("non_selected_team_history_or_statistics_gaps")
    else:
        scoped_teams = teams
        if any(not isinstance(row, dict) or row.get("canonical_history_count", 0) < 5 for row in scoped_teams):
            blockers.append("layer2_minimum_five_match_history_not_met")

    for row in scoped_teams:
        if not isinstance(row, dict):
            blockers.append("layer2_selected_team_row_invalid")
            continue
        diagnostics = row.get("canonical_history_diagnostics") or {}
        if diagnostics.get("history_integrity_status") not in (None, "ok"):
            blockers.append("layer2_history_integrity_failure")
        if (diagnostics.get("statistics_conflict_count", 0)
                or diagnostics.get("statistics_invalid_value_count", 0)
                or diagnostics.get("opponent_statistics_conflict_count", 0)):
            blockers.append("layer2_statistics_or_opponent_evidence_conflicts")
        if diagnostics.get("matches_with_complete_core_statistics", 0) < 10:
            blockers.append("layer2_core_statistics_incomplete")

    identity = payloads.get("provider_identity_parity") or {}
    providers = identity.get("providers") or []
    if not providers:
        blockers.append("provider_identity_evidence_missing")
    if fixture is None:
        blockers.append("fixture_specific_evidence_not_supplied")
    else:
        required_fixture = ("fixture", "teams", "engine_gate", "app_contract")
        for key in required_fixture:
            if not isinstance(fixture.get(key), dict):
                blockers.append(f"fixture_evidence_{key}_missing")
        f = fixture.get("fixture") if isinstance(fixture.get("fixture"), dict) else {}
        _block_if(not f.get("canonical_fixture_id"), blockers, "canonical_fixture_identity_missing")
        _block_if(not f.get("competition_id") or not f.get("season_id"), blockers, "canonical_competition_season_missing")
        _block_if(f.get("status") != "scheduled", blockers, "fixture_not_confirmed_scheduled")
        kickoff = f.get("kickoff_utc")
        if not isinstance(kickoff, str) or not kickoff.endswith(("Z", "+00:00")):
            blockers.append("fixture_kickoff_missing_or_not_utc")
        else:
            try:
                when = datetime.fromisoformat(kickoff.replace("Z", "+00:00"))
                _block_if(when <= datetime.now(timezone.utc), blockers, "fixture_kickoff_not_in_future")
            except ValueError:
                blockers.append("fixture_kickoff_invalid")
        for side in ("home", "away"):
            team = (fixture.get("teams") or {}).get(side) if isinstance(fixture.get("teams"), dict) else None
            if not isinstance(team, dict):
                blockers.append(f"{side}_team_evidence_missing")
                continue
            matches = team.get("completed_matches")
            if not isinstance(matches, list) or len(matches) < 5:
                blockers.append(f"{side}_history_below_five_matches")
            elif len(matches) < 10:
                partial.append(f"{side}_history_below_ten_match_target")
            if isinstance(matches, list) and any(not isinstance(m, dict) or m.get("goals_for") is None or m.get("goals_against") is None for m in matches[:10]):
                blockers.append(f"{side}_history_scores_missing")
            if isinstance(matches, list) and any(not isinstance(m, dict) or m.get("opponent_strength") is None for m in matches[:10]):
                blockers.append(f"{side}_opponent_strength_missing")
            tactical = team.get("tactical_evidence")
            if not isinstance(tactical, dict) or any(tactical.get(k) is None for k in ("playing_style", "defensive_structure", "attacking_approach", "tactical_compatibility")):
                blockers.append(f"{side}_tactical_evidence_incomplete")
            availability = team.get("player_availability")
            if not isinstance(availability, dict) or availability.get("status") not in ("available", "known_limited", "unknown_with_reason"):
                blockers.append(f"{side}_player_availability_state_unverified")
        engine = fixture.get("engine_gate") if isinstance(fixture.get("engine_gate"), dict) else {}
        if engine.get("prediction_ready") is not True or engine.get("blockers"):
            blockers.append("engine_fixture_gate_not_ready")
        contract = fixture.get("app_contract") if isinstance(fixture.get("app_contract"), dict) else {}
        if contract.get("compatible") is not True or contract.get("read_only") is not True:
            blockers.append("app_engine_contract_not_verified_read_only")
    learning = payloads.get("learning_governance") or {}
    safety = learning.get("safety") or {}
    if safety.get("live_model_modified") is True or safety.get("model_weights_modified") is True or safety.get("tvd_modified") is True:
        blockers.append("model_governance_safety_violation")
    blockers = sorted(set(blockers))
    partial = sorted(set(partial))
    status = "BLOCKED" if blockers else "PARTIALLY_READY" if partial else "READY"
    return {
        "status": status,
        "blockers": blockers,
        "limitations": partial,
        "workstreams_current": sum(1 for x in workstreams.values() if x.get("status") == "current"),
        "workstreams_total": len(workstreams),
        "model_policy": {"weights_changed": False, "tvd_changed": False, "last_ten_policy_changed": False, "missing_values_imputed": False},
        "side_effects": {"provider_requests": 0, "database_writes": 0, "prediction_writes": 0, "training_runs": 0},
    }
