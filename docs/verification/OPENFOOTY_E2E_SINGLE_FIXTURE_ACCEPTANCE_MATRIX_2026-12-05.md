# OpenFooty E2E Single-Fixture Acceptance Matrix — 2026-12-05

## Overall result

**NO END-TO-END PASS.** The current implementation contains several fail-closed components, but no verified real fixture has passed the complete chain from Engine collection and qualification through App model execution, durable prediction storage, exact result verification, and learning eligibility.

The Everton–Fulham ESPN event previously retained as a candidate remains **quarantined and not prediction-ready**. ESPN source IDs are not approved provider links or canonical fixture IDs, and the App/Engine competition-season crosswalk remains unapproved. Neither this candidate nor the current source evidence authorizes identity approval, prediction, storage, result ingestion, or training.

## Stage-by-stage status

| Stage | Status | What the source proves | What it does not prove |
|---|---|---|---|
| App picker / execution boundary | implemented-component-only | In OpenFooty mode, `app.py` renders the OpenFooty picker and calls `st.stop()`, leaving the legacy provider-specific picker, model execution and ledger path unreachable (blob `133e29c3c681a7337f2c84c6e67d9ba7d2614b0d`, lines 157–169). The picker labels itself read-only and says it does not populate model inputs, create predictions or write the ledger (blob `989ee7df34c1e2c8187691899fec8911708a2d22`, lines 420–430). | No end-to-end picker-to-prediction execution. |
| Feature adapter score fields | implemented-component-only | The seven required score fields are enumerated and explicitly assigned `None` (blob `95978d7ce28552967382c0abfb82f66ad040ee69`, lines 17–24 and 72–77). | No approved score vector or scoring calculation is supplied by this adapter. |
| V2 compatibility mapping | implemented-component-only | The same seven score fields are enumerated and explicitly assigned `None` in the v2 compatibility adapter (blob `b2bc7919037b3a8f60a08878f6661d9f47ea7e9c`, lines 14–17 and 59–62). | No approved model-component score lineage is created. |
| Prediction readiness / action | blocked | The Engine gate blocks when the App/Engine competition-season crosswalk is missing or not approved (blob `506450e70adaa33a47dc7b0ce5d732cf431b38b4`, lines 149–155). The App action gate also unconditionally adds the missing seven-component-score blocker and returns prediction disabled (blob `8a109d3fed5a38e1aec99c931da74b3ba562bfbf`, lines 70–90). | A fixture being selectable is not equivalent to prediction readiness. |
| Result verification | implemented-component-only | Result sync allows only the listed provider set and requires provider-namespaced fixture IDs (blob `0a41630e20911efcdedde9ff16a19c595a63b98a`, lines 18–22 and 514–522). Evaluation accepts exact provider-specific verification metadata and rejects unsupported providers (blob `0b94e54fda9a4aa12363fd15487dc8148190b262`, lines 401–425). | Neither `openfooty` nor `espn` is in the current result-provider allow-list; no ESPN result can enter through this path. |
| Learning dataset eligibility | blocked for OpenFooty/ESPN | The learning provider set is `sportmonks` plus the free-result-provider set (blob `6ebd050c5eed75e3c12d0864aad25c22b71cb692`, lines 25–29). Rows require a supported provider, a pre-kickoff prediction, a verification timestamp at/after kickoff, an independently verified score and a valid feature snapshot (same blob, lines 99–116); snapshot timing must not be after prediction and must be strictly before kickoff (same blob, lines 51–56). | `openfooty` and `espn` are not supported learning providers. No provisional or quarantined forecast is eligible for learning. |

## Direct test evidence (limited)

The test `test_global_engine_blocker_cannot_promote_app_competition` asserts that a global Engine model-readiness blocker leaves the App competition not ready and prediction readiness false (test blob `eaf3caf61860a395e64abc6783990c8867822acf`, lines 201–211).

That is a focused readiness-bridge test only. It does **not** prove the complete real-fixture workflow, result verification, persistence, or learning handoff. No test is cited as proving an end-to-end pass.

## Acceptance criteria for a future real-fixture pass

A future acceptance run must use one real upcoming fixture and retain inspectable evidence for each distinct stage: provider-native fixture provenance; reviewed canonical team/competition/season and fixture identity; timezone-aware kickoff and lifecycle; approved App/Engine crosswalk; complete approved model-component evidence; pre-kickoff feature snapshot; prediction and durable record; exact provider-scoped final-score verification; and learning-row eligibility. Every stage must be tied to the same fixture identity. A green unit-test workflow or a quarantined candidate is not an E2E pass.

No provider calls, database or ledger writes, predictions, training, identity approvals, or model/weight/TVD changes were performed for this audit.
