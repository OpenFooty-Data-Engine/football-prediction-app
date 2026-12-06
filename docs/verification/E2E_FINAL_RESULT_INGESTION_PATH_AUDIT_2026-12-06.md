# E2E Final Result Ingestion Path Audit

**Date:** 2026-12-06  
**Scope:** Legacy app result ingestion and its relationship to the Engine v2 evidence path

## 1. Executive summary

The app has two invocation surfaces that can update verified outcomes in the Neon prediction_ledger:

1. The Streamlit app path, app.py::_sync_completed_sportmonks_results.
2. The separate scheduled/CLI path, sync_prediction_results.py::sync_completed_results.

These are not two isolated provider ecosystems. Both use the free-source result synchronizer and Sportmonks-related logic, and both converge on the same Neon ledger. The app-side Streamlit function does **not** call sync_prediction_results.sync_completed_results; that function is a separate batch entry point.

The current code does not demonstrate a real fixture flowing from the Engine v2 picker through prediction execution, Neon storage, final-result ingestion and learning.

## 2. Streamlit result-sync path

app.py::_sync_completed_sportmonks_results:

- Loads the current prediction ledger.
- Calls free_fixture_result_sync.sync_free_source_results for supported free-source result observations.
- Uses SportmonksClient directly to retrieve completed Sportmonks fixture details for linked ledger rows.
- Uses the relevant result validators and only fills blank outcome fields when exact fixture identity and score verification pass.
- Persists updated ledger rows through app.py::_persist_database_ledger → prediction_storage.py::save_prediction_records.

The direct Sportmonks client call is legacy app-side provider access; it is not an Engine result-evidence contract.

## 3. Separate scheduled/CLI result-sync path

sync_prediction_results.py::sync_completed_results is a separate batch entry point. It loads the Neon ledger, obtains free-source result candidates and Sportmonks candidates, validates them, then persists changed rows through prediction_storage.py::save_prediction_records.

It should not be described as a function called by app.py::_sync_completed_sportmonks_results.

## 4. Result validation and provider allowlists

- Sportmonks result validation is implemented in prediction_results.py::verified_final_score.
- Free-source result validation is implemented in free_fixture_result_sync.py::verified_final_score.
- The free-source SUPPORTED_RESULT_PROVIDERS allowlist includes openligadb, openfootball, open_matchday, livescore_football, bzzoiro, highlightly, and api_ninjas.
- It excludes both openfooty (the read-only Engine client) and goal_api.
- learning_dataset.py::SUPPORTED_LEARNING_FIXTURE_PROVIDERS is sportmonks plus the free fixture-result provider set; goal_api is not currently eligible for learning rows.

The validators require provider-scoped fixture identity, exact team/competition/season matching, a completed lifecycle, and an unambiguous 90-minute score with retained verification evidence. Extra-time/penalty cases must use an explicitly identified 90-minute score; aggregate or ambiguous scores are not accepted.

## 5. Storage destination

Both invocation surfaces write outcomes into the app's Neon prediction_ledger through prediction_storage.py::save_prediction_records. This is separate from the Engine's CockroachDB fixture/evidence repository. The two databases are not interchangeable and no automatic write from Engine fixture storage into the Neon prediction ledger is established by these result-sync functions.

## 6. Test evidence

Focused tests cover the validators and mocked persistence paths, including:

- test_sync_prediction_results.py::test_sportmonks_result_persists
- test_sync_prediction_results.py::test_free_provider_results_persist_even_without_sportmonks_candidates
- test_prediction_results.py coverage for exact fixture identity and verified 90-minute scores

These tests establish unit/integration behavior under mocked provider responses; they do not prove that a real Engine v2 fixture has traversed the entire production loop.

## 7. E2E integration gaps

1. The Engine v2 picker is read-only and is not connected to the legacy app prediction writer.
2. The app still contains direct Sportmonks result API access and app-side free-source result processing. The target architecture is for the Engine to own provider collection and for the app to consume validated Engine evidence.
3. GOAL API is not currently supported by the app's result-sync or learning-provider allowlists. There is no GOAL API result adapter in this path.
4. Engine fixture/evidence data lives in CockroachDB, while prediction and verified outcome records live in Neon prediction_ledger; a reviewed identity/provenance bridge is still required.
5. No real fixture has yet been demonstrated end-to-end through Engine selection → prediction → Neon ledger → verified final result → learning/evaluation.

A schedule provider and a final-result provider may be different, but the ledger must preserve exact fixture identity and separate source provenance. One valid source remains sufficient for fixture consideration; this audit does not introduce a second-source corroboration gate.

## 8. Conclusion

The legacy app has result-sync code and mocked tests, but its current path is not integrated with the Engine v2 fixture/evidence contract. GOAL API cannot yet feed this result/learning path without a supported result adapter or an explicitly mapped supported result source. No model weights, training behavior, or production learning logic are changed by this audit.
