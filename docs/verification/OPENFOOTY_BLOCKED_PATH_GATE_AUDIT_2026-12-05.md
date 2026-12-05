# OpenFooty Blocked-Path Gate Audit — 5 December 2026

## Scope and Purpose
This audit inspects `openfooty_prediction_gate.py` to establish a formal verification record of the fail-closed prediction gate sequence, verified blockers, and unverified properties for OpenFooty-backed fixtures. No production behavior changes, model updates, weight tuning, or provider calls are performed.

## Exact Gate Sequence Proven by Inspection
1. **Provider Discrimination**: If `fixture_provider` is not "openfooty" (case-insensitively), the gate returns `applicable: false`, `status: "not_applicable"`, and `prediction_action_enabled: false`.
2. **Data Result Validation**: If `data_result` is not a mapping, the gate fails closed with blocker `openfooty_data_response_missing`.
3. **Preflight & Workflow Verification**: Validates request ID presence, preflight request status against permitted set, zero unexpected provider requests, and a confirmed successful workflow run conclusion.
4. **Fixture Identity Matching**: Asserts that `selected_fixture_id` matches the response fixture ID.
5. **Contract Version Branching**: 
   - For v2 contracts (`openfooty-prediction-data-v2`), invokes `_assess_openfooty_v2_prediction_action` which checks contract validity, selection readiness, diagnostics, conflicts, invalid observations, and appends `openfooty_v2_model_component_scores_not_supplied`.
   - For v1 contracts, invokes `assess_openfooty_readiness` and appends `approved_model_component_scores_not_supplied_by_openfooty_v1`.
6. **Hardened Output Guarantees**: Regardless of observation readiness, `prediction_action_enabled` is unconditionally forced to `False`, `model_invoked` to `False`, and `ledger_write_performed` to `False`.

## Proven Blockers
- `openfooty_preflight_request_id_missing`
- `openfooty_preflight_status_invalid`
- `openfooty_preflight_indicates_unexpected_activity`
- `openfooty_workflow_run_not_confirmed_success`
- `selected_openfooty_fixture_id_missing`
- `openfooty_fixture_identity_mismatch`
- `openfooty_v2_contract_validation_failed:*`
- `openfooty_v2_diagnostics_contain_conflicts`
- `openfooty_v2_diagnostics_contain_invalid_observations`
- `openfooty_v2_model_component_scores_not_supplied`
- `approved_model_component_scores_not_supplied_by_openfooty_v1`

## Unverified Properties (Marked Unverified)
- **Legacy Predictor Bypass**: Unverified unless directly proven by isolated unit test execution under separate sign-off.
- **Ledger Side-Effect Guarantees**: Unverified unless confirmed by database state assertions during integrated test execution.

## Conclusion
Inspection confirms strict fail-closed behavior. The gate prevents prediction execution and ledger writes under all unapproved conditions.