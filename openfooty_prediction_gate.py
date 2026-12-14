"""Fail-closed gate at the standard prediction action boundary for OpenFooty fixtures."""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Mapping

from openfooty_readiness import assess_openfooty_readiness


def openfooty_stage_mapping_fitted(
    stage: str, directory: str | os.PathLike[str] | None = None
) -> bool:
    """Check the frozen mapping for a UI stage without fitting or mutating it."""
    from probability_mapping_ordered import (
        STAGE_TO_HORIZON,
        default_mapping_configuration,
        stage_mapping_fitted,
    )

    horizon = STAGE_TO_HORIZON.get(stage)
    if horizon is None:
        return False
    root = directory or os.environ.get("OPENFOOTY_MAPPING_DIR", "data")
    return stage_mapping_fitted(horizon, root, default_mapping_configuration())


def _assess_openfooty_v2_prediction_action(
    *, payload: Mapping[str, Any], request_id: str | None,
    selected_fixture_id: str | None, initial_blockers: list[str],
) -> dict[str, Any]:
    """Assess v2 fixture identity/readiness while preserving the model hard stop."""
    from openfooty_v2_contract import (
        OpenFootyV2ContractError, validate_openfooty_v2_response,
    )

    blockers = list(initial_blockers)
    response = None
    if not request_id:
        blockers.append("openfooty_preflight_request_id_missing")
    if not blockers:
        try:
            response = validate_openfooty_v2_response(
                payload, expected_request_id=request_id
            )
        except (OpenFootyV2ContractError, TypeError, ValueError, KeyError) as error:
            blockers.append(
                f"openfooty_v2_contract_validation_failed:{type(error).__name__}"
            )

    fixture = response.get("fixture") if isinstance(response, Mapping) else None
    identity = fixture.get("canonical_identity", {}) if isinstance(fixture, Mapping) else {}
    response_fixture_id = identity.get("fixture_id") if isinstance(identity, Mapping) else None
    selection = response.get("fixture_readiness", {}) if isinstance(response, Mapping) else {}
    selection_ready = bool(
        isinstance(selection, Mapping) and selection.get("selection_ready") is True
    )
    selection_blockers: list[str] = []
    if not isinstance(selected_fixture_id, str) or not selected_fixture_id:
        blockers.append("selected_openfooty_fixture_id_missing")
        selection_blockers.append("selected_openfooty_fixture_id_missing")
    elif response_fixture_id != selected_fixture_id:
        blockers.append("openfooty_fixture_identity_mismatch")
        selection_blockers.append("openfooty_fixture_identity_mismatch")
    if response is not None:
        fixture_blockers = [str(item) for item in selection.get("blockers", [])]
        blockers.extend(fixture_blockers)
        selection_blockers.extend(fixture_blockers)
        diagnostics = response.get("diagnostics", {})
        if isinstance(diagnostics, Mapping):
            diagnostic_blockers = [str(item) for item in diagnostics.get("blockers", [])]
            blockers.extend(diagnostic_blockers)
            selection_blockers.extend(diagnostic_blockers)
            if diagnostics.get("conflicts"):
                blockers.append("openfooty_v2_diagnostics_contain_conflicts")
                selection_blockers.append("openfooty_v2_diagnostics_contain_conflicts")
            if diagnostics.get("invalid_observations"):
                blockers.append("openfooty_v2_diagnostics_contain_invalid_observations")
                selection_blockers.append("openfooty_v2_diagnostics_contain_invalid_observations")
        model = response.get("model_readiness", {})
        if isinstance(model, Mapping):
            blockers.extend(str(item) for item in model.get("blockers", []))
        if not selection_ready:
            blockers.append("openfooty_fixture_selection_not_ready")
            selection_blockers.append("openfooty_fixture_selection_not_ready")
        if response.get("prediction_action_ready") is not True:
            blockers.append("openfooty_v2_prediction_action_not_approved")
    else:
        selection_blockers.append("openfooty_v2_response_not_validated")

    # V2 carries evidence and identity, but no approved seven-component score
    # vector. Keep standard prediction execution disabled until that evidence
    # is separately supplied and reviewed; never derive scores in this bridge.
    blockers.append("openfooty_v2_model_component_scores_not_supplied")
    return {
        "applicable": True,
        "status": "blocked",
        "prediction_action_enabled": False,
        "selected_fixture_id": selected_fixture_id,
        "response_fixture_id": response_fixture_id,
        "response_contract_version": "openfooty-prediction-data-v2",
        "fixture_selection_ready": selection_ready and not selection_blockers,
        "readiness_status": "eligible" if selection_ready else "blocked",
        "readiness": {"fixture_readiness": selection} if response is not None else None,
        "blockers": sorted(set(blockers)),
        "missing_data_imputed": False,
        "weights_redistributed": False,
        "model_invoked": False,
        "ledger_write_performed": False,
    }


