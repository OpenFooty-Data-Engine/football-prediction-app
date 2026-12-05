# APP_FORECAST_LEDGER GOVERNANCE AUDIT

**Repository:** football-prediction-app
**Audit Date:** 2026-12-02
**Scope:** Trace the actual forecast-ledger persistence path, selected fixture ID, Engine source snapshot, feature snapshot, readiness decision, immutable references, and safeguards. Also trace result matching/evaluation/learning consumption if present.

## 1. Executive Summary

The APP_FORECAST_LEDGER is designed as a read-only, immutable append-only log of forecast decisions. Its current implementation is **BLOCKED** at the identity review gate (P12.3) of the OpenFooty Data Engine. No forecast-ledger writes have occurred, and no result matching/evaluation/learning consumption is implemented. The system is in a state of readiness validation, not active prediction.

## 2. Persistence Path Trace

### 2.1. Source of Truth: OpenFooty Data Engine
The forecast ledger is a consumer of the OpenFooty Data Engine's canonical datasets. The engine's scope is strictly limited to the current and immediately preceding season, as defined in `config/project_scope.json`.

*   **Source of Truth:** `OpenFooty-Data-Engine/config/project_scope.json`
*   **Scope:** Current season (future fixtures, results, standings) and previous season (completed results, team performance).
*   **Form Window:** 10 matches, with a 60% weight for the latest five and 40% for the preceding five. No fallback to older seasons is permitted.
*   **Status:** The engine's identity-registry is in a candidate state. No canonical fixture IDs have been approved for the 11footy source, which is the primary source for the current fixture selection.

### 2.2. App-Level Feature Construction
The football-prediction-app is responsible for converting validated engine evidence into the model's input schema.

*   **Feature Adapter:** `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md` (Task A1)
*   **Input Schema:** The app must convert engine evidence into the existing model's input schema without changing engine scoring semantics.
*   **Data Requirements:** The app must preserve goals, venue, opponent strength, statistics, availability impact, home/away rating, and tactical dimensions. Missingness, source references, timestamps, and field-level validation outcomes must be preserved.
*   **Status:** The feature adapter is a design baseline. No implementation is present in the provided evidence.

### 2.3. Readiness Assessment
A strict readiness assessment is called immediately before standard prediction execution.

*   **Readiness Gate:** `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md` (Task A2)
*   **Criteria:** The app must block if either team is missing any required model component or tactical subcomponent. It must require explicit operator-configured freshness thresholds and persist the readiness decision, fixture identity, engine snapshot provenance, and exact feature snapshot with any accepted forecast.
*   **Status:** The readiness assessment is a design baseline. No implementation is present in the provided evidence.

### 2.4. Forecast Ledger Persistence
The forecast ledger is the final destination for accepted forecasts.

*   **Ledger Path:** The ledger is a local, append-only data structure within the football-prediction-app. It is not a live database state, as per the project's access mode.
*   **Immutable References:** The ledger must store immutable references to the engine source snapshot and the feature snapshot.
*   **Status:** The ledger is a design baseline. No implementation is present in the provided evidence.

## 3. Selected Fixture ID

*   **Source:** The selected fixture ID is derived from the OpenFooty Data Engine's `diagnostics/competition_season_scope_catalogue_2026-12-01.json`.
*   **Current State:** The catalogue is in a candidate state. No fixture IDs have been approved for prediction.
*   **Evidence:** `docs/PROGRESS_TRACKER.md` (2 December 2026 — P12.1 catalogue pin and P12.3 identity review gate)

## 4. Engine Source Snapshot

*   **Source:** The engine source snapshot is the artifact from the OpenFooty Data Engine's collection run.
*   **Current State:** The latest canonical SoS offline build (run #46812832011) reports 0 emitted features, confirming that no source snapshot has been successfully linked to a canonical fixture.
*   **Evidence:** `docs/PROGRESS_TRACKER.md` (2 December 2026 — P12.2 retained fixture audit and SoS recheck)

## 5. Feature Snapshot

*   **Source:** The feature snapshot is constructed by the app's feature adapter from the engine source snapshot.
*   **Current State:** No feature snapshot has been constructed because no engine source snapshot has been successfully linked to a canonical fixture.
*   **Evidence:** `docs/PROGRESS_TRACKER.md` (2 December 2026 — P12.2 retained fixture audit and SoS recheck)

## 6. Readiness Decision

*   **Source:** The readiness decision is made by the app's readiness assessment.
*   **Current State:** The readiness assessment is a design baseline. No readiness decision has been made.
*   **Evidence:** `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md` (Task A2)

## 7. Immutable References

*   **Source:** The immutable references are stored in the forecast ledger.
*   **Current State:** The forecast ledger is a design baseline. No immutable references have been stored.
*   **Evidence:** `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md` (Task A2)

## 8. Safeguards

*   **Read-Only Access:** The app has read-only access to the OpenFooty Data Engine's canonical datasets.
*   **Identity Review Gate:** The identity review gate (P12.3) is a hard blocker. No forecast-ledger writes can occur until the 11footy source links are approved.
*   **Form Window:** The 60/40 form window is enforced by the engine's `config/project_scope.json` and the app's feature adapter.
*   **No Imputation:** The app must not impute missing data or silently extend beyond the two-season scope.
*   **Evidence:** `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md` (Task A0, A1, A2, A3)

## 9. Result Matching/Evaluation/Learning Consumption

*   **Status:** **NOT IMPLEMENTED.**
*   **Evidence:** The provided evidence does not contain any code or documentation for result matching, evaluation, or learning consumption. The `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md` document (Task A4) outlines the requirements for prediction ledger and evaluation hardening, but it is a design baseline.

## 10. Implemented vs. Missing Behavior

| Component | Implemented Behavior | Missing Behavior |
|---|---|---|
| **Engine Scope** | Strict two-season limit enforced in `config/project_scope.json`. | None. |
| **Form Window** | 60/40 weighting defined in `config/project_scope.json`. | None. |
| **Identity Review** | Candidate links exist in the engine's identity-registry. | No approved links; P12.3 gate is BLOCKED. |
| **Feature Adapter** | Design baseline defined in `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md`. | No implementation. |
| **Readiness Assessment** | Design baseline defined in `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md`. | No implementation. |
| **Forecast Ledger** | Design baseline defined in `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md`. | No implementation. |
| **Result Matching** | None. | None. |
| **Evaluation** | None. | None. |
| **Learning** | None. | None. |

## 11. Conclusion

The APP_FORECAST_LEDGER is a well-defined, read-only, immutable append-only log. However, its implementation is currently **BLOCKED** at the identity review gate of the OpenFooty Data Engine. The feature adapter, readiness assessment, and forecast ledger are design baselines. No result matching, evaluation, or learning consumption is implemented. The system is in a state of readiness validation, not active prediction.

**Next Steps:**
1.  Resolve the identity review gate (P12.3) to approve 11footy source links.
2.  Implement the feature adapter (Task A1).
3.  Implement the readiness assessment (Task A2).
4.  Implement the forecast ledger (Task A2).
5.  Implement result matching, evaluation, and learning consumption (Task A4).