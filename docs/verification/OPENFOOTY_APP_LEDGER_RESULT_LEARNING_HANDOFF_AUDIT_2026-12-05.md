# OpenFooty Application Ledger and Learning Handoff Audit (2026-12-05)

This document serves as a read-only audit record confirming the current state of the application's interaction with OpenFooty data, specifically regarding prediction ledger population and learning data preparation.

## Current Operational State

1. **Prediction Execution Path:** In the current application mode, `app.py:157-169` enables the OpenFooty picker UI and immediately calls `st.stop()`. This design ensures that legacy prediction and ledger writing code paths are unreachable during standard UI operation.
2. **Identity and Evidence Validation:** `openfooty_picker_ui.py:315-430` handles identity validation and adapts descriptive home/away evidence. Crucially, this module explicitly *does not* populate model inputs, execute predictions, or write to the ledger.
3. **Readiness Gate:** The prediction action remains disabled (`prediction_action_enabled=false`) until a minimum of seven approved component scores are present, enforcing a strict prerequisite before any prediction attempt.
4. **Prediction Record Support:** `prediction_evaluation.build_prediction_record` supports necessary identifiers (fixture/provider IDs, entity IDs, feature snapshot, and readiness JSON).
5. **Result Verification:** The `_verified_actual_score` field strictly accepts results verified by Sportmonks or those from `FREE_FIXTURE_RESULT_PROVIDERS`.
6. **Supported Providers:** `free_fixture_result_sync.SUPPORTED_RESULT_PROVIDERS` includes: `openligadb`, `openfootball`, `open_matchday`, `livescore_football`, `bzzoiro`, `highlightly`, and `api_ninjas`. These require namespaced IDs, saved source metadata, canonical league/season/team crosswalk, and an exact 90-minute trail.
7. **Learning Data Requirements:** `learning_dataset` supports Sportmonks plus the listed providers, but requires a pre-kickoff prediction/snapshot *and* a verified result after kickoff.
8. **Storage Semantics:** `prediction_storage` utilizes JSONB with stable-ID upsert/merge logic, not an immutable append-only structure.

## Audit Conclusion

**Current code is distinct from unproven integration.** No end-to-end OpenFooty path has been proven operational for prediction or ledger writing. No allow-list shortcuts have been introduced. The system adheres to read-only evidence consumption until all readiness gates are met.