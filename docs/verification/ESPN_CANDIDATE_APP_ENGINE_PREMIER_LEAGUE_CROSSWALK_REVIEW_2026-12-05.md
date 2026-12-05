# ESPN Chelsea-Liverpool Crosswalk Review Proposal (2026-12-05)

## 1. Goal
Review the proposal to map ESPN candidate identifiers for Chelsea vs. Liverpool to Engine canonical identifiers (`eng-pl`/`eng-pl:2026-27`).

## 2. Current State Analysis
*   **App Canonical/Legacy IDs:** Tracing current identifiers requires inspecting application logic (e.g., `test_prediction_evaluation.py:11-13` shows `season=2026` for Premier League, but no specific ESPN ID is present in source context).
*   **Engine Canonical IDs:** Target is `eng-pl` / `eng-pl:2026-27` (as per task instruction).
*   **Existing Bridge Schema/Reports:** The system requires exact, approved mappings. Evidence from `test_competition_candidate_engine_reconciliation.py:97-102` confirms that for Premier League candidates, `canonical_join_approved` is `False` and `automatic_approval` is `False`.
*   **Approved Mapping:** No exact mapping for ESPN or any other source to `eng-pl:2026-27` is currently approved. `engine_readiness_bridge.py:250-252` explicitly states: "No exact approved canonical competition-season mapping is available; labels and provider-native IDs are not join keys."

## 3. Missing Evidence & Proposal
*   **Missing Evidence:** Explicit human approval evidence for the ESPN candidate mapping is missing. The system requires explicit approval, not inference (as noted in `engine_readiness_bridge.py:47-49`).
*   **Proposal:** A precise mapping can only be proposed if all source IDs (ESPN candidate ID, App canonical ID, Engine canonical ID) are grounded and approved. Currently, they are not.

## 4. Conclusion
No mapping is approved. Human approval evidence is required before any mapping can be considered valid for production readiness (see `docs/OPENFOOTY_COMPETITION_READINESS_SUMMARY.md:87`). This document is for review only.