# OpenFooty Application Ledger and Learning Handoff Audit (2026-12-05)

This is a read-only source audit of the current App's OpenFooty fixture picker, prediction record, result verification, persistence and learning-dataset boundaries. It does not claim an operational OpenFooty end-to-end prediction path.

## Current operational state

1. **Prediction execution boundary:** In current `app.py:157-169`, OpenFooty main-picker mode is enabled, `render_openfooty_picker(st)` is called, and execution then stops with `st.stop()`. This intentionally keeps the current picker read-only; the later legacy prediction and ledger code is unreachable in this mode. It is not an active OpenFooty ledger defect that can be fixed by removing the stop.

2. **Picker and evidence validation:** `openfooty_picker_ui.py:315-430` validates the App identity bridge, adapts descriptive home/away evidence and calls the OpenFooty prediction gate. The picker explicitly states that it does not populate model inputs, invoke another provider, create a prediction or write the ledger.

3. **Prediction gate:** `openfooty_prediction_gate.py` remains fail-closed. The current Engine v2 response reports model readiness blocked, no approved model evidence reference and `prediction_action_ready=false`. The App expects all seven approved model-component score fields and their evidence; it must not derive or substitute them. The identity bridge must also resolve the selected teams. The gate's disabled action is not proof that a prediction was attempted.

4. **Prediction-record schema:** `prediction_evaluation.py::build_prediction_record` can store a fixture ID/provider string, league/season/team IDs, probabilities, feature snapshot JSON/schema/capture time, and readiness/component decision JSON. It does **not** define distinct dedicated fields for the Engine canonical fixture UUID, canonical competition/season IDs, upstream source-provider name and provider-native fixture ID. These identities must not be collapsed into the existing generic fields.

5. **Result verification:** `prediction_evaluation.py::_verified_actual_score` accepts Sportmonks records only with the exact Sportmonks verification marker and matching fixture ID. For free-source records it requires a supported provider, provider-namespaced fixture ID, matching result provider/native ID, the exact provider/fixture/team/competition/season/90-minute verification marker, a valid verification timestamp and a valid score.

6. **Supported result providers:** `free_fixture_result_sync.py::SUPPORTED_RESULT_PROVIDERS` currently includes `openligadb`, `openfootball`, `open_matchday`, `livescore_football`, `bzzoiro`, `highlightly` and `api_ninjas`; it does not include `openfooty`. Result sync requires a namespaced provider fixture ID, retained provider source metadata and matching provider league/season/team crosswalk before accepting a result. Do not add OpenFooty to the allow-list as a shortcut: the Engine is the fixture/data system, while the actual upstream result provider and native result ID must be explicit and crosswalked to the Engine canonical fixture.

7. **Learning eligibility:** `learning_dataset.py` supports Sportmonks plus `FREE_FIXTURE_RESULT_PROVIDERS`. It requires a supported provider, fixture and record IDs, a prediction before kickoff, a valid feature snapshot captured no later than prediction and strictly before kickoff, a result-verification timestamp at or after kickoff, and successful `_verified_actual_score` validation. The resulting learning identity is derived from the existing provider/fixture fields, so the new canonical/source identity split must be designed before OpenFooty rows are admitted.

8. **Storage semantics:** `prediction_storage.py` stores JSONB payloads keyed by stable `record_id`, using upsert and merge semantics. It is durable, but it is not immutable append-only storage. Any new identity/provenance fields should be additive and preserve existing ledger rows.

## Confirmed integration gap

The current OpenFooty picker does not hand off into the App prediction/ledger pipeline. The legacy prediction-record builder is unreachable in current main-picker mode. In addition, the generic ledger identity fields and existing result/learning provider allow-lists do not yet define a safe OpenFooty canonical-fixture-to-provider-native-result mapping.

Therefore, **no end-to-end OpenFooty path has been proven from fixture selection through prediction persistence, final-result verification and learning eligibility**.

## Required next work

- Define a versioned App–Engine handoff envelope that keeps Engine canonical fixture/team IDs separate from source provider/native fixture IDs and distinguishes canonical competition/season IDs from source IDs.
- Supply the seven approved model-component scores with versioned semantics, calculation lineage and an approval reference before enabling the full model.
- Add an explicit user prediction action only after all fixture, history, identity and model gates pass.
- Extend ledger identity/provenance fields additively; prove blocked selections cause zero model invocation and zero ledger writes.
- Implement and test an unambiguous provider-native result crosswalk to the same Engine canonical fixture before changing result/learning eligibility.
- Preserve existing pre-kickoff snapshot, verification, learning and promotion safeguards.

No provider collection, live database write, prediction, training, model-weight or TVD change was performed in this audit.