def _assess_openfooty_v3_prediction_action(
    *, payload: Mapping[str, Any], request_id: str | None,
    selected_fixture_id: str | None, initial_blockers: list[str],
    stage: str, mapping_fitted: bool, predicted_at_utc: str,
) -> dict[str, Any]:
    """Assess v3 evidence through the horizon-aware readiness rules.

    V3 carries evidence coverage, typed availability and tactics. Execution is
    enabled only when the response approves the action, the stage is FULL or
    LIMITED, and the running stage has a frozen mapping whose hash and
    configuration both match.
    """
    from openfooty_v3_contract import (
        OpenFootyV3ContractError, validate_openfooty_v3_response,
    )
    from prediction_stage_evidence import build_stage_readiness_evidence
    from prediction_stage_readiness import assess_stage_readiness

    blockers = list(initial_blockers)
    response = None
    if not request_id:
        blockers.append("openfooty_preflight_request_id_missing")
    if not blockers:
        try:
            response = validate_openfooty_v3_response(
                payload, expected_request_id=request_id
            )
        except (OpenFootyV3ContractError, TypeError, ValueError, KeyError) as error:
            blockers.append(
                f"openfooty_v3_contract_validation_failed:{type(error).__name__}"
            )

    fixture = response.get("fixture") if isinstance(response, Mapping) else None
    identity = fixture.get("canonical_identity", {}) if isinstance(fixture, Mapping) else {}
    response_fixture_id = identity.get("fixture_id") if isinstance(identity, Mapping) else None
    if not isinstance(selected_fixture_id, str) or not selected_fixture_id:
        blockers.append("selected_openfooty_fixture_id_missing")
    elif response_fixture_id != selected_fixture_id:
        blockers.append("openfooty_fixture_identity_mismatch")

    stage_readiness = None
    if response is not None:
        selection = response.get("fixture_readiness")
        selection = selection if isinstance(selection, Mapping) else {}
        blockers.extend(str(item) for item in selection.get("blockers", []))
        diagnostics = response.get("diagnostics")
        diagnostics = diagnostics if isinstance(diagnostics, Mapping) else {}
        blockers.extend(str(item) for item in diagnostics.get("blockers", []))
        if diagnostics.get("conflicts"):
            blockers.append("openfooty_v3_diagnostics_contain_conflicts")
        if diagnostics.get("invalid_observations"):
            blockers.append("openfooty_v3_diagnostics_contain_invalid_observations")
        if response.get("prediction_action_ready") is not True:
            blockers.append("openfooty_v3_prediction_action_not_approved")
        try:
            evidence = build_stage_readiness_evidence(
                response,
                stage=stage,
                predicted_at_utc=predicted_at_utc,
                mapping_fitted=mapping_fitted,
                selected_fixture_id=selected_fixture_id,
            )
            stage_readiness = assess_stage_readiness(evidence, stage=stage)
            blockers.extend(stage_readiness.get("blockers", []))
        except (TypeError, ValueError, KeyError) as error:
            blockers.append(
                f"openfooty_v3_stage_readiness_failed:{type(error).__name__}"
            )

    if not mapping_fitted:
        blockers.append("openfooty_v3_probability_mapping_not_supplied")
    blockers = sorted(set(blockers))
    enabled = bool(
        not blockers
        and isinstance(stage_readiness, Mapping)
        and stage_readiness.get("status") in {"FULL", "LIMITED"}
    )
    return {
        "applicable": True,
        "status": "eligible" if enabled else "blocked",
        "prediction_action_enabled": enabled,
        "selected_fixture_id": selected_fixture_id,
        "response_fixture_id": response_fixture_id,
        "response_contract_version": "openfooty-prediction-data-v3",
        "stage": stage,
        "mapping_fitted": bool(mapping_fitted),
        "stage_readiness": stage_readiness,
        "readiness_status": (stage_readiness or {}).get("status", "unavailable"),
        "blockers": blockers,
        "missing_data_imputed": False,
        "weights_redistributed": False,
        "model_invoked": False,
        "ledger_write_performed": False,
    }


def assess_openfooty_prediction_action(
    *,
    fixture_provider: str | None,
    selected_fixture_id: str | None,
    data_result: Mapping[str, Any] | None,
    freshness_limits_hours: Mapping[str, float] | None,
    now_utc: str | None = None,
    stage: str = "early",
    mapping_fitted: bool = False,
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

    if isinstance(payload, Mapping) and payload.get("contract_version") == "openfooty-prediction-data-v2":
        return _assess_openfooty_v2_prediction_action(
            payload=payload,
            request_id=request_id,
            selected_fixture_id=selected_fixture_id,
            initial_blockers=blockers,
        )
    if isinstance(payload, Mapping) and payload.get("contract_version") == "openfooty-prediction-data-v3":
        return _assess_openfooty_v3_prediction_action(
            payload=payload,
            request_id=request_id,
            selected_fixture_id=selected_fixture_id,
            initial_blockers=blockers,
            stage=stage,
            mapping_fitted=mapping_fitted,
            predicted_at_utc=(
                now_utc
                or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            ),
        )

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
