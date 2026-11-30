# OpenFooty engine-to-app adapter policy

**Status:** design specification only. No adapter is implemented or authorized by this document.

## Purpose and current boundary

The engine currently emits `openfooty-fixture-candidate-review-packet-v1`, a human-review evidence packet. The app accepts `openfooty-fixture-selection-catalogue-v2`, an evidence-gated picker catalogue. They are not wire-compatible.

The review packet's official fixture corroboration is historical audit evidence. It does not establish canonical fixture/team UUIDs, current schedule lifecycle, a current kickoff, or freshness. The review-decision validator also validates proposals only; it does not apply them to canonical registries.

This specification defines the only acceptable direction for a future adapter. It does not authorize promotion of any existing candidate.

## Contract mapping

| App v2 field | Permitted source / rule | Fail-closed behavior |
|---|---|---|
| `request_id` | Exact request identifier supplied by the app for this catalogue request. The adapter must echo it unchanged. | Missing or mismatched correlation rejects the response. The engine must not invent a request ID for an app request. |
| `generated_at_utc` | Adapter response-generation time in UTC. | Must be a valid UTC timestamp ending in `Z`. |
| `source_calendar_window` | Exact start/end/window supplied by the app request. | Never infer a window from packet dates. |
| `identity_namespace` | Fixed namespace `openfooty-canonical-uuid-v1`; registry/projection versions only from the exact registry snapshots used. | Unknown registry versions remain null. |
| `canonical_identity` | Fixture/team UUIDs only from approved canonical identity registries after controlled approval. | Pending, absent, disputed or conflicting identity remains null and blocked. Source-native IDs and names are never canonical IDs. |
| `source_identity` | Exact source ID, source-native fixture ID and verified 64-character source-record hash from the packet. | Missing or invalid source identity/hash rejects that candidate from conversion. |
| `competition_id`, `season_id` | Exact canonical competition/season scope from an approved registry, matched by explicit identifiers and season membership evidence. | No name fallback. Unresolved scope is quarantined outside the v2 `fixtures` array and counted/reported as unmatched or blocked diagnostics. |
| `home_team_name`, `away_team_name` | Source names copied as source labels, not identity evidence. | Names cannot resolve or approve team identity. |
| `source_calendar_date`, `source_clock_time`, `source_timezone` | Exact source fixture date, local clock and timezone, preserving null when unavailable. | Do not derive timezone from competition, venue, browser locale or current location. |
| `kickoff` | UTC instant only when a current, reviewed schedule evidence record supplies a valid local clock/timezone conversion or exact UTC timestamp. | Historical audit, broadcaster-only time, missing timezone, ambiguous/nonexistent local time or unresolved clock yields null UTC and a non-ready status. |
| `lifecycle` | Source-reported status from the source row; confirmed status and confirmation state only from a separately reviewed, current schedule evidence record. | Historical review packet status is not current lifecycle confirmation. Conflicts/unconfirmed status block selection. |
| `provenance` | Exact source URL, retrieval timestamp, parser version and retained snapshot run/artifact/commit metadata. | Missing optional provenance stays null; do not synthesize identifiers or timestamps. Snapshot must be independently validated. |
| `freshness` | Age computed from a valid source retrieval timestamp and adapter generation time, using an explicitly approved positive `limit_hours`. | No freshness limit is currently approved. Do not invent one or mark a row fresh until policy is approved. |
| `selection_ready` | Derived, never copied from the review packet. True only when every app validator identity, lifecycle, kickoff, provenance and freshness condition is met and blockers are empty. | Otherwise false with explicit blockers. |
| `diagnostics`, `response_status` | Counts derived from the actual converted rows and request outcome. | Counts must reconcile exactly. A catalogue with candidates but zero ready rows uses `NO_SELECTION_READY_FIXTURES`. |

## Non-negotiable adapter behavior

1. **Request-scoped:** the app initiates a request; the adapter echoes its exact `request_id`, window and scope.
2. **No identity inference:** never use team-name similarity, fixture-name similarity, date proximity or source-native IDs as canonical identity.
3. **No historical-to-current promotion:** official cross-check evidence in the review packet can support a human investigation, but cannot by itself confirm today's schedule or kickoff.
4. **No implicit decision application:** a validated human worksheet is review evidence only. Canonical identity and schedule state must be applied through the separately controlled registry process before the adapter can consume them.
5. **Freshness is policy-driven:** compute age from retained retrieval time; apply an approved positive limit and approved source-specific rules. Missing timestamps or undefined limits block readiness.
6. **Evidence-preserving:** retain source ID, source fixture ID, record hash, artifact/run references and relevant evidence references. Do not discard conflicting or superseded evidence.
7. **Fail closed:** unknown, missing, stale, conflicted or structurally invalid evidence never produces a selectable fixture.
8. **No side effects:** adapter is read-only. It must not collect, call providers, create mappings, approve lifecycle, write production data, predict, write the ledger or change model configuration.

## Required policy decisions before implementation

These are deliberately unresolved; neither repository currently supplies an approved value or rule for them.

- **Freshness threshold:** positive maximum age in hours, plus whether the threshold differs by source or evidence type.
- **Current schedule evidence policy:** eligible evidence sources, minimum evidence fields, maximum age, conflict handling and whether one or multiple independent current confirmations are required.
- **Kickoff authority:** precedence between official competition/club sources and other schedule sources; treatment of broadcaster-only times and timezone disputes.
- **Canonical promotion process:** exact approved registry records and version identifiers the adapter may trust, including how a reviewed worksheet becomes an applied registry record.
- **Competition/season scope:** authoritative canonical IDs and exact membership evidence required for each source candidate.
- **Unmatched-candidate reporting:** whether unresolved competition/season candidates remain solely in an engine-side quarantine report or are represented through a separately versioned app diagnostic extension. They must not be forced into v2 required fields.

No default values should be selected by implementation convenience. The app v2 schema requires `freshness.limit_hours > 0`, so a valid v2 row cannot honestly represent an undefined freshness policy. Until the decisions above are approved and the required registry/evidence records exist, the correct outcome is no adapter release and zero newly selectable fixtures.

## Implementation acceptance gates

A future adapter PR must include:

- a versioned mapping implementation and schema validation against the app's published v2 JSON Schema;
- request-correlation and calendar-window tests;
- exact identifier/hash preservation tests and negative tests for name fallback;
- canonical registry version and season-membership tests;
- current schedule reconfirmation, kickoff/timezone and conflict tests;
- approved freshness-policy tests, including missing/future/stale timestamps;
- diagnostic count and response-status reconciliation tests;
- a fixture-level invariant that no unresolved candidate can be `selection_ready=true`;
- cross-repository CI evidence using retained fixtures/artifacts only;
- explicit proof that the adapter is read-only and performs no collection or production writes.

## Current decision

**Adapter status: blocked by policy and evidence prerequisites.** The current engine review packet remains a human-review artifact, not an app picker feed. This document changes no data, identity, schedule, prediction, ledger or model state.
