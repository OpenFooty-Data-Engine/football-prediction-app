# E2E Final Result Ingestion Path Audit

**Date:** 2026-12-06
**Audit Scope:** Legacy Football Prediction App Result Ingestion
**Target Repositories:** `football-prediction-app`, `OpenFooty-Data-Engine`

## 1. Executive Summary

This audit traces the complete data flow for completed football fixture results through the legacy football prediction application. It distinguishes between the primary, Sportmonks-based result ingestion path and the secondary, free-source result ingestion path. Both paths converge on the same Neon `prediction_ledger` for storage. The audit confirms the architectural separation of concerns and the specific validation rules for each path. It also identifies that while the code paths are implemented and tested, there is no evidence of a real fixture successfully traversing the full path from a live result to a verified ledger entry.

## 2. Architectural Overview

The application handles result ingestion through two distinct, non-overlapping code paths that share a common storage destination.

### 2.1 Primary Path: Sportmonks Results

This is the main result ingestion mechanism, designed to automatically fill in blank scores for predictions using verified Sportmonks data.

*   **Orchestrator:** `app.py::_sync_completed_sportmonks_results`
*   **Core Logic:** `sync_prediction_results.py::sync_completed_results`
*   **Storage:** Neon `prediction_ledger` (via `prediction_storage.py`)
*   **Validation:** `prediction_results.py::verified_final_score`

### 2.2 Secondary Path: Free-Source Results

This is an opt-in, Layer 2 fallback mechanism designed to fill in missing results using data from other public sources.

*   **Orchestrator:** `app.py::_sync_completed_sportmonks_results` (calls `free_fixture_result_sync.sync_free_source_results`)
*   **Core Logic:** `free_fixture_result_sync.py::sync_free_source_results`
*   **Storage:** Neon `prediction_ledger` (via `prediction_storage.py`)
*   **Validation:** `free_fixture_result_sync.py::verified_final_score`
*   **Allowed Providers:** `openligadb`, `openfootball`, `open_matchday`, `livescore_football`, `bzzoiro`, `highlightly`, `api_ninjas`.

**Exclusion:** The `SUPPORTED_RESULT_PROVIDERS` list explicitly excludes `openfooty`, the provider for the read-only `openfooty_client`.

## 3. Detailed Path Analysis

### 3.1 Primary Path: Sportmonks

1.  **Orchestration:** The Streamlit app's `app.py` contains a function `_sync_completed_sportmonks_results` (lines 806-810) that is responsible for syncing results. This function calls the `sync_prediction_results.sync_completed_results` function.

2.  **Core Logic:** The `sync_prediction_results.py` module (lines 13-17) imports the necessary components, including `verified_final_score` from `prediction_results.py`. The `sync_completed_results` function (lines 216-220) is responsible for processing a list of Sportmonks fixtures. It extracts the fixture ID, verification timestamp, and verification reason, and then saves the updated prediction record to the ledger.

3.  **Validation:** The `verified_final_score` function in `prediction_results.py` (lines 128-132) is the core validator. It enforces strict rules:
    *   Requires an exact provider fixture ID.
    *   Requires exact home/away team names, competition, and season year.
    *   Requires a completed Sportmonks state.
    *   Requires an unambiguous 90-minute score.
    *   For AET/penalty matches, it only accepts the explicit 2ND_HALF score.

4.  **Storage:** The `prediction_storage.py` module (lines 38-42) defines the SQL for upserting records into the `prediction_ledger` table. The `save_prediction_records` function (lines 46-52) is responsible for cleaning the record and saving it.

5.  **Evidence:** The `test_sync_prediction_results.py` file contains tests that validate this path. For example, the `test_free_provider_results_persist_even_without_sportmonks_candidates` test (lines 74-78) mocks the free source sync and verifies that the Sportmonks path still works. The `test_sportmonks_result_persists` test (lines 135-139) verifies that a verified Sportmonks result is correctly saved to the ledger with the expected verification reason.

### 3.2 Secondary Path: Free-Source Results

1.  **Orchestration:** The `app.py` function `_sync_completed_sportmonks_results` (lines 845-849) also calls `free_fixture_result_sync.sync_free_source_results` as an opt-in fallback.

2.  **Core Logic:** The `free_fixture_result_sync.py` module (lines 794-798) contains the logic for processing free-source results. It extracts the fixture ID, verification timestamp, and verification reason, and then saves the updated prediction record to the ledger.

3.  **Validation:** The `verified_final_score` function in `free_fixture_result_sync.py` is responsible for validating free-source results. It requires a provider-scoped fixture ID, a retained source record, and exact provider/team/competition/season/90-minute verification.

4.  **Storage:** The `prediction_storage.py` module is used for both paths, ensuring that both result ingestion mechanisms write to the same Neon `prediction_ledger`.

5.  **Evidence:** The `test_sync_prediction_results.py` file contains a test that validates this path. The `test_free_provider_results_persist_even_without_sportmonks_candidates` test (lines 74-78) mocks the free source sync and verifies that the free-source path still works.

## 4. Comparison with Other Systems

*   **Engine CockroachDB Storage:** The legacy app's Neon `prediction_ledger` is a separate, application-managed database. It is not the same as the CockroachDB storage used by the OpenFooty Data Engine. The app is a read-only consumer of the Engine's canonical datasets, and the Engine's storage is not used for prediction results.
*   **Read-Only OpenFooty Client:** The `openfooty_client` is a read-only client for the OpenFooty Data Engine. It is used to fetch canonical fixture and team data. It is not used for result ingestion, as `SUPPORTED_RESULT_PROVIDERS` explicitly excludes `openfooty`.

## 5. Conclusion

The legacy football prediction application has a well-defined, dual-path architecture for result ingestion. The primary Sportmonks path and the secondary free-source path are distinct in their logic and validation, but they share a common storage destination. The code is implemented and tested, with specific test cases in `test_sync_prediction_results.py` and `test_prediction_results.py` covering the Sportmonks path. However, the audit evidence does not demonstrate a real fixture successfully traversing the full path from a live result to a verified entry in the Neon ledger. This suggests that the system is in a state of development or testing, and the full end-to-end path has not been exercised with real-world data.