# OpenFooty v2 Prediction Contract Audit

## Observed Facts

1.  **Contract Goal:** The application must adhere to a versioned OpenFooty consumer contract (A0 in `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md`).
2.  **Data Scope:** OpenFooty collects data for the current and immediately preceding season only (from `OpenFooty-Data-Engine/config/project_scope.json`).
3.  **Form Weighting:** The required model form window is 10 matches, with latest five at 60% and preceding five at 40% (`OpenFooty-Data-Engine/config/project_scope.json`, `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md`).
4.  **Readiness Gate:** A strict readiness assessment must occur before standard prediction execution, blocking if required model/tactical components are missing (A2 in `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md`).
5.  **Engine Output Status:** The latest canonical SoS offline build reports 0 emitted features, indicating no feature payload is currently eligible for consumption (`OpenFooty-Data-Engine/docs/PROGRESS_TRACKER.md`).
6.  **Fixture Status:** 2,916 unique fixture rows are pending identity review; zero canonical fixture/team IDs have been approved (`OpenFooty-Data-Engine/docs/PROGRESS_TRACKER.md`).
7.  **Timezone:** Source records lack defined timezones; the candidate builder assumes Europe/London, which is an explicit assumption, not source evidence (`OpenFooty-Data-Engine/docs/PROGRESS_TRACKER.md`).

## Analysis & Mismatches

*   **Required Score-Vector Schema:** The exact seven-component score-vector schema required by the app is **not defined** in the provided evidence. (Inference: This is a critical missing contract detail).
*   **Engine Emission:** The Engine **does not currently emit** the required schema, as the latest build reported 0 emitted features (`OpenFooty-Data-Engine/docs/PROGRESS_TRACKER.md`).
*   **Blocking Mismatches:**
    1.  No fixture identity approval exists (0 approved links out of 2,916 candidates) (`OpenFooty-Data-Engine/docs/PROGRESS_TRACKER.md`).
    2.  Timezone ambiguity exists (assumption vs. source data) (`OpenFooty-Data-Engine/docs/PROGRESS_TRACKER.md`).
    3.  Readiness is blocked because no feature payload is eligible (`OpenFooty-Data-Engine/docs/PROGRESS_TRACKER.md`).

## Minimum Evidence/Tests Needed to Unblock

1.  **Schema Definition:** Explicit documentation or code defining the exact seven-component score-vector schema required by the app (Target: `football-prediction-app` source).
2.  **Engine Output Validation:** Evidence (e.g., a successful offline run report) confirming the Engine emits the required schema structure, matching the contract (Target: `OpenFooty-Data-Engine` source/tests).
3.  **Identity Approval:** Evidence of approved canonical fixture/team/season mappings for a test fixture, satisfying P12.3 requirements (`OpenFooty-Data-Engine/docs/PROGRESS_TRACKER.md`).
4.  **Timezone Resolution:** Source evidence or explicit configuration resolving the timezone for all relevant fixture sources.

**Conclusion:** Prediction readiness remains BLOCKED due to unapproved source-to-canonical mapping and zero emitted features, despite technical interface advancements (P12) (`OpenFooty-Data-Engine/docs/PROGRESS_TRACKER.md`).