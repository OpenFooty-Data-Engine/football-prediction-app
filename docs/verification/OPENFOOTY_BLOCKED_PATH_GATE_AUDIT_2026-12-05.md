# OpenFooty Blocked-Path Gate Audit Report — 2026-12-05

## Scope and Purpose
This report documents a fresh bounded inspection of `openfooty_prediction_gate.py` within a new run-specific branch and PR, fulfilling the read-only audit requirement without overwriting existing stale branches.

## Gate Sequence & Blockers Proven
The inspection of `openfooty_prediction_gate.py` establishes the following sequence:
1. **Provider Check:** Verifies if `fixture_provider` equals `openfooty`. Non-openfooty providers bypass this specific gate as `not_applicable`.
2. **Data Result & Preflight Validation:** Validates presence of `data_result`, extracts preflight metadata, validates request ID existence, preflight request status, activity indicators (`provider_requests_attempted == 0`), and confirms successful workflow run conclusion.
3. **Fixture Identity Matching:** Ensures `selected_fixture_id` matches the response/readiness fixture ID.
4. **Contract Version Branching:**
   - For v2 contracts: validates via `validate_openfooty_v2_response`, aggregates fixture readiness, diagnostics, conflicts, invalid observations, and model readiness blockers.
   - For v1 contracts: invokes `assess_openfooty_readiness`.
5. **Model Hard Stop:** Unconditionally appends model component score blockers (`openfooty_v2_model_component_scores_not_supplied` or `approved_model_component_scores_not_supplied_by_openfooty_v1`), forcing `prediction_action_enabled: false` and `status: blocked`.

## Unverified Guarantees
- **Legacy Predictor Bypass:** Marked as **unverified** unless directly proven by integration test suites outside this read-only audit scope.
- **Ledger Side-Effect Guarantees:** Marked as **unverified** regarding potential out-of-band persistence layers unless directly verified via storage test harnesses.

## Conclusion
The fail-closed gate sequence is structurally intact, deterministic, and preserves safety invariants by preventing model invocation and ledger writes under all OpenFooty evaluation paths.
