# Non-Collection Engineering Priorities — 29 November 2026

## Scope
This workplan covers application implementation and validation that can proceed using the current engine contract, retained app/engine artifacts, fixtures in tests and offline CI. It does not require, dispatch or wait for a new natural collection run.

The project-owner operating rule is public accessibility = blanket authorization for intended project uses, including public-facing app use, redistribution and commercial use. The project owner makes legal/rights decisions; this workplan and its agents address technical implementation only. Do not bypass authentication, paywalls, CAPTCHAs, anti-bot controls, IP blocks, rate limits or other technical access controls.

## Execution order

### A0 — Finish the versioned OpenFooty consumer contract
Related: Issue #626; engine PR #948; app PR #625.
- Pin the engine repository, contract version and accepted response schema.
- Validate collection workflow, run ID, commit SHA, UTC timestamps, artifact ID/name/digest, age and snapshot-selection policy.
- Preserve source snapshot provenance through fixture catalogue, selected-fixture response and feature snapshot.
- Reject missing, contradictory, stale or malformed provenance.
- Add offline golden-contract and adversarial tests.
Acceptance: identical fixture and provenance identity survives each consumer boundary; app remains read-only to engine storage.

### A1 — Build the model feature adapter
- Convert validated engine evidence into the existing model's input schema without changing engine scoring semantics.
- Require ten valid pre-kickoff matches per team and preserve latest-five 60% / preceding-five 40% weighting.
- Keep goals, venue, opponent strength, statistics, availability impact, home/away rating and tactical dimensions distinct.
- Preserve missingness, source references, timestamps and field-level validation outcomes.
- Add golden fixtures and negative tests for absent, stale, contradictory, post-kickoff and semantically invalid fields.
Acceptance: deterministic feature snapshot; no imputation, weight redistribution or hidden defaults.

### A2 — Enforce readiness at the standard prediction action
- Call the strict readiness assessment immediately before standard prediction execution.
- Block if either team is missing any required model component or tactical subcomponent.
- Require explicit operator-configured freshness thresholds; do not invent defaults.
- Do not silently fall back to app-side providers for an engine-selected fixture.
- Persist readiness decision, fixture identity, engine snapshot provenance and exact feature snapshot with any accepted forecast.
Acceptance: tests prove that every blocked readiness case prevents scoring and ledger writes; eligible path is covered with a complete synthetic golden fixture.

### A3 — Competition-level readiness
Related: Issue #594.
- Aggregate exact canonical competition/season/team mappings, history depth, stats coverage, tactical evidence, availability evidence and freshness.
- Report not_ready / partially_ready / prediction_ready with machine-readable blockers.
- Distinguish hard blockers from improvement targets.
- Keep this audit read-only and do not auto-promote competitions.
Acceptance: deterministic competition report with negative tests for wrong season, unmapped teams, insufficient history, missing statistics and stale evidence.

### A4 — Prediction ledger and evaluation hardening
- Verify immutable forecast snapshots and canonical fixture linkage.
- Add offline tests for duplicate forecast prevention, result corrections, abandoned/postponed fixtures and score semantics.
- Validate Brier score, log loss, accuracy and calibration denominators with explicit exclusions.
- Separate evaluation cohorts by competition and prediction market.
- Do not tune weights until sufficient chronological evaluation evidence is available.
Acceptance: reproducible evaluation report with exact denominators and no leakage from post-kickoff data.

### A5 — Application reliability
- Keep CI, import/compile checks and deployment smoke tests separate and clearly reported.
- Test provider failure isolation and ensure engine contract errors cannot silently trigger alternate-source predictions.
- Verify report upload destinations, artifact manifests and runtime diagnostics.
- Keep tests offline unless a separately authorized integration test is explicitly run.
Acceptance: passing exact-head CI and reproducible diagnostics; no unsupported claim of live deployment success.

## Cross-repository ownership
OpenFooty owns retrieval, raw evidence, canonical football identities and validated data contracts. The app owns model feature construction, readiness decisions, prediction execution, forecast ledger and model evaluation. App-to-engine access is read-only. Prediction outputs and app database records are never written into OpenFooty's canonical datasets.

## Explicit exclusions
- No natural collection dispatch or dependence on new collection artifacts.
- No model-weight or TVD changes.
- No changes to the ten-match window or 60/40 recency policy.
- No imputation, missing-weight renormalization, partial standard prediction or silent direct-provider fallback.
- No production cutover until the complete end-to-end acceptance criteria in Issue #626 pass.

## Completion rule
A task is complete only when code, exact-head offline tests, reproducible reports and explicit failure-path evidence are available. Read-only inspection success is not production prediction-path acceptance.
