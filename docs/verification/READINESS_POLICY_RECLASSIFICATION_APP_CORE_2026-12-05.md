# Readiness Policy Reclassification and Contract Mapping Report — 5 December 2026

## Scope and Authority
This audit report maps the gate, adapter, learning, storage, and governance contracts in `football-prediction-app` to fixture qualification, full-model readiness, provisional mode, ledger acceptance, result verification, learning, and promotion based exclusively on the provided file evidence (issues #626, comments #7432409678 and #7432628003). `app.py` and `tests/test_prediction_readiness_agent.py` are excluded as per instructions.

## Contract Mapping Summary

### 1. Fixture Qualification & Gate
- **Implemented Modules:** `openfooty_prediction_gate.py`, `openfooty_feature_adapter.py`, `openfooty_v2_compatibility.py`.
- **Exact Symbols:** `assess_openfooty_prediction_action`, `_assess_openfooty_v2_prediction_action`, `adapt_openfooty_response_to_model_profiles`, `adapt_openfooty_v2_response_to_model_profiles`.
- **Visible Conditions & Field Payloads:** Validates `request_id`, `contract_version` (`openfooty-prediction-data-v2`), `fixture_readiness` (`selection_ready`), `diagnostics` (no conflicts or invalid observations), and `model_readiness` blockers. Enforces strict fail-closed blocking if approved model component scores are absent (`openfooty_v2_model_component_scores_not_supplied`, `approved_model_component_scores_not_supplied_by_openfooty_v1`).

### 2. Full-Model Readiness & Provisional Mode
- **Contract State:** Full model execution is gated behind explicit component score availability. No provisional scoring mode is implemented in the inspected v2 contract. Any future provisional mode must be separately versioned, have its own validated inputs/scoring/calibration, and remain excluded from full-model training and production promotion until independently approved.

### 3. Ledger Acceptance & Result Verification
- **Implemented Modules:** `prediction_storage.py`, `learning_dataset.py`.
- **Exact Symbols:** `save_prediction_records`, `load_prediction_ledger`, `build_learning_dataset`, `export_learning_dataset`.
- **Visible Conditions & Field Payloads:** Uses stable `record_id` PKs, JSONB storage, idempotent merge via `merge_prediction_records`, explicit pre-kickoff checks (`predicted_at < kickoff_at`), a required `actual_result_verified_at` timestamp at or after kickoff, and an exact verification marker covering provider fixture, teams, competition, season and the 90-minute score; unverified or conflicting scores are excluded.

### 4. Learning Dataset Construction & Promotion Governance
- **Implemented Modules:** `learning_dataset.py`, `learning_governance.py`.
- **Exact Symbols:** `assess_promotion`, `evaluate_monitoring_window`.
- **Visible Conditions & Field Payloads:** Chronological splitting (70% train, 15% validation, 15% test), sample gates (`minimum_fixtures_for_offline_experiment = 30`, total minimum fixtures = 200), relative Brier score improvement threshold ($≥ 0.02$), log loss regression limit ($≤ 0.01$), calibration delta limit ($≤ 0.01$), mandatory human approval timestamp and rollout/monitoring confirmations.

## Recommended Tests
1. Negative assertion tests for missing component scores in v2 payloads.
2. Idempotent batch upsert tests in `prediction_storage.py` with overlapping record IDs and partial updates.
3. Chronological partition boundary tests in `learning_dataset.py` ensuring zero leakage.

## Unresolved Questions Requiring `app.py` Review
1. How the Streamlit entry point in `app.py` invokes `assess_openfooty_prediction_action` and ensures the blocked decision precedes predictor and ledger operations.
2. How the selected fixture's canonical and provider-native identifiers are passed into `build_prediction_record`, and whether OpenFooty provenance survives the persistence path.
