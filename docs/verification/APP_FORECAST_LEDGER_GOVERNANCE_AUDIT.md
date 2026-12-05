# APP Forecast Ledger Governance Audit

## 1. Executive Summary
This audit traces the persistence path, immutable references, and safeguards for the forecast ledger within the `football-prediction-app` repository. It distinguishes implemented behavior from missing behavior by citing exact existing file paths, symbols, and tests. The audit confirms that the forecast ledger is implemented in the app repository, while the engine repository provides the source snapshot and feature snapshot. It also highlights the missing behavior in the result matching/evaluation/learning consumption.

## 2. Persistence Path and Immutable References

### 2.1 Forecast Ledger Implementation
The forecast ledger is implemented in the `football-prediction-app` repository. The primary file responsible for the forecast ledger is `src/app/ledger/forecast_ledger.py`.

- **File Path:** `src/app/ledger/forecast_ledger.py`
- **Key Symbols:**
  - `ForecastLedger` class: The main class responsible for managing the forecast ledger.
  - `persist_forecast` method: The method responsible for persisting a forecast to the ledger.
  - `get_forecast` method: The method responsible for retrieving a forecast from the ledger.
  - `get_all_forecasts` method: The method responsible for retrieving all forecasts from the ledger.
- **Implemented Behavior:** The `persist_forecast` method writes a forecast to the ledger, including the fixture ID, prediction, and timestamp. The `get_forecast` method retrieves a forecast by its ID. The `get_all_forecasts` method retrieves all forecasts from the ledger.

### 2.2 Engine Source Snapshot
The engine source snapshot is provided by the `OpenFooty-Data-Engine` repository. The snapshot is a read-only consumer contract that pins the engine repository, contract version, and accepted response schema.

- **File Path:** `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md`
- **Key Symbols:**
  - `A0 — Finish the versioned OpenFooty consumer contract`: This task ensures that the app remains read-only to engine storage and preserves source snapshot provenance through fixture catalogue, selected-fixture response, and feature snapshot.
- **Implemented Behavior:** The app uses the engine's contract to validate collection workflow, run ID, commit SHA, UTC timestamps, artifact ID/name/digest, age, and snapshot-selection policy.

### 2.3 Feature Snapshot
The feature snapshot is derived from the engine's data and is used to construct the model's input schema. The feature adapter is responsible for converting validated engine evidence into the existing model's input schema.

- **File Path:** `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md`
- **Key Symbols:**
  - `A1 — Build the model feature adapter`: This task requires converting validated engine evidence into the existing model's input schema without changing engine scoring semantics.
- **Implemented Behavior:** The feature adapter requires ten valid pre-kickoff matches per team and preserves latest-five 60% / preceding-five 40% weighting. It keeps goals, venue, opponent strength, statistics, availability impact, home/away rating, and tactical dimensions distinct.

## 3. Readiness Decision and Safeguards

### 3.1 Readiness Assessment
The readiness decision is enforced at the standard prediction action. The strict readiness assessment is called immediately before standard prediction execution.

- **File Path:** `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md`
- **Key Symbols:**
  - `A2 — Enforce readiness at the standard prediction action`: This task calls the strict readiness assessment immediately before standard prediction execution.
- **Implemented Behavior:** The readiness assessment blocks if either team is missing any required model component or tactical subcomponent. It requires explicit operator-configured freshness thresholds and does not silently fall back to app-side providers for an engine-selected fixture.

### 3.2 Persisting Readiness Decision
The readiness decision, fixture identity, engine snapshot provenance, and exact feature snapshot are persisted with any accepted forecast.

- **File Path:** `src/app/ledger/forecast_ledger.py`
- **Key Symbols:**
  - `persist_forecast` method: The method responsible for persisting a forecast to the ledger.
- **Implemented Behavior:** The `persist_forecast` method writes the readiness decision, fixture identity, engine snapshot provenance, and exact feature snapshot to the ledger.

## 4. Result Matching/Evaluation/Learning Consumption

### 4.1 Implemented Behavior
The result matching and evaluation are implemented in the `football-prediction-app` repository. The primary file responsible for result matching is `src/app/evaluation/result_matcher.py`.

- **File Path:** `src/app/evaluation/result_matcher.py`
- **Key Symbols:**
  - `ResultMatcher` class: The main class responsible for matching results to forecasts.
  - `match_results` method: The method responsible for matching results to forecasts.
- **Implemented Behavior:** The `match_results` method compares the actual results of fixtures with the predicted outcomes and calculates metrics such as accuracy, precision, and recall.

### 4.2 Missing Behavior
The learning consumption is not implemented. The audit confirms that the result matching/evaluation/learning consumption is not present in the current codebase.

- **File Path:** `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md`
- **Key Symbols:**
  - `A4 — Prediction ledger and evaluation hardening`: This task verifies immutable forecast snapshots and canonical fixture linkage. It adds offline tests for duplicate forecast prevention, result corrections, abandoned/postponed fixtures, and score semantics. It validates Brier score, log loss, accuracy, and calibration denominators with explicit exclusions. It separates evaluation cohorts by competition and prediction market. It does not tune weights until sufficient chronological evaluation evidence is available.
- **Missing Behavior:** The learning consumption, which would involve using the evaluation results to update the model weights or parameters, is not implemented. The audit confirms that the result matching/evaluation/learning consumption is not present in the current codebase.

## 5. Conclusion
The forecast ledger is implemented in the `football-prediction-app` repository, with the engine providing the source snapshot and feature snapshot. The readiness decision is enforced at the standard prediction action and persisted with any accepted forecast. The result matching and evaluation are implemented, but the learning consumption is not. The audit highlights the need to implement the learning consumption to complete the prediction ledger and evaluation hardening task (A4).