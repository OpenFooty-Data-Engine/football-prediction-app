# E2E Final Result Ingestion Path Audit (2026-12-06)

## Workflow Summary

The final fixture outcome retrieval, normalization, persistence, and reconciliation are primarily driven by the `OpenFooty-Data-Engine` repository, which acts as the sole, read-only provider for `football-prediction-app` (see `football-prediction-app/MULTI_SOURCE_API_ARCHITECTURE.md` lines 2-6).

1. **Retrieval:** Data is retrieved via dedicated engine workflows (e.g., App PR #700, #703/#704) which export read-only CockroachDB evidence, not direct provider calls from the app (see `openfooty_client.py` lines 3-5).
2. **Normalization/Identity:** Canonical fixture identity and competition/season mapping are established by the Engine, validated against a committed catalogue (e.g., `diagnostics/competition_season_scope_catalogue_2026-12-01.json` SHA `c61859fb3af7e872056ec23a9fb7b6cc63a6edbb` from `OpenFooty-Data-Engine/docs/PROGRESS_TRACKER.md`).
3. **Reconciliation/Persistence:** The application consumes engine readiness reports. The readiness gate requires an exact app-engine crosswalk (`test_engine_readiness_bridge.py` lines 4-8) and reports status (e.g., `not_ready` as per `test_engine_readiness_bridge.py` lines 240-244). Persistence of readiness decisions and feature snapshots occurs upon acceptance, but current state shows readiness is **BLOCKED** (see `OpenFooty-Data-Engine/docs/PROGRESS_TRACKER.md`).

## Component Details

*   **Key Functions/Workflows:** Engine workflows (e.g., App PR #711, #700/#703/#704) manage catalogue pinning and evidence export. Application UI interaction uses `openfooty_client.py` and `openfooty_picker_ui.py`.
*   **Provider/Source Fields:** Source identifiers and raw evidence are preserved by the Engine (e.g., `provider_fixture_id` in `provider_source_repository.py` lines 52-53).
*   **Identity Binding:** Canonical identity relies on Engine-validated mappings, not direct app-side binding.
*   **Result Lifecycle:** Fixtures move from candidate status to review pending (`selection_ready=false` in `OpenFooty-Data-Engine/docs/PROGRESS_TRACKER.md`) before any canonical ID or prediction is generated.
*   **Database/Table:** `provider_source_fixtures` and `provider_source_fixture_statistics` in `football-prediction-app/provider_source_repository.py` store raw provider data.
*   **Idempotency/Replay Protection:** Offline tests exist for duplicate forecast prevention (`OpenFooty-Data-Engine/docs/PROGRESS_TRACKER.md`), but the final ingestion path is gated by readiness.

## Test Citations

- Implementation Code: `football-prediction-app/openfooty_client.py:3-5` (Confirms read-only consumption of engine workflows).
- Test Code: `football-prediction-app/test_engine_readiness_bridge.py:240-244` (Confirms readiness gate blocks scoring when crosswalk is not exact).

## End-to-End Real Fixture Status

**No end-to-end real fixture has been shown to successfully pass all readiness gates and be reconciled to a stored prediction row.** All audited fixtures remain `selection_ready=false` and readiness is blocked by the required exact app-engine crosswalk.