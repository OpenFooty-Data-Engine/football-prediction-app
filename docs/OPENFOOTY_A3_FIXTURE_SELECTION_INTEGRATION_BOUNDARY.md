# A3 — OpenFooty main fixture-selection integration boundary

> **Historical record.** This document predates the OpenFooty-only cutover and
> still refers to retired providers (`sportmonks`). It is kept for the design
> rationale and audit trail, not as current guidance. Current architecture:
> `docs/OPENFOOTY_ONLY_DATA_ARCHITECTURE.md`; current contract:
> `docs/PREDICTION_LEDGER_CONTRACT.md` and `AGENTS.md`.

**Status:** A3.1–A3.4 and A3.5a–A3.5e fixture-selection path implemented; standard prediction cutover remains blocked pending reviewed evidence and model profiles  
**Date:** 29 November 2026  
**Scope:** offline architecture and integration guardrails only

## Decision

Do not connect OpenFooty v1 catalogue rows directly to the provider-specific picker. A separate OpenFooty v2 main-picker mode now consumes the evidence-gated v2 catalogue, displays only reviewed candidates as selectable, and stops before the legacy provider path. This is a read-only fixture-selection integration, not authorization to run the prediction model. The downstream history/profile and approved component evidence gates remain in force.

## Verified current boundaries

1. OpenFooty fixture-catalogue v1 is a read-only search/selection aid. Its rows always carry `lifecycle_status=unknown` and `prediction_ready=false`; the source-calendar date is not a verified UTC kickoff or proof of a scheduled fixture.
2. The current engine v6 `teams.csv.team_id` and fixture-side IDs are legacy/source-facing IDs. The engine's separate provider-neutral team identity registry is a different namespace. A registry UUID must not be inferred from a v6 team ID or display name.
3. The app has its own existing identity namespace: its `football_teams` keys and current production prediction path are Sportmonks-backed. The app's existing `canonical_entity_id` is not interchangeable with an engine `canonical_team_id`.
4. OpenFooty v1 remains unchanged and lacks an identity namespace; v2 declares canonical identity namespace and registry versions. The app pins and validates the v2 catalogue and response schemas.
5. With OpenFooty main-picker mode off, the legacy app picker remains provider-specific. With OpenFooty mode on, the app displays v2 candidate evidence and stops before provider collection, model execution and ledger handling.
6. The app-side engine-to-app team bridge resolver is implemented, but its checked-in registry is intentionally empty. The v2 response also does not supply approved seven-component model scores or canonical team history profiles. Standard prediction remains blocked.

## Prohibited shortcuts

- Do not append v1 OpenFooty catalogue rows to the existing temporary fixture store or treat their IDs as Sportmonks IDs.
- Do not map teams by exact or normalized display-name equality alone.
- Do not translate engine UUIDs into app IDs without an explicit, approved, auditable bridge.
- Do not use Sportmonks as a silent fallback for OpenFooty history, identities, fixture selection, or model features.
- Do not mark an unknown lifecycle or missing kickoff as scheduled/eligible.
- Do not calculate missing model component scores, redistribute weights, impute observations, or invoke the model before the strict gate passes.
- Do not modify engine canonical datasets or prediction-ledger records from the app.

## Required implementation sequence

### A3.1 — Engine canonical fixture identity projection

Add a separately versioned, read-only canonical fixture projection. It must distinguish the existing v6 legacy fixture ID from a project-owned canonical fixture identity, resolve both fixture sides through the engine's persisted canonical-team registry, and retain competition/season membership separately. Ambiguous or unresolved sides produce no canonical fixture identity. Do not rewrite v6 fixture rows or IDs.

### A3.2 — Identity and lifecycle readiness evidence

Require explicit evidence for both side mappings and fixture identity. Keep lifecycle, schedule confirmation, kickoff instant, source provenance and snapshot freshness as separate fields. Unknown or conflicting values remain unknown/conflicted and block readiness.

### A3.3 — Versioned cross-repository contract

