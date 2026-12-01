"""Read-only consumer validation for official standings comparison v1."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker


_SCHEMA = Path(__file__).resolve().parent / "contracts" / "official-standings-comparison.v1.schema.json"
_POSITION_STATUS = "NOT_COMPARED_OFFICIAL_TIE_BREAK_RULE_NOT_ADJUDICATED"


class OpenFootyOfficialStandingsComparisonError(ValueError):
    """Official standings comparison artifact violates its consumer contract."""


def validate_official_standings_comparison(value: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise OpenFootyOfficialStandingsComparisonError("comparison must be an object")
    schema = json.loads(_SCHEMA.read_text(encoding="utf-8"))
    errors = sorted(Draft202012Validator(schema,format_checker=FormatChecker()).iter_errors(value),key=lambda item:list(item.path))
    if errors:
        issue=errors[0]
        raise OpenFootyOfficialStandingsComparisonError(f"comparison schema violation at {list(issue.path)}: {issue.message}")
    if value["canonical_standings_eligible"] or value["model_feature_eligible"]:
        raise OpenFootyOfficialStandingsComparisonError("official comparison cannot promote canonical standings or model features")
    if value["position_status"] != _POSITION_STATUS:
        raise OpenFootyOfficialStandingsComparisonError("official positions cannot be treated as verified sporting ranks")

    status=value["comparison_status"]
    comparisons=value["field_comparisons"]
    conflicts=value["unresolved_conflicts"]
    if status=="BLOCKED_OFFICIAL_SNAPSHOT_EVIDENCE":
        if not value["blocked_reasons"] or comparisons or conflicts:
            raise OpenFootyOfficialStandingsComparisonError("blocked comparison must contain reasons and no field comparisons")
    elif status=="EXACT_MATCH":
        if value["blocked_reasons"] or conflicts or not comparisons or any(item["status"]!="EXACT" for item in comparisons):
            raise OpenFootyOfficialStandingsComparisonError("exact match status contradicts comparison rows")
        if value["official_row_count"] != value["reconstructed_row_count"]:
            raise OpenFootyOfficialStandingsComparisonError("exact match requires equal official and reconstructed team counts")
    elif status=="CONFLICTS_FOUND":
        if value["blocked_reasons"] or not conflicts or not any(item["status"]!="EXACT" for item in comparisons):
            raise OpenFootyOfficialStandingsComparisonError("conflict status requires machine-readable non-exact fields")
    for item in value["official_positions"]:
        if item["status"] != _POSITION_STATUS:
            raise OpenFootyOfficialStandingsComparisonError("official positions must remain unranked pending rule adjudication")
    return {"valid":True,"comparison_status":status,"field_comparison_count":len(comparisons),"conflict_count":len(conflicts)}
