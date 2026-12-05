# App Forecast Ledger and Learning Governance Audit

**Audit date:** 2026-12-05  
**Scope:** Actual app persistence, selected-fixture gate, feature snapshot, final-result verification, evaluation and offline learning.  
**Decision:** PARTIALLY IMPLEMENTED — the generic ledger/evaluation/learning infrastructure exists, but the OpenFooty v2 canonical fixture path is blocked before prediction and is not yet linked end-to-end to result verification and learning.

## Executive summary

The earlier draft incorrectly described the ledger, feature adapter, readiness gate, result matching and learning pipeline as absent. They are implemented in root-level app modules.

The actual blocker is integration:

1. The OpenFooty v2 gate stops before `predict_match`, `build_prediction_record` and database persistence because approved model-component scores are missing.
2. The current ledger row has only one top-level fixture ID/provider pair. The Engine's canonical fixture identity and the provider-native result fixture ID are not yet carried as a validated, separately linked identity pair.
3. The result verifiers support Sportmonks and several provider-native free sources, but not an Engine-level `openfooty` fixture provider. The learning dataset also excludes `openfooty`.
4. The latest retained learning-readiness audit (27 November 2026; not a live database query) received 74 ledger records but found zero eligible records and zero unique verified fixtures.

No real OpenFooty v2 prediction has yet passed the gate and traversed storage, result matching and learning.

## 1. Actual prediction and ledger persistence path

### 1.1 Read and write storage

- `prediction_storage.py` defines the `prediction_ledger` table with a stable `record_id` and JSONB payload (lines 19–24).
- `load_prediction_ledger(database_url)` reads the saved records (lines 58–72).
- `save_prediction_records(database_url, records)` merges records by stable ID and writes them using an `INSERT ... ON CONFLICT DO UPDATE` upsert (lines 35–50 and 75–117).
- The driver is `psycopg` and the connection is supplied by `DATABASE_URL`. The module docstring calls this Neon/PostgreSQL persistence; the code alone does not prove which live PostgreSQL-compatible service the deployment currently points at.
- This is a stable-ID upsert/merge store, not a strictly append-only immutable log. Known non-empty fields are protected by `merge_prediction_records`, while result fields can be added later.

In `app.py`, the app loads the ledger into session state (around lines 735–743) and `_persist_database_ledger()` calls `save_prediction_records` (lines 749–756).

### 1.2 Prediction row construction

- `prediction_evaluation.py::build_prediction_record` (lines 228–365) creates an auditable row containing fixture ID/provider, competition, season, teams, kickoff, prediction timestamp, model version, recency policy, readiness decision JSON, component-readiness JSON, probabilities, and feature-snapshot fields.
- The row stores `feature_snapshot_schema_version`, `feature_snapshot_at`, `feature_snapshot_before_kickoff` and `feature_snapshot_json`.
- `engine.py::build_prediction_feature_snapshot` (lines 222–395) captures a `prediction-features-v2` snapshot. It includes target-fixture identity/provider fields, home/away team inputs, up to ten recent matches per team, kickoff-time verification status, goals for/against, opponent strength, source provenance, component ratings, model weights, tactical ratings, data coverage and calculated probabilities. It explicitly does not fetch or fabricate raw provider payloads; only supplied evidence references are retained.

### 1.3 OpenFooty v2 is fail-closed before persistence

- `openfooty_prediction_gate.py` checks the validated selected fixture, response readiness and `prediction_action_ready`. It blocks with `openfooty_v2_model_component_scores_not_supplied` and returns `model_invoked=false` and `ledger_write_performed=false` (lines 69–92).
- In `app.py` (around lines 4377–4400), the OpenFooty gate is evaluated before prediction. If applicable and blocked, the app records the readiness report, displays the blocker and calls `st.stop()`.
- The standard prediction readiness gate also stops execution when the fixture, competition-season join or model components are not ready.
- Only after those gates pass does `app.py` call `predict_match`, build the feature snapshot, call `build_prediction_record`, merge the row into session state and call `_persist_database_ledger()` (around lines 4491–4526).

Therefore the generic ledger is implemented, but the current OpenFooty v2 path cannot reach prediction or ledger persistence.

## 2. Fixture identity stored in the ledger needs an Engine bridge

There is a concrete provider/identity mismatch in the current row-construction call:

- The OpenFooty gate checks `selected_fixture_provider` or falls back to `prediction_fixture.source_provider`.
- The `build_prediction_record` call sets `fixture_provider=(selected_fixture_provider or "sportmonks")` when a prediction fixture exists. It does not use the same `prediction_fixture.source_provider` fallback.
- In the current app flow, `selected_fixture_provider` is assigned from the staged Sportmonks fixture branch. It is not a general Engine-canonical provider field.
- The same call only fills `league_id`, `season_id`, `home_team_id` and `away_team_id` in `sportmonks_mode`; those top-level canonical entity fields are empty for the non-Sportmonks path.

If an OpenFooty-selected fixture reached this call without an explicit provider fix, the row could be labelled `sportmonks` and would not preserve the Engine canonical competition/season/team IDs in the fields used by result matching. The feature snapshot can retain some source/fixture identity fields, but the result-sync and learning eligibility functions use the top-level ledger fields.

## 3. Final-result verification already exists, but it is provider-scoped

### 3.1 Sportmonks result path

