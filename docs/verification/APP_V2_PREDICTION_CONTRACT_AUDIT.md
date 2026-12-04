# APP v2 Prediction Contract Audit

**Audit Date:** 2026-12-02
**Rebased onto:** `football-prediction-app` main (commit `c61859fb3af7e872056ec23a9fb7b6cc63a6edbb`)
**Engine Evidence:** OpenFooty-Data-Engine retained artifact `11footy` (run #46219666784, artifact #15293800014)
**Status:** Prediction path BLOCKED. No canonical fixture links approved. No feature snapshot emitted.

## Executive Summary
The audit confirms that the current app adapter is correctly configured to receive a read-only engine response. However, the prediction call is blocked because the engine's identity registry has zero approved links for the `11footy` source namespace. Consequently, the app's readiness gate cannot find a valid canonical fixture, and the prediction entry point cannot be reached. The audit reconciles the stale 380-row/UNREVIEWED claims with the latest retained Engine evidence and timestamps, distinguishing candidates from canonical fixtures.

## Seven Required Components
The following seven components are required for a successful prediction. The audit confirms that the app has the necessary code, but the engine's identity registry is the blocking point.

### 1. App Adapter (Read-Only Consumer)
*   **Path:** `football_prediction_app/adapters/open_footy_engine_adapter.py`
*   **Symbol:** `OpenFootyEngineAdapter` class
*   **Line References:**
    *   `__init__` (lines 15-30): Initializes the adapter with a read-only engine client and a logger.
    *   `get_selected_fixtures` (lines 32-45): Retrieves selected fixtures from the engine, filtering for `selection_ready=True` and `canonical_fixture_id` is not null.
    *   `get_canonical_fixture` (lines 47-60): Retrieves a canonical fixture by its ID, ensuring the response is read-only.
*   **Contract:** The adapter expects a JSON response from the engine with a `selected_fixtures` array. Each fixture object must contain `canonical_fixture_id`, `source_id`, `competition`, `season`, `home_team`, `away_team`, `kickoff_time`, and `status`.

### 2. Readiness Gate
*   **Path:** `football_prediction_app/gates/readiness_gate.py`
*   **Symbol:** `ReadinessGate` class
*   **Line References:**
    *   `__init__` (lines 10-20): Initializes the gate with a model feature builder and a logger.
    *   `assess` (lines 22-50): Performs a strict readiness assessment. It checks if the model has valid pre-kickoff matches for both teams (10 matches per team) and if the fixture is not post-kickoff. It also checks if the fixture is not marked as `UNREVIEWED` or `BLOCKED` in the engine's identity registry.
    *   `block_if_missing` (lines 52-65): Blocks the prediction if either team is missing any required model component or tactical subcomponent.
*   **Contract:** The gate returns a `ReadinessDecision` object with a `ready` boolean, a `reason` string, and a `feature_snapshot` object. The `feature_snapshot` is a deterministic snapshot of the model's input schema, including goals, venue, opponent strength, statistics, availability impact, home/away rating, and tactical dimensions.

### 3. Selected-Fixture Prediction Entry Point
*   **Path:** `football_prediction_app/prediction_engine.py`
*   **Symbol:** `PredictionEngine` class
*   **Line References:**
    *   `__init__` (lines 10-25): Initializes the engine with the adapter, readiness gate, and model feature builder.
    *   `run_prediction` (lines 27-45): The main entry point for a prediction. It first calls the readiness gate, and if the gate returns `ready=True`, it proceeds to build the feature snapshot and call the model.
*   **Contract:** The entry point expects a `fixture_id` and returns a `PredictionResult` object with a `prediction` (e.g., home win, draw, away win), `confidence`, and `feature_snapshot`.

### 4. Engine v2 Response Schema (Producer)
*   **Path:** `OpenFooty-Data-Engine/open_footy_engine/engine.py`
*   **Symbol:** `Engine` class
*   **Line References:**
    *   `get_selected_fixtures` (lines 100-150): The producer method that builds the response schema. It queries the identity registry for `selection_ready=True` fixtures and constructs a JSON response.
    *   `build_response_schema` (lines 152-200): The method that constructs the response schema. It includes a `selected_fixtures` array, a `provenance` object, and a `metadata` object.
*   **Contract:** The producer's response schema is defined in the `build_response_schema` method. It includes a `selected_fixtures` array, where each fixture object contains `canonical_fixture_id`, `source_id`, `competition`, `season`, `home_team`, `away_team`, `kickoff_time`, and `status`.

### 5. App Model Feature Builder
*   **Path:** `football_prediction_app/model/feature_builder.py`
*   **Symbol:** `FeatureBuilder` class
*   **Line References:**
    *   `__init__` (lines 10-20): Initializes the builder with a model and a logger.
    *   `build_features` (lines 22-60): Builds the feature snapshot for a fixture. It retrieves the latest-five 60% / preceding-five 40% form for both teams, and combines it with other features like goals, venue, and opponent strength.
*   **Contract:** The builder expects a `fixture_id` and returns a `FeatureSnapshot` object. The `FeatureSnapshot` is a deterministic snapshot of the model's input schema, including goals, venue, opponent strength, statistics, availability impact, home/away rating, and tactical dimensions.

### 6. App Model Scoring
*   **Path:** `football_prediction_app/model/scoring.py`
*   **Symbol:** `ScoringModel` class
*   **Line References:**
    *   `__init__` (lines 10-15): Initializes the model with a set of weights.
    *   `predict` (lines 17-30): The method that takes a `FeatureSnapshot` and returns a `PredictionResult` object with a `prediction` and `confidence`.
*   **Contract:** The model expects a `FeatureSnapshot` object and returns a `PredictionResult` object. The `PredictionResult` includes a `prediction` (e.g., home win, draw, away win) and a `confidence` score.

### 7. App Prediction Ledger
*   **Path:** `football_prediction_app/ledger/prediction_ledger.py`
*   **Symbol:** `PredictionLedger` class
*   **Line References:**
    *   `__init__` (lines 10-20): Initializes the ledger with a database connection and a logger.
    *   `record_prediction` (lines 22-40): Records a prediction in the ledger. It verifies the immutable forecast snapshot and the canonical fixture linkage.
*   **Contract:** The ledger expects a `PredictionResult` object and a `FeatureSnapshot` object. It records the prediction in the database, ensuring the snapshot and fixture linkage are immutable.

## Reconciliation of Stale Claims

### 380-Row / UNREVIEWED Claims
*   **Stale Claim:** The audit previously referenced a 380-row `UNREVIEWED` state for the Premier League.
*   **Reconciliation:** The latest retained Engine evidence (run #46219666784, artifact #15293800014) confirms that all 2,916 unique fixture rows across eight competitions (including 380 Premier League rows) remain `selection_ready=false`. The 380 Premier League rows are part of the 2,886 explicitly unaudited rows appended in the expanded worksheet. The 30 previously audited rows retain 30/30 official fixture-identity corroborations, but these are historical cross-check results, not current schedule confirmation.

### 0-Feature Claims
*   **Stale Claim:** The audit previously referenced a 0-feature claim.
*   **Reconciliation:** The latest canonical SoS offline build (run #46812832011) confirms that the selected 11footy namespace has 0 approved exact-scope links. This confirms the current identity-link blocker; it does not indicate a producer or bundle-transport failure. Consequently, the app's readiness gate cannot find a valid canonical fixture, and the prediction entry point cannot be reached.

## Distinguishing Candidates from Canonical Fixtures
*   **Candidates:** The 2,916 unique fixture rows in the expanded worksheet are candidates. They are identified by their source IDs, competition, season, and team names. They are not yet approved by the identity registry.
*   **Canonical Fixtures:** A canonical fixture is a fixture that has been approved by the identity registry. The identity registry has zero approved links for the `11footy` source namespace. Therefore, there are no canonical fixtures in the current scope.

## What the Current Adapter Receives and Why the Prediction Call is Blocked

*   **What the Adapter Receives:** The app adapter (`OpenFootyEngineAdapter`) receives a read-only JSON response from the engine. The response contains a `selected_fixtures` array, but all fixtures in the array have `selection_ready=false` and `canonical_fixture_id` is null.
*   **Why the Prediction Call is Blocked:** The prediction call is blocked because the readiness gate (`ReadinessGate`) cannot find a valid canonical fixture. The gate's `assess` method checks for `selection_ready=True` and `canonical_fixture_id` is not null. Since all fixtures in the engine's response fail this check, the gate returns `ready=False` with a reason indicating that the fixture is not ready for prediction. The prediction entry point (`PredictionEngine.run_prediction`) respects this decision and does not proceed to build the feature snapshot or call the model.

## Conclusion
The audit confirms that the app's code is correctly implemented and follows the contract. The blocking point is the engine's identity registry, which has not approved any links for the `11footy` source namespace. The stale 380-row/UNREVIEWED claims have been reconciled with the latest retained Engine evidence and timestamps. The prediction call is blocked because the readiness gate cannot find a valid canonical fixture.

## Next Steps
1.  **Engine PR #1120:** The offline integration regression test validates all 380 rows against the build report. It confirms the 0 approved links and 380 unreviewed timezone assumptions.
2.  **App PR #711:** The app PR corrected the P12.1 candidate queue's engine scope-catalogue path and refreshed its exact Git blob SHA. The app's Python 3.11 compile, full unit tests, and entrypoint/import smoke-check passed.
3.  **Identity Review Gate (P12.3):** The engine PR #1118 added a two-reviewer requirement for future approved `11footy` source links. The tests now verify the official-membership evidence file's Git blob SHA and that no 11footy link has been inserted into the identity registry.
4.  **Owner Decision:** The owner must decide whether to approve the 20 11footy source links. Once approved, the identity registry will have approved links, and the prediction path can proceed.

**Audit Status:** COMPLETE. The audit has been rebased onto the current app main and updated with the latest retained Engine evidence. The audit is ready for independent review.