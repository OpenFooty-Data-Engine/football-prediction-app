"""Read-only competition-season readiness summary for the OpenFooty v2 catalogue.

This reports fixture-selection evidence separately from model/prediction readiness.
The v2 catalogue does not supply the app's approved model component score vector,
so no competition can be marked prediction-ready by this module.
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Mapping

from openfooty_v2_catalogue import validate_openfooty_fixture_selection_catalogue_v2


MODEL_BLOCKER = "approved_model_component_scores_not_supplied_by_openfooty_v2"


def summarize_openfooty_competition_readiness(
    payload: Mapping[str, Any], *, expected_request_id: str
) -> dict[str, Any]:
    """Validate a v2 catalogue and summarize each exact competition/season scope."""
    catalogue = validate_openfooty_fixture_selection_catalogue_v2(
        payload, expected_request_id=expected_request_id
    )
    groups: dict[tuple[str, str], dict[str, Any]] = {}

    for fixture in catalogue["fixtures"]:
        key = (fixture["competition_id"], fixture["season_id"])
        group = groups.setdefault(
            key,
            {
                "competition_id": key[0],
                "season_id": key[1],
                "candidate_fixture_count": 0,
                "selection_ready_fixture_count": 0,
                "blocked_fixture_count": 0,
                "identity_reviewed_fixture_count": 0,
                "schedule_confirmed_fixture_count": 0,
                "exact_kickoff_fixture_count": 0,
                "fresh_provenance_fixture_count": 0,
                "blocker_counts": Counter(),
            },
        )
        group["candidate_fixture_count"] += 1
        identity = fixture["canonical_identity"]
        lifecycle = fixture["lifecycle"]
        kickoff = fixture["kickoff"]
        provenance = fixture["provenance"]
        freshness = fixture["freshness"]

        if identity["status"] == "evidence_reviewed" and identity["fixture_id"]:
            group["identity_reviewed_fixture_count"] += 1
        if (
            lifecycle["confirmation_status"] == "confirmed"
            and lifecycle["confirmed_status"] == "scheduled"
        ):
            group["schedule_confirmed_fixture_count"] += 1
        if kickoff["evidence_status"] == "exact" and kickoff["kickoff_at_utc"]:
            group["exact_kickoff_fixture_count"] += 1
        if (
            provenance["source_url"]
            and provenance["retrieved_at_utc"]
            and provenance["parser_version"]
            and freshness["status"] == "fresh"
        ):
            group["fresh_provenance_fixture_count"] += 1

        if fixture["selection_ready"]:
            group["selection_ready_fixture_count"] += 1
        else:
            group["blocked_fixture_count"] += 1
            group["blocker_counts"].update(fixture["blockers"])

    rows = []
    for key in sorted(groups):
        group = groups[key]
        ready_count = group["selection_ready_fixture_count"]
        status = "partially_ready" if ready_count else "not_ready"
        blockers = sorted(set(group["blocker_counts"]) | {MODEL_BLOCKER})
        rows.append(
            {
                **{
                    field: value
                    for field, value in group.items()
                    if field != "blocker_counts"
                },
                "fixture_selection_status": "selectable" if ready_count else "blocked",
                "status": status,
                "prediction_ready": False,
                "blockers": blockers,
                "blocker_counts": dict(sorted(group["blocker_counts"].items())),
            }
        )

    summary = {
        "competition_season_count": len(rows),
        "candidate_fixture_count": sum(row["candidate_fixture_count"] for row in rows),
        "selection_ready_fixture_count": sum(
            row["selection_ready_fixture_count"] for row in rows
        ),
        "blocked_fixture_count": sum(row["blocked_fixture_count"] for row in rows),
        "prediction_ready_competition_season_count": 0,
    }
    return {
        "report_version": "openfooty-competition-readiness-summary-v1",
        "request_id": catalogue["request_id"],
        "generated_at_utc": catalogue["generated_at_utc"],
        "catalogue_response_status": catalogue["response_status"],
        "source_snapshot_status": catalogue["diagnostics"]["source_snapshot"]["status"],
        "summary": summary,
        "competition_seasons": rows,
        "model_readiness": {
            "status": "blocked",
            "prediction_ready": False,
            "approved_component_score_vector_present": False,
            "blockers": [MODEL_BLOCKER],
        },
        "side_effects": {
            "provider_requests": 0,
            "database_writes": 0,
            "prediction_executed": False,
            "prediction_ledger_writes": 0,
            "model_weight_changes": 0,
        },
        "interpretation": (
            "Fixture-selection readiness is not prediction readiness. A selectable "
            "fixture still cannot enter the standard prediction path until the app "
            "receives approved model-component evidence and passes its strict gate."
        ),
    }