- `prediction_results.py::group_completed_fixture_candidates` groups only completed, blank-score Sportmonks ledger rows by exact fixture ID (lines 84–124).
- `verified_final_score` requires exact fixture ID, home/away sides, competition, season, completed state and an unambiguous 90-minute score (lines 126–162).
- `sync_prediction_results.py` calls this Sportmonks path and writes only verified results into blank outcome fields, retaining result provider, fixture ID, verification timestamp and verification reason.

### 3.2 Free provider result path

- `free_fixture_result_sync.py::SUPPORTED_RESULT_PROVIDERS` includes `openligadb`, `openfootball`, `open_matchday`, `livescore_football`, `bzzoiro`, `highlightly` and `api_ninjas`; it does not include `openfooty`.
- `sync_free_source_results` is called by `app.py::_sync_completed_sportmonks_results` (around lines 827 onward).
- Free-source matching requires a namespaced provider fixture ID such as `openfootball:<provider-id>`, a retained `football_fixture_sources` source record, and provider-specific final-score verification. If any canonical entity ID is present, all four canonical competition/season/home-team/away-team IDs must be present and match the provider entity crosswalk.
- `prediction_evaluation.py::_verified_actual_score` accepts only Sportmonks or the listed free fixture providers with their exact provider-specific verification trail. It does not accept `fixture_provider="openfooty"`.

The free-source result verifier is real and useful, but it currently verifies provider-native fixture identities. It does not yet establish a verified link from an Engine canonical fixture ID to the provider-native result fixture ID stored in the result source.

## 4. Learning dataset and governance are implemented, but not ready for OpenFooty

### 4.1 Eligibility and dataset export

- `learning_dataset.py::SUPPORTED_LEARNING_FIXTURE_PROVIDERS` includes Sportmonks and the supported free providers; it excludes `openfooty`.
- `_eligible_row` requires a supported fixture provider, stable record and fixture IDs, a pre-kickoff prediction, a result verified after kickoff, a result accepted by `_verified_actual_score`, and a valid feature snapshot.
- `_load_feature_snapshot` accepts schema versions `prediction-features-v1` and `prediction-features-v2`; it requires both teams and calculated features, a finite JSON-safe snapshot, and `captured_at <= predicted_at < kickoff`.
- `build_learning_dataset` deduplicates by fixture identity, excludes conflicting verified scores and produces chronological 70% train / 15% validation / 15% test splits. It is an offline export; it does not train or alter the production model.

### 4.2 Learning audit and promotion governance

- `learning_readiness_audit.py::build_learning_readiness_audit` reads the ledger, builds the eligible dataset and runs offline experiments. It reports that it performs zero prediction-ledger writes and does not modify the live model.
- `learning_governance.py::assess_promotion` requires at least 200 verified fixtures overall, at least 50 validation and 50 untouched test fixtures, a versioned trained-feature candidate and artifact digest, performance gates, human approval, and confirmed rollback/monitoring plans. Its `promotion_authorized` result is always false; release remains a separate human decision.
- `evaluate_monitoring_window` requires at least 30 completed verified fixtures and only returns monitoring/review status. It does not deploy or roll back a model.

### 4.3 Latest retained readiness evidence

The latest retained audit located in the repository is `reports/learning_readiness/archive/20261127T082907Z.json`, generated 2026-11-27. It reports:

| Measure | Retained value |
|---|---:|
| Ledger records received | 74 |
| Eligible records before deduplication | 0 |
| Unique verified fixtures | 0 |
| Missing feature snapshot | 33 |
| Missing/invalid result verification timestamp | 33 |
| Prediction not before kickoff | 4 |
| Unsupported fixture provider | 4 |
| Offline experiment | `blocked_insufficient_sample` |

This is a retained historical report, not a fresh query of the live database. It explicitly records read-only database access, zero ledger writes, no raw feature/ledger export, and no model/weight/TVD changes.

## 5. Exact integration gaps to close for one OpenFooty match

1. Keep the Engine canonical fixture ID separate from each provider-native fixture ID. Persist the canonical competition/season/team IDs and the exact source-provider fixture ID(s) with provenance.
2. Fix app row construction to carry the selected fixture's actual provider rather than defaulting to Sportmonks, and populate canonical entity IDs from the validated Engine response.
3. Add a fail-closed result-verification bridge that resolves a provider-native final result to the exact Engine canonical fixture ID. Require exact source ID, canonical crosswalk, sides, competition, season, timezone-aware kickoff and unambiguous 90-minute score. Do not simply add `openfooty` to an allow-list without this identity proof.
4. Extend `_verified_actual_score` and `learning_dataset` only after the canonical-to-source result mapping is specified and tested. Preserve both canonical and source identities; do not overwrite a canonical ID with a provider ID.
5. After a real OpenFooty prediction is permitted and stored, run the existing verified-result sync, evaluation and offline dataset builder on that exact ledger row. Require a pre-kickoff feature snapshot and independently verified final result. Do not train or promote a model from one match.
6. Preserve the existing weights, tactical split, ten-match history window and 60/40 recency policy. No imputation, missing-weight redistribution, automatic promotion or production training.

## Conclusion

The app already has a PostgreSQL-compatible prediction ledger, versioned feature snapshots, strict readiness gates, provider-specific final-result verification, evaluation metrics, a leakage-safe dataset builder and fail-closed learning governance. Those components are not yet proven as one OpenFooty v2 pipeline. The OpenFooty gate currently blocks before prediction/storage; the ledger's provider/canonical identity fields do not yet align with the provider-specific result verifier; and the latest retained learning audit has zero eligible verified fixtures. The correct state remains BLOCKED for end-to-end OpenFooty prediction-to-learning proof.
