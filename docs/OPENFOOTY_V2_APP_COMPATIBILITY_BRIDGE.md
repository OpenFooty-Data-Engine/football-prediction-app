# OpenFooty v2 app compatibility bridge

**Status:** compatibility and validation layer only. This does not connect the main fixture picker or enable standard predictions.

## Pinned contract

The app carries an exact copy of the engine's `prediction-data-response.v2.schema.json` and validates it using JSON Schema Draft 2020-12 plus cross-field invariants. The v1 validator and v1 response path remain unchanged. The response `contract_version` selects the validator; no version guessing or silent downgrade is permitted.

## Canonical identity mapping

- App fixture identity is taken only from `fixture.canonical_identity.fixture_id`.
- App home/away team identity is taken only from the canonical team UUIDs in `team_profiles.*.canonical_team_id` and fixture canonical identity.
- Provider `source_id` and `source_fixture_id` remain nested under `fixture_context.source_identity`; they are never substituted for canonical UUIDs.
- The selected fixture must match the returned canonical fixture UUID exactly.

## Evidence and prediction gate

The adapter preserves lifecycle, UTC kickoff, provenance, freshness, registry versions, fixture readiness, model readiness, diagnostics and source identity. It maps available team history and availability evidence without filling absent values. All seven existing model score fields remain null because v2 does not carry an approved component-score vector.

The prediction action gate checks preflight correlation, successful workflow completion, v2 schema and semantic validation, exact canonical fixture match, fixture selection readiness, diagnostics, and model approval metadata. Standard prediction execution remains blocked with `openfooty_v2_model_component_scores_not_supplied`. No model call, prediction snapshot, or ledger write is allowed by this bridge.

## Scope and non-goals

- V1 remains supported and unchanged.
- No changes to model weights, TVD, feature formulas, or prediction ledger.
- No provider requests, natural collection, canonical database writes, identity approvals, or schedule approvals.
- No main fixture picker integration in this milestone.
- No claim that the current engine workflow emits v2 yet. The app client can validate and accept a v2 response artifact when a later engine response workflow provides it.
- Missing values remain missing; no imputation, fallback, or score redistribution.

## Verification

Offline tests validate schema conformance, correlation, canonical/source ID separation, profile identity mapping, missing score preservation, readiness invariants, and the continued prediction hard stop.


## A3.5d picker consumer update

The app also pins and validates the engine's `fixture-selection-catalogue-v2` contract. The read-only OpenFooty picker displays candidate rows with their identity, lifecycle, kickoff, freshness and blocker evidence, but only exposes selection controls for rows whose `selection_ready` flag passes semantic validation. The client now requires both v1 and v2 catalogue artifacts and both v1 and v2 fixture-response artifacts; v2 is the primary response while v1 is retained separately for compatibility diagnostics.

The app-side team bridge is evaluated after the v2 fixture response is received. The checked-in bridge registry remains empty, so current candidates are expected to remain blocked. The existing provider-specific production picker is not replaced, and the OpenFooty panel cannot invoke the prediction model or write the ledger.


## History chronology and model recency

The engine v1 stored-data adapter and v2 contract publish each team's recent history in chronological oldest-to-newest order. The app's existing form and tactical analyzers consume model profiles newest-first so the first five entries receive the agreed latest-five weighting. Both app adapters therefore retain the original source sequence in `source_recent_matches` and separately sort the model-facing `matches` by verified UTC kickoff descending. They expose `source_history_order` and `model_history_order` explicitly. This is an ordering translation only: no match is added, removed, imputed, or rewritten, and prediction execution remains blocked until the component evidence is approved.
