# A3.5b — reviewed engine-to-app team identity bridge

**Status:** bridge contract and fail-closed resolver implemented; no production mappings approved  
**Scope:** offline identity-bridge infrastructure only.

## Identity namespaces

- Engine team identity: OpenFooty canonical team UUIDs, declared by the v2 response's `identity_namespace`.
- App team identity: exact `football_teams.team_id` values.
- Source-native provider team IDs are neither engine canonical IDs nor app team IDs. They are not accepted as mapping keys.

The new `openfooty-app-team-identity-bridge.v1` registry maps an engine canonical team UUID to an app team ID for an exact competition and season. Each mapping carries status, evidence references and creator. An approved, disputed or retired mapping also requires one authenticated project-owner identity (`github:jacksonader003-ship-it`) and a UTC review time; candidate rows carry no approval review metadata. Duplicate canonical mappings and duplicate app targets within a competition/season scope are rejected.

## Resolver behavior

`openfooty_identity_bridge.py` validates the v2 response correlation and schema, validates the mapping registry, checks that the engine team identity registry version matches, and requires a selection-ready fixture with reviewed canonical fixture/team IDs. Both home and away sides must resolve exactly once through approved mappings in the same competition and season. Candidate, disputed, retired, absent, duplicate, cross-scope or conflicting mappings do not resolve.

The result is read-only and explicitly reports `resolved`, `blocked` or `conflicted`. It never writes to the app database or engine datasets.

## Current mapping state

`data/openfooty_app_team_identity_bridge.v1.json` is intentionally valid but empty. No engine-to-app team mapping evidence has been supplied and reviewed in this milestone. Therefore the resolver correctly blocks both sides until explicit mappings are added. No team names, provider IDs, normalized aliases or assumed UUID equivalence are used to populate it.

## Verification

Offline tests cover exact approved mappings, empty registry, candidate mappings, registry-version mismatch, duplicate targets, duplicate canonical scope, selection-not-ready fixtures, request correlation, JSON Schema validation and the checked-in empty registry.

## Non-goals

- No production fixture-picker change yet.
- No automatic mapping from provider crosswalks or team names.
- No database access or writes.
- No identity approvals or schedule approvals.
- No model invocation, prediction ledger write, model-weight change or TVD change.
- No provider requests or natural collection.

A3.5c can use this resolver as a hard gate when integrating the canonical fixture picker. Until reviewed mappings exist, the UI must show the blocked state rather than silently switching to a provider-specific team ID.

## Single project-owner approval control

The registry validator and JSON Schema require the authenticated project owner (`github:jacksonader003-ship-it`) for every approved app-team mapping. Any missing, additional or non-owner reviewer identity is rejected. Candidate mappings remain unreviewed and cannot carry reviewer or review-time metadata. This matches the app-to-engine competition/season crosswalk approval gate.

## Cross-Source Identity Contract Boundary

The A3.5b bridge operates within the app's responsibility boundary. It does not modify the engine's identity contract or the OpenFooty-Data-Engine's project scope. The bridge is a read-only consumer of the engine's identity namespace and a producer of app-specific team IDs. The bridge's resolver is a fail-closed gate that blocks prediction execution if the team identity cannot be resolved through approved mappings.