Introduce a new contract version (do not alter v1) with required fields for:
- identity namespace and registry version;
- canonical fixture ID and canonical home/away team IDs;
- source/legacy IDs as separate provenance fields;
- competition and season IDs;
- lifecycle and kickoff evidence/readiness;
- exact source snapshot/artifact/run provenance;
- request correlation and validation diagnostics.

The engine owns identity decisions. The app consumes the resulting contract read-only.

### A3.4 — Explicit app compatibility bridge

Before any production picker switch, provide a reviewed mapping from engine canonical team IDs to the app's retained entities, or migrate the app read path through a separately versioned read-only identity layer. Require parity checks for both sides, competition/season scope, and historical joins. Never mint or approve engine identities in the app.

### A3.5a — Engine v2 response producer

The engine emits a correlated v2 fixture response from retained source rows and reviewed evidence registries. Missing registries produce blocked readiness; no identity, schedule or freshness approvals are inferred. V1 remains unchanged.

### A3.5b — Reviewed app team identity bridge

Added a versioned, read-only mapping registry from engine canonical team UUIDs to exact app `football_teams.team_id` values, scoped by competition and season. The resolver requires response correlation, schema validity, matching engine identity-registry version, selection readiness, and one approved mapping for each side. The checked-in mapping registry is intentionally empty because no reviewed engine-to-app mappings are available. Candidate, missing, disputed, retired, duplicate, or cross-scope mappings remain blocked. No name-based or provider-ID fallback is allowed.

### A3.5c — Engine v2 selection catalogue

The engine now emits a versioned v2 fixture selection catalogue beside v1. Each candidate carries separate canonical and source identities, reviewed lifecycle confirmation, exact timezone-aware kickoff, provenance, freshness and explicit blockers. Only `selection_ready=true` rows are eligible for the app picker. The workflow reads the latest retained canonical artifact and does not dispatch collection.

### A3.5d — App v2 picker consumer

The app pins the engine v2 catalogue schema, validates catalogue semantics and request correlation, requires v2 fixture response artifacts, and renders only selection-ready rows as selectable. It also evaluates the app team identity bridge and existing v2 prediction hard-stop.

### A3.5e — Explicit main-picker mode

The app provides a `Use OpenFooty v2 as the main fixture source for this session` switch. When enabled, it stops before the legacy provider-specific picker, provider collection, model execution and ledger handling. This prevents implicit fallback. With the switch off, the existing provider workflow remains unchanged.

### A3.5f — Standard prediction pipeline

Only after A3.1–A3.5e pass:
- use the canonical fixture projection as the main picker's authoritative OpenFooty source;
- carry the selected canonical fixture ID and identity namespace unchanged through the request, profile adapter, readiness report and ledger identity;
- load only evidence whose team IDs match the selected canonical sides;
- retain the existing strict component gate and block prediction until every approved component is genuinely supplied;
- prove that no other provider is called as an implicit fallback.

## Acceptance tests for the eventual cutover

- v1 contracts and current app identity rows remain byte-for-byte/behaviorally unchanged.
- Unknown, missing, duplicate or conflicting canonical fixture/team mappings fail closed.
- Same display names in different source namespaces do not create identity links.
- Fixture-side IDs, history team IDs and selected fixture IDs share the declared namespace and registry version.
- Home/away order, competition, season and kickoff evidence match the selected canonical fixture exactly.
- An OpenFooty selection cannot trigger Sportmonks roster/history collection or another provider fallback.
- Stale snapshots, unknown lifecycle, missing kickoff, incomplete histories and missing approved component scores block prediction before model invocation, feature snapshot creation and ledger writes.
- The app makes no writes to OpenFooty canonical datasets.
- Offline contract, adapter, picker and end-to-end tests pass before any production cutover.

## Current outcome

A3 production picker integration is **not implemented** and must not be represented as complete. The safe next dependency is the engine-side canonical fixture identity projection and its versioned contract. No natural collection, provider request, database write, prediction, ledger write, model-weight change or TVD change is required for that work.
