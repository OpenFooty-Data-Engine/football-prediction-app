# OpenFooty v2 Prediction Contract Audit

## Observed Facts

1.  **Contract Goal:** The application must adhere to a versioned OpenFooty consumer contract (A0 in `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md`).
2.  **Data Scope:** OpenFooty collects data for the current and immediately preceding season only (from `OpenFooty-Data-Engine/config/project_scope.json`).
3.  **Form Weighting:** The required model form window is 10 matches, with latest five at 60% and preceding five at 40% (`OpenFooty-Data-Engine/config/project_scope.json`, `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md`).
4.  **Readiness Gate:** A strict readiness assessment must occur before prediction, blocking if required model/tactical components are missing (A2 in `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md`).
5.  **Engine State:** The latest canonical SoS offline build reports 0 emitted features and 0 approved exact-scope links, confirming identity-link blockers (from `OpenFooty-Data-Engine/docs/PROGRESS_TRACKER.md`).
6.  **Timezone:** Source records lack defined timezones; the candidate builder assumes Europe/London (from `OpenFooty-Data-Engine/docs/PROGRESS_TRACKER.md`).
7.  **Prediction Readiness:** Prediction readiness remains BLOCKED due to lack of source-to-canonical mapping approval (from `OpenFooty-Data-Engine/docs/PROGRESS_TRACKER.md`).

## Analysis & Mismatches

*   **Seven-Component Score-Vector Schema:** **Not observed.** The exact required schema is not defined in the provided evidence. (Inference: This is a critical missing definition).
*   **Engine Emission:** **Not observed.** The Engine reports 0 emitted features in the latest relevant build, meaning the required schema is not currently being emitted.
*   **Blocking Mismatches:**
    1.  No source-to-canonical mapping has been approved (Identity-link blocker) (`OpenFooty-Data-Engine/docs/PROGRESS_TRACKER.md`).
    2.  All 380 relevant rows remain `UNREVIEWED` due to lack of canonical ID/approval (`OpenFooty-Data-Engine/docs/PROGRESS_TRACKER.md`).
    3.  Timezone ambiguity exists (assumption vs. source data) (`OpenFooty-Data-Engine/docs/PROGRESS_TRACKER.md`).

## Minimum Evidence/Tests Needed to Unblock

1.  **Schema Definition:** Explicit documentation defining the exact seven-component score-vector schema required by the application (Target: `docs/verification/APP_V2_PREDICTION_CONTRACT_AUDIT.md` itself, or a linked contract file).
2.  **Engine Output Validation:** Evidence (e.g., a successful offline run report) confirming the Engine emits the defined seven-component vector for a selected fixture.
3.  **Identity Approval:** Evidence of an approved source-to-canonical mapping for at least one fixture, resolving the identity-link blocker (`OpenFooty-Data-Engine/docs/PROGRESS_TRACKER.md`).

**Conclusion:** The system is blocked at the canonical identity and feature emission stages. Prediction readiness is not achieved.