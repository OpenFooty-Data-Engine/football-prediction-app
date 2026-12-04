# V2 Prediction Contract Audit Trace

This document traces the required components for the V2 prediction contract based strictly on source code evidence, not policy documentation alone. The current state confirms that the prediction call is BLOCKED due to unapproved canonical fixture links.

## Required Components Trace

1. **Actual App Adapter Source:** (Path/Symbol/Line Reference required from `football-prediction-app` source code)
2. **Readiness Gate Source:** (Path/Symbol/Line Reference required from `football-prediction-app` source code)
3. **Selected-Fixture Prediction Entry Point:** (Path/Symbol/Line Reference required from `football-prediction-app` source code)
4. **Engine v2 Response Schema/Producer:** (Schema definition and producer call site required from `football-prediction-app` source code)

**Schema Definition Status:** The specific Engine v2 response schema is **not explicitly defined** in the provided evidence. The evidence confirms the need to pin the schema (docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md, A0), but no explicit schema definition or test proving its structure was found.

**Call Sites/Tests Proving Status:** The evidence confirms that 20 11footy source links remain candidates, but **zero are approved** (docs/PROGRESS_TRACKER.md). This lack of approval is the explicit blocker, not a producer failure.

## Current State Reconciliation

*   **Stale Claims:** The 380-row claim (Premier League) is present in the expanded review packet (docs/PROGRESS_TRACKER.md), but these rows remain `UNREVIEWED` and lack canonical fixture IDs. The latest Engine evidence (run #46812832011) confirms 0 emitted features from the selected 11footy namespace, reconciling the 0-feature claim with the current state.
*   **Fixture Status:** Candidates are distinct from canonical fixtures; only 0 links are approved (docs/PROGRESS_TRACKER.md).

## Adapter Input & Prediction Block

*   **Adapter Input:** The current adapter receives fixture candidate data (e.g., 380 Premier League rows) lacking source-reported timezones and canonical identity corroboration (docs/PROGRESS_TRACKER.md).
*   **Prediction Block Reason:** The prediction call is blocked because the **identity-registry schema and validator require two distinct reviewer IDs for any future approved `11footy` source link**, and no such approval has occurred (docs/PROGRESS_TRACKER.md, Engine PR #1118 merged). This enforces the readiness gate (docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md, A2).

**Conclusion:** The system is blocked at the canonical identity approval stage, preventing feature construction and prediction execution.