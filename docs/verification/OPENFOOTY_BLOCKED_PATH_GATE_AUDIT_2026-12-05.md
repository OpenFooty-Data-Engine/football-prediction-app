# OpenFooty Blocked-Path Gate Audit — 5 December 2026

## Scope and Authority
This audit is a bounded, read-only inspection report covering `openfooty_prediction_gate.py`. No provider calls, database writes, ledger modifications, model training, or fixture promotions were performed. Legacy predictor bypass and downstream ledger side-effect guarantees remain **unverified** because this file-scoped analysis is limited to the gate contract itself.

## Exact Gate Sequence & Logic

1. **Provider Discrimination:**
   - The entry function `assess_openfooty_prediction_action` checks `fixture_provider`. If not case-insensitively equal to `"openfooty"`, the gate returns `applicable: false` and `status: "not_applicable"`.

2. **Payload Existence & Preflight Validation:**
   - Requires a valid mapping in `data_result`. If missing, returns `status: "blocked"` with blocker `"openfooty_data_response_missing"`.
   - Extracts `preflight_response` and checks request ID presence, valid status strings (`BLOCKED_NOT_PREDICTION_READY`, `READY_FOR_STORED_DATA_PREDICTION`, `REJECTED_INVALID_REQUEST`), and zero unexpected provider activity (`data_returned=False`, `prediction_ready=False`, `provider_requests_attempted=0`).
   - Verifies `workflow_run` conclusion equals `"success"`.

3. **Contract Version Branching:**
   - **V2 Contract (`openfooty-prediction-data-v2`):** Delegated to `_assess_openfooty_v2_prediction_action`. Validates contract schema, asserts fixture ID match, inspects diagnostics for conflicts/invalid observations, checks model readiness blockers, and explicitly appends `"openfooty_v2_model_component_scores_not_supplied"` to ensure `prediction_action_enabled` remains `False`.
   - **V1 / Default Contract:** Validates via `assess_openfooty_readiness`, checks fixture ID identity matching, and appends `"approved_model_component_scores_not_supplied_by_openfooty_v1"` to enforce the fail-closed hard stop.

## Proven Blockers
- `openfooty_preflight_request_id_missing`
- `openfooty_preflight_status_invalid`
- `openfooty_preflight_indicates_unexpected_activity`
- `openfooty_workflow_run_not_confirmed_success`
- `selected_openfooty_fixture_id_missing`
- `openfooty_fixture_identity_mismatch`
- `openfooty_readiness_validation_failed:*`
- `openfooty_v2_contract_validation_failed:*`
- `openfooty_v2_diagnostics_contain_conflicts`
- `openfooty_v2_diagnostics_contain_invalid_observations`
- `openfooty_fixture_selection_not_ready`
- `openfooty_v2_prediction_action_not_approved`
- `openfooty_v2_model_component_scores_not_supplied`
- `approved_model_component_scores_not_supplied_by_openfooty_v1`

## Conclusion & Verification Status
The gate functions entirely fail-closed, setting `prediction_action_enabled: False`, `model_invoked: False`, and `ledger_write_performed: False` across all paths. Legacy predictor bypass and ledger side-effect guarantees are marked **unverified** pending full end-to-end integration test execution.
