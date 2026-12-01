"""Read-only validator for OpenFooty standings reconstruction v1."""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
from typing import Any, Mapping

from jsonschema import Draft202012Validator, FormatChecker


_SCHEMA = Path(__file__).resolve().parent / "contracts" / "standings-reconstruction.v1.schema.json"


class OpenFootyStandingsEvidenceError(ValueError):
    """A standings artifact violates the shared engine contract."""


def _instant(value: Any, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        raise OpenFootyStandingsEvidenceError(f"{field} must be timezone-aware") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise OpenFootyStandingsEvidenceError(f"{field} must be timezone-aware")
    return parsed


def _validate_stats(stats: Mapping[str, Any], label: str) -> None:
    if stats["played"] != stats["wins"] + stats["draws"] + stats["losses"]:
        raise OpenFootyStandingsEvidenceError(f"{label} played does not equal W+D+L")
    if stats["goal_difference"] != stats["goals_for"] - stats["goals_against"]:
        raise OpenFootyStandingsEvidenceError(f"{label} goal difference does not reconcile")
    if stats["clean_sheets"] > stats["played"]:
        raise OpenFootyStandingsEvidenceError(f"{label} clean sheets exceed played matches")


def validate_openfooty_standings_evidence(value: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise OpenFootyStandingsEvidenceError("standings evidence must be an object")
    schema = json.loads(_SCHEMA.read_text(encoding="utf-8"))
    errors = sorted(Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(value), key=lambda item: list(item.path))
    if errors:
        issue = errors[0]
        raise OpenFootyStandingsEvidenceError(f"standings schema violation at {list(issue.path)}: {issue.message}")

    as_of = _instant(value["as_of_utc"], "as_of_utc")
    knowledge = _instant(value["knowledge_cutoff_utc"], "knowledge_cutoff_utc")
    if knowledge < as_of:
        raise OpenFootyStandingsEvidenceError("knowledge cutoff cannot precede standings as-of cutoff")
    expected_mode = "AS_OF_KNOWN_EVIDENCE" if knowledge == as_of else "RETROSPECTIVE_OFFICIAL_RECONSTRUCTION"
    if value["evidence_knowledge_mode"] != expected_mode:
        raise OpenFootyStandingsEvidenceError("evidence knowledge mode contradicts its cutoffs")

    fixture_ids = value["included_fixture_ids"]
    if len(fixture_ids) != len(set(fixture_ids)):
        raise OpenFootyStandingsEvidenceError("included fixture IDs must be unique")
    rows = value["rows"]
    team_ids = [row["team_id"] for row in rows]
    row_by_team = {row["team_id"]: row for row in rows}
    if len(team_ids) != len(set(team_ids)):
        raise OpenFootyStandingsEvidenceError("standings rows contain duplicate team IDs")
    if team_ids != sorted(team_ids):
        raise OpenFootyStandingsEvidenceError("standings rows must use deterministic team-ID ordering")

    if value["result_coverage_status"] == "OFFICIAL_RESULT_REGISTER_COMPLETE" and not value["result_coverage_evidence_ref"]:
        raise OpenFootyStandingsEvidenceError("complete result register requires a retained evidence reference")
    points_system = value["points_system"]
    if value["points_system_status"] == "OFFICIAL_RULE_VERIFIED":
        if not isinstance(points_system, Mapping) or points_system.get("evidence_ref") != value["points_system_evidence_ref"]:
            raise OpenFootyStandingsEvidenceError("verified points system and evidence reference must agree")
    elif points_system is not None or value["points_system_evidence_ref"] is not None:
        raise OpenFootyStandingsEvidenceError("unverified points system cannot carry calculated rule values")

    applied_deltas: dict[str, int] = {}
    for event in value["applied_events"]:
        if not isinstance(event, Mapping) or not isinstance(event.get("team_id"), str) or not isinstance(event.get("points_delta"), int):
            raise OpenFootyStandingsEvidenceError("applied deduction event is malformed")
        applied_deltas[event["team_id"]] = applied_deltas.get(event["team_id"], 0) + event["points_delta"]

    for row in rows:
        if points_system is not None:
            expected_before = (
                row["overall"]["wins"] * points_system["win"]
                + row["overall"]["draws"] * points_system["draw"]
                + row["overall"]["losses"] * points_system["loss"]
            )
            if row["points_before_deductions"] != expected_before:
                raise OpenFootyStandingsEvidenceError("points before deductions do not reconcile to verified rules")
        if value["event_coverage_status"] != "OFFICIAL_REGISTER_COMPLETE" and row["points_after_explicit_deductions"] is not None:
            raise OpenFootyStandingsEvidenceError("deducted points require complete official event-register evidence")
        if value["event_coverage_status"] == "OFFICIAL_REGISTER_COMPLETE" and points_system is None and row["points_after_explicit_deductions"] is not None:
            raise OpenFootyStandingsEvidenceError("deducted points require verified points-system evidence")
        if row["points_after_explicit_deductions"] is not None:
            expected_after = row["points_before_deductions"] + applied_deltas.get(row["team_id"], 0)
            if row["points_after_explicit_deductions"] != expected_after:
                raise OpenFootyStandingsEvidenceError("points after deductions do not reconcile to applied events")
        if row["points"] is not None and row["points"] != row["points_after_explicit_deductions"]:
            raise OpenFootyStandingsEvidenceError("final points do not match as-of deducted points")
        for scope in ("overall", "home", "away"):
            _validate_stats(row[scope], f"{row['team_id']}:{scope}")
        for field in ("played", "wins", "draws", "losses", "goals_for", "goals_against", "goal_difference", "clean_sheets"):
            if row["home"][field] + row["away"][field] != row["overall"][field]:
                raise OpenFootyStandingsEvidenceError(f"{row['team_id']} home/away {field} does not reconcile to overall")
        if row["table_position"] is not None:
            raise OpenFootyStandingsEvidenceError("unverified table ranking cannot be exposed")
        strength = row["opponent_strength"]
        if strength is not None:
            if row["opponent_strength_status"] != "MEAN_OPPONENT_POINTS_PER_MATCH":
                raise OpenFootyStandingsEvidenceError("opponent strength status contradicts its summary")
            opponent_ids = strength["opponent_team_ids"]
            if strength["opponent_match_count"] != len(opponent_ids) or strength["unique_opponent_count"] != len(set(opponent_ids)):
                raise OpenFootyStandingsEvidenceError("opponent strength sample counts do not reconcile")
            if strength["opponent_match_count"] != row["overall"]["played"]:
                raise OpenFootyStandingsEvidenceError("opponent strength sample must cover every accepted team match")
            rates = []
            for opponent_id in opponent_ids:
                opponent = row_by_team.get(opponent_id)
                if opponent is None or opponent["points"] is None or opponent["overall"]["played"] <= 0:
                    raise OpenFootyStandingsEvidenceError("opponent strength references unavailable opponent points")
                rates.append(opponent["points"] / opponent["overall"]["played"])
            expected_strength = round(sum(rates) / len(rates), 6)
            if strength["mean_opponent_points_per_match"] != expected_strength:
                raise OpenFootyStandingsEvidenceError("opponent strength does not reconcile to as-of opponent points")
        elif row["opponent_strength_status"] == "MEAN_OPPONENT_POINTS_PER_MATCH":
            raise OpenFootyStandingsEvidenceError("opponent strength status claims a missing summary")
        if value["points_system_status"] == "UNVERIFIED" and row["points_before_deductions"] is not None:
            raise OpenFootyStandingsEvidenceError("points cannot be calculated without verified competition points rules")
        if value["result_coverage_status"] != "OFFICIAL_RESULT_REGISTER_COMPLETE" and row["points"] is not None:
            raise OpenFootyStandingsEvidenceError("final points require complete official result-register evidence")
        if value["event_coverage_status"] != "OFFICIAL_REGISTER_COMPLETE" and row["points"] is not None:
            raise OpenFootyStandingsEvidenceError("final points require complete official deduction-register evidence")

    if value["canonical_standings_eligible"] or value["model_feature_eligible"]:
        raise OpenFootyStandingsEvidenceError("v1 standings evidence is not eligible for canonical promotion or model features")
    if value["standings_status"] != "RECONSTRUCTED_WITH_UNRESOLVED_EVIDENCE":
        raise OpenFootyStandingsEvidenceError("v1 reconstruction must retain unresolved ranking/evidence status")
    if value["table_ranking_status"] != "NOT_APPLIED_OFFICIAL_COMPETITION_RULE_REQUIRED":
        raise OpenFootyStandingsEvidenceError("official competition tie-break rules have not been applied")
    strength_status = value["opponent_strength_status"]
    if strength_status not in {"NOT_COMPUTED_REQUIRES_COMPLETE_VALIDATED_TABLE","COMPUTED_FOR_ALL_TEAMS","PARTIAL_INSUFFICIENT_OPPONENT_HISTORY"}:
        raise OpenFootyStandingsEvidenceError("unknown opponent strength status")
    if strength_status == "NOT_COMPUTED_REQUIRES_COMPLETE_VALIDATED_TABLE" and any(row["opponent_strength"] is not None for row in rows):
        raise OpenFootyStandingsEvidenceError("unreconciled standings cannot expose opponent strength")
    if strength_status == "COMPUTED_FOR_ALL_TEAMS" and any(row["opponent_strength"] is None for row in rows):
        raise OpenFootyStandingsEvidenceError("complete opponent strength status requires every team summary")
    if strength_status == "PARTIAL_INSUFFICIENT_OPPONENT_HISTORY" and all(row["opponent_strength"] is not None for row in rows):
        raise OpenFootyStandingsEvidenceError("partial opponent strength status requires at least one incomplete team summary")

    reconciled = value["reconciliation_status"] == "RESULTS_AND_POINTS_RECONCILED"
    if reconciled:
        if value["points_system_status"] != "OFFICIAL_RULE_VERIFIED" or value["result_coverage_status"] != "OFFICIAL_RESULT_REGISTER_COMPLETE" or value["event_coverage_status"] != "OFFICIAL_REGISTER_COMPLETE" or value["excluded_fixtures"]:
            raise OpenFootyStandingsEvidenceError("reconciled points contradict incomplete rules, result or event evidence")
        if any(row["points"] is None for row in rows):
            raise OpenFootyStandingsEvidenceError("reconciled result requires final points for every team")
    elif any(row["points"] is not None for row in rows):
        raise OpenFootyStandingsEvidenceError("unreconciled result cannot expose final points")

    return {"valid": True, "contract_version": value["contract_version"], "team_count": len(rows), "fixture_count": len(fixture_ids)}
