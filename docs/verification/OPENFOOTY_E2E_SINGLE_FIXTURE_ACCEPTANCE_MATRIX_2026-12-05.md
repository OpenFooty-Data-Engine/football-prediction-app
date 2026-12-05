# OpenFooty E2E Single-Fixture Acceptance Matrix — 2026-12-05

**Audit scope:** App `main` at `64f8e67028ba539dfb36be026670241c4f6ab67d`; Engine `main` at `bb802389c62668a0f7bff6925ee0395daad0a542`. Source blob SHAs are recorded per stage. This PR's merge-base is still stale at `9950d866b6f42a901af3a09ed4874c38cbb9d345`; keep it draft/unmerged and rebase/refresh before any merge review.

## Overall result

**NO END-TO-END PASS.** No verified real fixture has passed the complete chain from Engine source collection and fixture qualification through App model execution, durable prediction storage, exact final-result verification and learning eligibility.

The Everton–Fulham ESPN event retained from scheduled Engine workflow run `47468535017` is a **quarantined discovery candidate only**, not a canonical fixture or prediction-ready event:

- ESPN event ID: `401879212`; source teams Everton `368`, Fulham `370`.
- Source competition: `eng.1` (Premier League), source season `2026`.
- Source kickoff: `2026-12-06T14:00:00Z` (17:00 EAT), source-reported scheduled.
- The run retained 89 fixture rows as quarantine-only evidence; it did not retain raw provider payloads (`raw_payloads_retained=false`) or perform canonical ingestion, prediction or training.
- ESPN source IDs are not reviewed provider API links or canonical fixture UUIDs. The App identity bridge registry currently has an empty `mappings` array. This candidate therefore does not authorize identity approval, prediction, result ingestion or training.

## Stage-by-stage status

| Stage | Status | Verified implementation/evidence | What remains unproven or blocked |
|---|---|---|---|
| Provider discovery / retained evidence | quarantined-only | Engine scheduled workflow run `47468535017` produced the ESPN candidate packet and 89 quarantined fixture rows. The artifact identifies source event/team IDs and a UTC kickoff. | The run is not a canonical ingestion. Raw provider payloads were not retained, ESPN links were not approved, and no canonical fixture ID was assigned to this candidate. |
| Engine v2 fixture identity and qualification | blocked for this candidate | Engine `src/openfooty/prediction_fixture_catalogue_v2.py`, blob `a6db40f35e855afd816997c06ad15783c657fa01`, lines 125–173, builds separate identity projection and readiness assessment from retained fixture rows plus team, fixture and schedule registries. Lines 183–234 preserve separate canonical/source identities, exact kickoff/lifecycle/schedule evidence, provenance/freshness and a distinct `selection_ready` result. | The candidate's ESPN source ID is not a canonical fixture UUID; the retained ESPN packet did not populate reviewed Engine identity/schedule registries or assign a canonical fixture ID. Candidate is not selection-ready. |
| Engine v2 model readiness | blocked | Engine `src/openfooty/prediction_response_v2.py`, blob `e29cf63c44a81fc86075db0d695b3196cd84a0fc`, lines 160–167, emits `model_readiness.status=blocked`, `approved_evidence_ref=null`, blocker `approved_model_component_evidence_missing`, and `prediction_action_ready=false`. | No approved model-component evidence reference or prediction-ready score vector is supplied by the v2 response. |
| Engine feature record | implemented-component-only; scoring disabled | Engine `src/openfooty/model_feature_record.py`, blob `5b3c6149c7b2f565ebd768879de04af0d4605ffd`, lines 248–258, explicitly describes the builder as joining features without calculating a score. Lines 505–546 always add `WEIGHTED_SCORING_NOT_IMPLEMENTED` and `PREDICTION_AND_TRAINING_USE_DISABLED`; the record returns `prediction_ready=false`, null score/probabilities, `weights_applied=false`, and `training_use=false`. | Feature construction is not scoring or prediction. This record cannot be used as a forecast or training row. |
| App main picker / execution boundary | implemented-component-only; read-only | App `app.py`, blob `133e29c3c681a7337f2c84c6e67d9ba7d2614b0d`, lines 157–169, renders the OpenFooty picker then calls `st.stop()`; the legacy provider picker, model execution and ledger path are unreachable in this mode. App `openfooty_picker_ui.py`, blob `989ee7df34c1e2c8187691899fec8911708a2d22`, lines 407–430, displays the action gate and states the picker does not populate model inputs, create predictions or write the ledger. | No picker-to-model execution or durable prediction write occurs. Selecting/displaying a fixture is not a prediction. |
| App team identity bridge | blocked for this candidate | App `openfooty_identity_bridge.py`, blob `d8a47a7b9cd8cf84dee1a685508f5b4d74c3f139`, lines 171–186, requires exactly one `approved` mapping per home/away team scoped to the same competition and season. Registry `data/openfooty_app_team_identity_bridge.v1.json`, blob `9cdb6b19396b970303a1011b51c5bd3994366e2f`, has `mappings: []`. | No approved App team mapping exists in the current bridge registry. Source names/IDs cannot be used as a substitute. |
| App feature adapter score fields | implemented-component-only; score values remain null | App `openfooty_v2_compatibility.py`, blob `b2bc7919037b3a8f60a08878f6661d9f47ea7e9c`, lines 14–17 defines the seven score fields; lines 59–61 sets each to `None`. | No approved score vector or score lineage is created. |
| App prediction action gate | blocked | App `openfooty_prediction_gate.py`, blob `8a109d3fed5a38e1aec99c931da74b3ba562bfbf`, lines 63–77 checks v2 readiness and unconditionally adds `openfooty_v2_model_component_scores_not_supplied`; lines 78–93 returns `status=blocked`, `prediction_action_enabled=false`, `model_invoked=false`, and `ledger_write_performed=false`. | Standard prediction cannot run, even if fixture selection evidence becomes ready, until separately approved model-component scores are supplied. |
| Result verification | implemented-component-only; unsupported for OpenFooty/ESPN | App `free_fixture_result_sync.py`, blob `0a41630e20911efcdedde9ff16a19c595a63b98a`, lines 18–21, defines the allowed result-provider set; lines 512–528 requires a supported provider and provider-namespaced fixture ID. App `prediction_evaluation.py`, blob `0b94e54fda9a4aa12363fd15487dc8148190b262`, lines 401–428, accepts only Sportmonks or the listed free-result providers with exact provider/fixture verification metadata. | Neither `openfooty` nor `espn` is in the result-provider allow-list. This ESPN event cannot be verified through the current App result path. |
| Learning dataset | blocked for OpenFooty/ESPN | App `learning_dataset.py`, blob `6ebd050c5eed75e3c12d0864aad25c22b71cb692`, lines 26–30, supports Sportmonks plus the free-result provider set. Lines 99–120 require a supported provider, namespaced fixture identity, pre-kickoff prediction, verification at/after kickoff, exact verified score and valid feature snapshot. Lines 33–54 require the snapshot to be no later than prediction and strictly before kickoff. | OpenFooty and ESPN are unsupported learning providers. No provisional or quarantined forecast is eligible for learning. |

