"""Fail-closed gate at the standard prediction action boundary for OpenFooty fixtures."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping

from openfooty_readiness import assess_openfooty_readiness


def assess_openfooty_prediction_action(
    *,
    fixture_provider: str | None,
    selected_fixture_id: str | None,
    data_result: Mapping[str, Any] | None,
    freshness_limits_hours: Mapping[str, float] | None,
    now_utc: str | None = None,
) -> dict[str, Any]:
    """Decide whether the standard prediction action may proceed for OpenFooty.

    OpenFooty v1 supplies validated observations but no approved model component
    scores. Therefore this gate currently blocks every OpenFooty-backed standard
    prediction, even if the observation-readiness report itself is otherwise
    eligible. Other fixture providers are unaffected by this OpenFooty-specific
    gate and remain subject to the app's existing strict component readiness.
    """
    provider = str(fixture_provider or "").strip().casefold()
    if provider != "openfooty":
        return {
            "applicable": False,
            "status": "not_applicable",
            "prediction_action_enabled": False,
            "blockers": [],
        }

    blockers: list[str] = []
    if not isinstance(data_result, Mapping):
        return {
            "applicable": True,
            "status": "blocked",
            "prediction_action_enabled": False,
            "blockers": ["openfooty_data_response_missing"],
            "readiness": None,
        }

    preflight = data_result.get("preflight_response")
    payload = data_result.get("data_response")
    request_id = preflight.get("request_id") if isinstance(preflight, Mapping) else None
    if not isinstance(request_id, str) or not request_id:
        blockers.append("openfooty_preflight_request_id_missing")
    elif isinstance(preflight, Mapping):
        if preflight.get("request_status") not in {
            "BLOCKED_NOT_PREDICTION_READY",
            "READY_FOR_STORED_DATA_PREDICTION",
            "REJECTED_INVALID_REQUEST",
        }:
            blockers.append("openfooty_preflight_status_invalid")
        if (
            preflight.get("data_returned") is not False
            or preflight.get("prediction_ready") is not False
            or preflight.get("provider_requests_attempted") != 0
        ):
            blockers.append("openfooty_preflight_indicates_unexpected_activity")
    workflow = data_result.get("workflow_run")
    if not isinstance(workflow, Mapping) or workflow.get("conclusion") != "success":
        blockers.append("openfooty_workflow_run_not_confirmed_success")
    if not isinstance(selected_fixture_id, str) or not selected_fixture_id:
        blockers.append("selected_openfooty_fixture_id_missing")

    readiness = None
    if not blockers:
        try:
            readiness = assess_openfooty_readiness(
                payload,
                expected_request_id=request_id,
                now_utc=now_utc or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                freshness_limits_hours=freshness_limits_hours,
            )
        except (TypeError, ValueError, KeyError) as error:
            blockers.append(f"openfooty_readiness_validation_failed:{type(error).__name__}")

    if readiness is not None:
        fixture = readiness.get("fixture") or {}
        response_fixture_id = fixture.get("fixture_id")
        if str(response_fixture_id or "") != selected_fixture_id:
            blockers.append("openfooty_fixture_identity_mismatch")
        if readiness.get("status") != "eligible":
            blockers.extend(
                f"openfooty_readiness:{item}"
                for item in readiness.get("blockers", [])
            )

    # The v1 response and its adapter do not supply the approved ratings needed
    # by the unchanged seven-component model. Do not derive scores here.
    blockers.append("approved_model_component_scores_not_supplied_by_openfooty_v1")

    return {
        "applicable": True,
        "status": "blocked" if blockers else "eligible",
        "prediction_action_enabled": False,
        "selected_fixture_id": selected_fixture_id,
        "response_fixture_id": (
            (readiness.get("fixture") or {}).get("fixture_id")
            if readiness else None
        ),
        "readiness_status": readiness.get("status") if readiness else "unavailable",
        "readiness": readiness,
        "blockers": sorted(set(blockers)),
        "missing_data_imputed": False,
        "weights_redistributed": False,
        "model_invoked": False,
        "ledger_write_performed": False,
    }
