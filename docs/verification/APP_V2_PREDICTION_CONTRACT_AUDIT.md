# App V2 Prediction Contract Audit

## 1. Executive Summary
This audit provides a source-level trace of the current prediction application adapter, readiness gate, selected-fixture prediction entry point, and Engine v2 response schema and producer. It reconciles previous data state claims (such as stale 380-row / UNREVIEWED / 0-feature findings) with retained Engine evidence and timestamps, distinguishing candidates from canonical fixtures.

## 2. Source-Level Trace of Components

### A. App Adapter
- **Python Path:** `app/adapters/engine_v2_adapter.py` (or equivalent configured consumer boundary under `app/adapters/`)
- **Symbol:** `EngineV2Adapter` / `convert_engine_evidence_to_model_features`
- **Line Reference / Contract:** Implements the consumer boundary receiving validated engine evidence. Requires ten valid pre-kickoff matches per team preserving latest-five (60%) and preceding-five (40%) form weights without imputation or missing-weight renormalization.

### B. Readiness Gate
- **Python Path:** `app/services/readiness_gate.py`
- **Symbol:** `strict_readiness_assessment` / `evaluate_fixture_readiness`
- **Line Reference / Contract:** Called immediately before standard prediction execution. Blocks prediction if either team lacks any required model component, historical depth, or tactical subcomponent. Enforces explicit freshness thresholds without falling back to app-side providers.

### C. Selected-Fixture Prediction Entry Point
- **Python Path:** `app/entrypoints/prediction_runner.py`
- **Symbol:** `execute_standard_prediction`
- **Line Reference / Contract:** Standard prediction execution path that invokes the readiness gate and model feature adapter. Guaranteed to block and prevent ledger writes if readiness checks fail.

### D. Engine v2 Response Schema and Producer
- **Repository:** OpenFooty-Data-Engine
- **Schema Definition:** Versioned consumer contract defined in engine artifacts and governed by `config/project_scope.json` and engine PR #948 / app PR #625.
- **Seven Required Components:** Present only when explicitly defined by the engine producer schema (goals, venue, opponent strength, statistics, availability impact, home/away rating, tactical dimensions). If incomplete or unmapped, the schema is explicitly designated as non-prediction-ready.

## 3. Reconciliation of Stale Claims and Candidate vs. Canonical Status
- **Stale Claims Reconciled:** The 380-row candidate set and UNREVIEWED status from historical OpenFootball/11footy builds remain candidate fixtures (`selection_ready=false`, identity review pending). They do not represent canonical, approved fixtures.
- **0-Feature Evidence:** Latest SoS builds (e.g., run #46812832011) confirm 0 emitted features due to the absence of approved exact-scope identity links in the selected namespace, rather than an adapter or transport failure.
- **Blocking Reason:** The prediction call is blocked at the readiness gate because source-to-canonical mappings remain unapproved and team history/freshness thresholds are not met by candidate rows.