## Direct test evidence (component tests only)

App tests on current main:

- `tests/test_openfooty_feature_adapter.py`, blob `b87c4ba363fb112c96459e1b16954f1cdaab3ebb`, lines 53–62, verifies unknown availability and all seven missing score fields remain null.
- `tests/test_openfooty_v2_gate.py`, blob `eef986ae78a81fa67ff42093671f1e861616e09b`, lines 35–45, verifies a canonical fixture can be selection-ready while prediction remains disabled and no model/ledger action occurs. Lines 47–68 test source-native ID mismatch and v2 selection/diagnostic blockers.
- `test_engine_readiness_bridge.py`, blob `eaf3caf61860a395e64abc6783990c8867822acf`, lines 201–211, verifies a global Engine model-readiness blocker cannot promote an App competition to prediction-ready.

Engine tests on current main:

- `tests/test_prediction_contract_v2.py`, blob `6c25785d8d3034cedde00f122b324f29ec94ae84`, lines 65–71, validates a fixture-selection-ready response with prediction still false; lines 129–143 reject prediction action without approved model evidence or fixture selection readiness.

These tests establish individual gates and contract behavior only. They do **not** exercise a single real fixture across collection, qualification, App model execution, durable storage, final-score verification and learning. No cited test proves an end-to-end pass.

## Future one-real-fixture acceptance criteria

A future acceptance run must retain inspectable, same-fixture evidence for every stage below. It must use a real upcoming fixture, and the exact canonical fixture UUID must remain identical across Engine, App prediction record, result verification and learning row.

1. **Source discovery:** provider-native source ID, provider name, raw retained payload/artifact, source URL, retrieval timestamp and immutable provenance.
2. **Fixture qualification:** reviewed canonical home/away team IDs, competition and season identity; reviewed canonical fixture UUID; exact timezone-aware UTC kickoff; confirmed scheduled lifecycle; current retained schedule evidence and freshness; no unresolved conflicts.
3. **App identity bridge:** exactly one owner-reviewed approved mapping for both fixture teams, scoped to the same competition and season. No name matching or source-ID inference.
4. **Full-model readiness:** approved evidence reference and validated seven component scores/lineage. Preserve existing model weights and tactical subweights; no imputation, missing-weight redistribution or synthetic scores.
5. **Prediction:** pre-kickoff model execution only after every gate passes; capture feature snapshot before kickoff and no later than prediction time; record exact model/version, probabilities and fixture identity.
6. **Durable storage:** persist the prediction record and prove it can be read back by stable record ID without changing the source fixture identity.
7. **Final result:** after kickoff, ingest a supported provider's final 90-minute score; verify exact provider, fixture, teams, competition, season and score. No ESPN/OpenFooty result shortcut.
8. **Learning eligibility:** produce a learning row only after exact result verification; require supported result provider, pre-kickoff prediction, valid pre-kickoff feature snapshot and verified score.
9. **Audit:** preserve run IDs, commit SHAs, artifact references, test output, stage decisions and blocker history. A green unit-test workflow or quarantined candidate is not an E2E pass.

## Safety and scope

This audit performed source inspection only. No provider calls, database/ledger writes, predictions, training, identity approvals, model/weight/TVD changes or production pipeline changes were performed. The existing model weights and 10-match history/60–40 recency policy remain unchanged.
