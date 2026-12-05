# OpenFooty Blocked-Path Gate Audit — 5 December 2026

## Scope
This audit inspects `openfooty_prediction_gate.py` to document the exact pre-prediction gate order, blockers, and guarantees visible in that file. Claims regarding legacy predictors or ledger side-effects outside the scope of this file are marked as unverified.

## Pre-Prediction Gate Order
1. **Provider Check**: Validates whether `fixture_provider` is "openfooty" (case-insensitive). Non-openfooty providers return `applicable: false`. If openfooty, processing continues.
2. **Data Result Structure Check**: Verifies `data_result` is a mapping. If missing, immediately returns `applicable: true, status: "blocked"` with `openfooty_data_response_missing`.
3. **Preflight & Workflow Checks**: Extracts `preflight_response` and `workflow_run`, checking:
   - Request ID existence and validity.
   - Preflight request status against permitted set (`BLOCKED_NOT_PREDICTION_READY`, `READY_FOR_STORED_DATA_PREDICTION`, `REJECTED_INVALID_REQUEST`).
   - Preflight indicators ensuring no unexpected activity (`data_returned` is `false`, `prediction_ready` is `false`, `provider_requests_attempted` equals `0`).
   - Workflow run conclusion equals `success`.
   - Selected fixture ID presence.
4. **Contract Version Branching**: Inspects payload contract version:
   - If `openfooty-prediction-data-v2`, delegates to `_assess_openfooty_v2_prediction_action`.
   - Otherwise, invokes v1 `assess_openfooty_readiness`.
5. **Readiness & Identity Validation**: Compares response fixture ID against `selected_fixture_id` (triggering `openfooty_fixture_identity_mismatch` on divergence) and checks eligibility.
6. **Model Component Score Hard Stop**: Appends an unconditional model-component score blocker (`approved_model_component_scores_not_supplied_by_openfooty_v1` or `openfooty_v2_model_component_scores_not_supplied`).

## Explicit Guarantees
- `prediction_action_enabled` is strictly forced to `False` across all return paths.
- `model_invoked` is strictly `False`.
- `ledger_write_performed` is strictly `False`.
- `missing_data_imputed` is strictly `False`.
- `weights_redistributed` is strictly `False`.

## Unverified Claims
- Any external claims regarding legacy predictor behavior or ledger side-effects are unverified by this file alone, as `openfooty_prediction_gate.py` explicitly proves zero model invocation and zero ledger writes regardless of external assertions.
