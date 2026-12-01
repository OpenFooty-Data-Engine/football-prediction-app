"""Read-only validator for rule-based OpenFooty table ranking v1."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker


_SCHEMA = Path(__file__).resolve().parent / "contracts" / "table-ranking.v1.schema.json"
_SUPPORTED_RULES = {"DFL_2026_27","RFEF_PRIMERA_2026_27","RFEF_SEGUNDA_2026_27"}


class OpenFootyTableRankingError(ValueError):
    """A table-ranking artifact violates the shared engine contract."""


def validate_openfooty_table_ranking(value: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise OpenFootyTableRankingError("table ranking must be an object")
    schema=json.loads(_SCHEMA.read_text(encoding="utf-8"))
    errors=sorted(Draft202012Validator(schema,format_checker=FormatChecker()).iter_errors(value),key=lambda item:list(item.path))
    if errors:
        issue=errors[0]
        raise OpenFootyTableRankingError(f"ranking schema violation at {list(issue.path)}: {issue.message}")
    if value["canonical_standings_eligible"] or value["model_feature_eligible"]:
        raise OpenFootyTableRankingError("table ranking cannot promote canonical standings or model features")
    status=value["ranking_status"]
    rows=value["rows"]
    if status=="BLOCKED_RULE_EVIDENCE_OR_INPUT":
        if not value["blocked_reasons"] or rows or value["rule_evidence_ref"] is not None or value["rule_id"] is not None:
            raise OpenFootyTableRankingError("blocked ranking must retain reasons and expose no ranked rows")
        return {"valid":True,"ranking_status":status,"team_count":0}
    if value["blocked_reasons"] or not rows:
        raise OpenFootyTableRankingError("ranked output must have rows and no blocking reasons")
    if value["rule_id"] not in _SUPPORTED_RULES or not value["rule_evidence_ref"]:
        raise OpenFootyTableRankingError("ranked output requires a supported, evidenced rule")
    team_ids=[row["team_id"] for row in rows]
    if len(team_ids)!=len(set(team_ids)):
        raise OpenFootyTableRankingError("ranking contains duplicate team IDs")
    starts=[row["position_range_start"] for row in rows]
    if starts!=sorted(starts):
        raise OpenFootyTableRankingError("ranking rows must be ordered by position range")
    has_unresolved=False
    for row in rows:
        if row["position_range_end"]<row["position_range_start"]:
            raise OpenFootyTableRankingError("position range end precedes its start")
        if row["table_position"] is None:
            has_unresolved=True
            if not (
                row["tie_break_status"].startswith("UNRESOLVED_")
                or row["tie_break_status"] in {
                    "NEUTRAL_VENUE_DECIDER_REQUIRED",
                    "SHARED_TABLE_POSITION_ALL_IN_SEASON_CRITERIA_EXHAUSTED",
                }
            ):
                raise OpenFootyTableRankingError("null position lacks an explicit unresolved tie-break status")
        elif not row["position_range_start"] <= row["table_position"] <= row["position_range_end"]:
            raise OpenFootyTableRankingError("table position is outside its position range")
    if status=="RANKED" and has_unresolved:
        raise OpenFootyTableRankingError("ranked status contradicts unresolved positions")
    if status=="RANKED_WITH_UNRESOLVED_TIES" and not has_unresolved:
        raise OpenFootyTableRankingError("unresolved-ties status requires at least one unresolved position")
    return {"valid":True,"ranking_status":status,"team_count":len(rows)}
