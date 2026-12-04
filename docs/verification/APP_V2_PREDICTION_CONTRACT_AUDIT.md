# OpenFooty v2 Prediction Contract Audit

**Scope:** Read-only audit of the current OpenFooty v2 application prediction contract, tracing the app adapter, readiness gate, selected-fixture prediction path, and associated tests.

**Observed Facts:**
1. The application relies on a versioned OpenFooty consumer contract (A0 in `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md`).
2. The app requires ten valid pre-kickoff matches per team, preserving latest-five 60% / preceding-five 40% weighting (A1 in `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md`).
3. Readiness is enforced immediately before standard prediction execution (A2 in `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md).
4. The system requires explicit operator-configured freshness thresholds (A2 in `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md).
5. The application uses a read-only interface to OpenFooty data (Cross-repository ownership in `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md`).
6. Engine output currently reports 0 emitted features for target fixtures (run #46812832011 in `docs/PROGRESS_TRACKER.md`).
7. Prediction readiness remains BLOCKED due to lack of source-to-canonical mapping approval (P12 coordinated update in `docs/PROGRESS_TRACKER.md`).

**Required Seven-Component Score-Vector Schema:**
*   **Fact:** The exact seven-component score-vector schema required by the app is **not present** in the provided evidence.
*   **Inference:** This schema is critical for contract validation (A0).

**Engine Emission Status:**
*   **Fact:** The Engine currently reports **0 emitted features** for the selected target fixtures (run #46812832011 in `docs/PROGRESS_TRACKER.md`). It is **not confirmed** that it emits the required seven-component schema.

**Blocking Mismatches:**
1.  **Missing Schema Definition:** The required seven-component score-vector schema is undefined in the evidence.
2.  **Schema Verification:** No evidence confirms the Engine emits this specific schema.
3.  **Readiness Block:** Prediction readiness is explicitly BLOCKED (P12 coordinated update in `docs/PROGRESS_TRACKER.md`).
4.  **Identity Linker:** Zero approved 11footy source links exist, confirming an identity-link blocker (run #46812832011 in `docs/PROGRESS_TRACKER.md`).

**Minimum Evidence/Tests Needed to Unblock:**
1.  **Schema Definition:** Explicit documentation defining the exact seven-component score-vector schema (Source: New documentation/contract definition).
2.  **Engine Emission Proof:** Evidence (e.g., Engine test output, schema validation log) confirming the Engine emits this exact schema for a selected fixture.
3.  **Contract Test:** New offline golden-contract and adversarial tests validating the app's consumption of this specific seven-component schema (A0 in `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md`).

**Source Path Citations:**
*   Contract requirements: `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md`
*   Feature emission status: `docs/PROGRESS_TRACKER.md` (run #46812832011)
*   Readiness status: `docs/PROGRESS_TRACKER.md` (P12 coordinated update)

**Conclusion:** The contract audit is incomplete without the definition of the required score-vector schema and corresponding validation tests.