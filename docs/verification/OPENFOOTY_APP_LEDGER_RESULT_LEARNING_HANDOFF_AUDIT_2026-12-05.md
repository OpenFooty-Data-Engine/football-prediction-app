# OpenFooty Application Ledger and Learning Handoff Audit (2026-12-05)

This document serves as a read-only audit record confirming the current state of the `football-prediction-app` regarding data ingestion, prediction execution, and learning data preparation, strictly adhering to non-collection, read-only, and provenance-preserving mandates.

## Current Operational State

1. **Prediction Execution:** In the current operational mode, `app.py` (lines 157-169) enables the OpenFooty picker UI and immediately calls `st.stop()`. This design ensures that legacy prediction and ledger writing code paths are unreachable during standard application execution.
2. **Identity Validation & Gate:** `openfooty_picker_ui.py` (lines 315-430) handles identity validation and adapts descriptive home/away evidence. Crucially, this module *does not* populate model inputs, execute predictions, or write to the ledger. The prediction action gate remains disabled (`prediction_action_enabled=false`) until seven distinct, approved component scores are present.
3. **Prediction Record Support:** `prediction_evaluation.build_prediction_record` supports fixture/provider IDs, entity IDs, feature snapshots, and a readiness JSON object.
4. **Result Verification:** The `_verified_actual_score` mechanism strictly accepts results verified by Sportmonks or those from `FREE_FIXTURE_RESULT_PROVIDERS`.
5. **Supported Providers:** `free_fixture_result_sync.SUPPORTED_RESULT_PROVIDERS` includes: `openligadb`, `openfootball`, `open_matchday`, `livescore_football`, `bzzoiro`, `highlightly`, and `api_ninjas`. All require namespaced IDs, saved source metadata, canonical league/season/team crosswalks, and an exact 90-minute match trail.
6. **Learning Data Requirements:** The `learning_dataset` supports Sportmonks plus the listed providers, but requires a pre-kickoff prediction/snapshot *and* a verified result post-kickoff.
7. **Storage Semantics:** `prediction_storage` utilizes JSONB with stable-ID upsert/merge logic, explicitly avoiding immutable append-only storage.

## Audit Conclusion

This configuration distinguishes current, proven code paths from unproven integration points. **No end-to-end OpenFooty path has been proven.** No allow-list shortcuts have been introduced. The system remains in a read-only audit state; no code or test changes, data collection, database writes, predictions, training, or weight modifications have occurred. Invariants are preserved.