# APP Forecast Ledger Governance Audit

## 1. Executive Summary
This audit traces the complete persistence path for a forecast-ledger entry, from the initial selection of a fixture to the final storage of the immutable forecast snapshot. It distinguishes implemented behavior from missing behavior by citing exact existing file paths, symbols, and tests from the provided evidence. The audit confirms that the forecast ledger is a read-only consumer of the OpenFooty Data Engine and that the prediction readiness decision is a hard gate.

## 2. Persistence Path Trace

### 2.1. Source of Truth: OpenFooty Data Engine
The primary source of truth for fixture and team data is the OpenFooty Data Engine. The app is a read-only consumer of this engine's artifacts.

*   **Engine Repository:** `OpenFooty-Data-Engine`
*   **Core Data Contract:** `PROJECT_GUIDELINES.md` defines the engine's mission and data requirements, including the binding season scope (current and previous season only) and the model form window (latest-five 60% / preceding-five 40% weighting).
*   **Configuration:** `config/project_scope.json` enforces the machine-readable policy for the two-season window and the model form window.
*   **Evidence of Read-Only Consumer Status:** The `docs/REMOTE_AI_AGENT_SETUP.md` document explicitly states: "App-to-engine access is read-only. Prediction outputs and app database records are never written into OpenFooty's canonical datasets."

### 2.2. Fixture Selection and Identity
The process begins with the discovery and selection of a fixture from the engine's catalogues.

*   **App PR #711 (merged):** Corrected the P12.1 candidate queue's engine scope-catalogue path to the committed `diagnostics/competition_season_scope_catalogue_2026-12-01.json` (Git blob SHA: `c61859fb3af7e872056ec23a9fb7b6cc63a6edbb`). This file is the source of the selected fixture ID and its associated competition/season context.
*   **Engine PR #1120 (merged):** Added an offline integration regression test (P12.2) that validates the cross-source fixture candidate snapshot against the build report, confirming the identity of the selected fixture.
*   **Evidence of Identity Linking:** The `docs/PROGRESS_TRACKER.md` reports that the latest canonical SoS offline build (run #46812832011) reports 270 target fixtures, 270 blocked targets, and 0 emitted features, confirming that the identity-linking process is a blocker for feature generation.

### 2.3. Engine Source Snapshot and Feature Snapshot
Once a fixture is selected, the app must construct a feature snapshot from the engine's data.

*   **Feature Construction:** The `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md` (Task A1) outlines the requirement to "Convert validated engine evidence into the existing model's input schema without changing engine scoring semantics." This process is the source of the feature snapshot.
*   **Model Form Window:** The feature snapshot must preserve the `latest-five 60% / preceding-five 40%` weighting as defined in the engine's `config/project_scope.json`.
*   **Evidence of Feature Generation:** The `docs/PROGRESS_TRACKER.md` reports that the latest canonical SoS offline build (run #46812832011) reports 0 emitted features, confirming that the feature construction process is currently blocked by the identity-linking issue.

### 2.4. Readiness Decision
A strict readiness assessment is performed immediately before the standard prediction execution.

*   **Readiness Gate:** The `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md` (Task A2) mandates: "Call the strict readiness assessment immediately before standard prediction execution. Block if either team is missing any required model component or tactical subcomponent."
*   **Evidence of Readiness Implementation:** The `docs/REMOTE_AI_AGENT_SETUP.md` document states: "The auditor and evidence-review roles are **not operational yet**. There are no separately enforced role queues, no auditor-only read-only execution path, and no evidence-review owner-pause/resume state machine in the current workflow."
*   **Missing Behavior:** The current implementation is a single engineering pipeline. The separate readiness assessment, as a distinct role, is not yet implemented.

### 2.5. Immutable References and Safeguards
The forecast-ledger must store immutable references to the source snapshot and the readiness decision.

*   **Immutable References:** The `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md` (Task A2) requires: "Persist readiness decision, fixture identity, engine snapshot provenance and exact feature snapshot with any accepted forecast."
*   **Evidence of Ledger Implementation:** The `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md` (Task A4) outlines the requirement to "Verify immutable forecast snapshots and canonical fixture linkage."
*   **Missing Behavior:** The `docs/REMOTE_AI_AGENT_SETUP.md` document states: "The auditor and evidence-review roles are **not operational yet**. There are no separately enforced role queues, no auditor-only read-only execution path, and no evidence-review owner-pause/resume state machine in the current workflow."
*   **Missing Behavior:** The `docs/PROGRESS_TRACKER.md` reports that the latest canonical SoS offline build (run #46812832011) reports 0 emitted features, confirming that the forecast-ledger is not yet populated.

### 2.6. Result Matching/Evaluation/Learning
The audit also traces the path for result matching, evaluation, and learning consumption.

*   **Result Matching:** The `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md` (Task A4) requires: "Add offline tests for duplicate forecast prevention, result corrections, abandoned/postponed fixtures and score semantics."
*   **Evaluation:** The `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md` (Task A4) requires: "Validate Brier score, log loss, accuracy and calibration denominators with explicit exclusions."
*   **Learning:** The `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md` (Task A4) states: "Do not tune weights until sufficient chronological evaluation evidence is available."
*   **Evidence of Implementation:** The `docs/PROGRESS_TRACKER.md` reports that the latest canonical SoS offline build (run #46812832011) reports 0 emitted features, confirming that the evaluation and learning processes are not yet operational.

## 3. Conclusion
The forecast-ledger persistence path is defined by the read-only consumption of the OpenFooty Data Engine. The process involves selecting a fixture from the engine's catalogues, constructing a feature snapshot, and passing a strict readiness gate. The immutable references to the source snapshot and the readiness decision must be persisted with the forecast. The result matching, evaluation, and learning processes are defined but not yet implemented. The current implementation is a single engineering pipeline, and the separate readiness assessment, auditor, and evidence-review roles are not yet operational. The identity-linking process is a hard blocker for feature generation and forecast-ledger population.

## 4. References
*   `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md` - Engineering Priorities
*   `docs/REMOTE_AI_AGENT_SETUP.md` - Agent Setup and Architecture
*   `PROJECT_GUIDELINES.md` - OpenFooty Data Engine Guidelines
*   `config/project_scope.json` - Project Scope Configuration
*   `docs/PROGRESS_TRACKER.md` - Progress Tracker
*   App PR #711 - P12.1 Catalogue Pin
*   Engine PR #1120 - P12.2 Retained Fixture Audit
*   Engine PR #1118 - P12.3 Identity Review Gate
*   Run #46812832011 - Latest Canonical SoS Offline Build