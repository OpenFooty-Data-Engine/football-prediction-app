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
| `freshness` | For source schedule evidence, compute age from the actual evidence retrieval timestamp to adapter generation/evaluation time using the approved `limit_hours: 24`. Age <= 24 hours is fresh; age > 24 hours is stale. | Missing or future retrieval timestamps are invalid and block readiness. No source-specific exceptions are approved. |
| `selection_ready` | Derived, never copied from the review packet. True only when every app validator identity, lifecycle, kickoff, provenance and freshness condition is met and blockers are empty. | Otherwise false with explicit blockers. |
| `diagnostics`, `response_status` | Counts derived from the actual converted rows and request outcome. | Counts must reconcile exactly. A catalogue with candidates but zero ready rows uses `NO_SELECTION_READY_FIXTURES`. |

## Non-negotiable adapter behavior

1. **Request-scoped:** the app initiates a request; the adapter echoes its exact `request_id`, window and scope.
2. **No identity inference:** never use team-name similarity, fixture-name similarity, date proximity or source-native IDs as canonical identity.
3. **No historical-to-current promotion:** official cross-check evidence in the review packet can support a human investigation, but cannot by itself confirm today's schedule or kickoff.
4. **No implicit decision application:** a validated human worksheet is review evidence only. Canonical identity and schedule state must be applied through the separately controlled registry process before the adapter can consume them.
5. **Freshness is policy-driven:** source schedule evidence has an approved maximum age of **24 hours** (ADP-01). Compute age from retained retrieval time to adapter evaluation time; age <= 24 hours is fresh and age > 24 hours is stale. Missing/future timestamps block readiness. No source-specific exceptions are approved.
6. **Evidence-preserving:** retain source ID, source fixture ID, record hash, artifact/run references and relevant evidence references. Do not discard conflicting or superseded evidence.
7. **Fail closed:** unknown, missing, stale, conflicted or structurally invalid evidence never produces a selectable fixture.
8. **No side effects:** adapter is read-only. It must not collect, call providers, create mappings, approve lifecycle, write production data, predict, write the ledger or change model configuration.

## Required policy decisions before implementation

These are deliberately unresolved; neither repository currently supplies an approved value or rule for them.

- **Freshness threshold (ADP-01):** resolved. Source schedule evidence maximum age is 24 hours, measured from retrieval timestamp to adapter evaluation time; >24 hours is stale; missing/future timestamps are invalid; no source-specific exceptions are approved.
- **Current schedule evidence policy (ADP-02):** resolved on 2026-11-30. Apply the approved source activity-status gates, per-scope primary/corroborating role classification, mandatory evidence fields, tiered confirmation and fail-closed conflict rules in this specification and the engine decision register. This does not approve any individual source; source-specific activity status and downstream-use scope must already be approved.
- **Kickoff authority (ADP-03):** approved on 2026-11-30. Apply the organiser precedence and fail-closed timezone/conflict policy below.
- **Canonical promotion process:** exact approved registry records and version identifiers the adapter may trust, including how a reviewed worksheet becomes an applied registry record.
- **Competition/season scope:** authoritative canonical IDs and exact membership evidence required for each source candidate.
- **Unmatched-candidate reporting:** whether unresolved competition/season candidates remain solely in an engine-side quarantine report or are represented through a separately versioned app diagnostic extension. They must not be forced into v2 required fields.

No default values should be selected by implementation convenience. The approved source schedule-evidence value is `freshness.limit_hours = 24`; this does not resolve other evidence, identity, schedule-authority or lifecycle policies. Until all remaining decisions above are approved and the required registry/evidence records exist, the correct outcome is no adapter release and zero newly selectable fixtures.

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


## Approved ADP-02 — current schedule evidence

ADP-02 is approved as recorded in the engine decision register. The following requirements are mandatory for any future adapter:

### Source activity-status gate

- Public visibility permits discovery and assessment; it does not by itself authorize collection, retention, redistribution, training, prediction or app use.
- Technical tests may use only permitted public routes/methods. No bypass of paywalls, authentication, CAPTCHA, anti-bot controls, rate limits or other technical restrictions.
- Collection/retention requires the source's recorded activity-specific status. Any schedule evidence used to affect app fixture selection additionally requires explicit `DOWNSTREAM_USE_APPROVED` status scoped to current schedule confirmation / fixture-catalogue use.
- `TECHNICAL_TEST_ONLY` evidence cannot feed production. `QUARANTINE_ONLY` may be retained as raw evidence but cannot establish canonical schedule state or selection readiness. `COLLECTION_APPROVED` alone does not authorize downstream app use.
- The adapter must consume, not infer or create, source activity permissions and status.

### Mandatory evidence fields

Preserve source ID and publisher/operator; source-native event ID; exact URL/stable source reference; actual UTC retrieval timestamp; immutable payload SHA-256 and retained artifact/run reference; parser/software version where available; explicit source competition/season IDs and participant IDs; source-reported date and kickoff clock with IANA timezone or exact UTC instant; exact lifecycle/status code/text; and explicit correction/supersession reference where supplied. Missing values remain missing and block any gate that requires them. Names, browser locale, venue geography, page-modified time and file timestamps are not substitutes.

### Source role and confirmation

Classify a source's role per competition, season and schedule-data category in a versioned source assessment. A primary schedule publisher is the competition organiser or participating club publishing its own current schedule directly for the relevant scope. Other publishers are corroborating sources unless separately reviewed and explicitly classified. Do not infer role from popularity, search rank, provider marketing, domain count or API wrappers.

One complete, current, eligible primary schedule observation may establish schedule state when no material conflict exists. If it is incomplete, ambiguous or contradicted, require independent corroboration and keep the candidate blocked until the conflict is resolved. Multiple redistributors of one upstream feed count as one evidence origin. Secondary corroboration cannot silently override primary evidence.

### Freshness and conflicts

ADP-01 remains unchanged: every schedule observation relied on for readiness must be no older than 24 hours at adapter evaluation; >24 hours is stale; missing or future retrieval timestamps are invalid; no source-specific exceptions.

Preserve every observation and hash. Material disagreement about event identity, participants, competition/season, date, kickoff/timezone or lifecycle blocks `selection_ready`. No majority vote, averaging, automatic newest-record selection or name-based resolution. A correction may supersede an earlier record only with an explicit source correction relationship; retain both observations and re-evaluate freshness. Postponement, cancellation, abandonment or rescheduling requires an explicit current status observation; absence from a listing is not proof. Unresolved cases remain blocked/quarantined with machine-readable reason codes.

### Decision scope and release gate

This is technical project policy, not legal advice or an external rights determination. It does not approve any individual source, collection activity, canonical identity, kickoff precedence or fixture. ADP-03 through ADP-06 remain open, and no adapter release or fixture promotion is authorized until all remaining decisions and controlled registry/evidence prerequisites are resolved.


## Approved ADP-03 — kickoff authority

ADP-03 is approved by the project owner as recorded in the engine decision register. The organiser controlling the relevant competition schedule is authoritative for the official fixture date, kickoff and lifecycle. Its role must be explicitly classified for the relevant competition, season and data category under ADP-02. Official club publications corroborate their own fixtures but do not override conflicting organiser evidence.

If the organiser publishes no kickoff time, allow a **club-corroborated provisional** kickoff only when both participating clubs independently publish the same fixture date and exact kickoff instant (or same local clock and IANA timezone), both records pass ADP-01 and ADP-02, and there is no contrary organiser evidence. Preserve this provisional status distinctly; do not call it organiser-confirmed. One club's time or conflicting club times remain unverified and blocked.

Broadcaster schedules, media listings, search snippets, aggregators and general data providers are corroborating/audit evidence only. A broadcaster-only time never establishes a verified or provisional selectable kickoff.

Accept an exact UTC instant or explicit numeric UTC offset. A local clock requires the source-published IANA timezone and timezone-aware conversion. Never infer timezone from venue, competition, country, browser locale or server settings. Ambiguous/nonexistent local times, including DST transitions, fail closed unless an explicit offset/instant resolves them. Preserve the original local date, clock, timezone/offset and converted UTC value.

Any material disagreement about date, clock, timezone or UTC instant between current eligible evidence and the controlling organiser blocks readiness. Do not average, majority-vote or auto-select the newest record. Only an explicitly linked organiser correction may supersede an earlier organiser observation; retain both records and re-evaluate freshness. Club corrections alone do not override the organiser. All relied-upon observations must independently pass the 24-hour ADP-01 threshold and ADP-02 activity/provenance gates.

This is approved technical project policy only. It approves no individual source, collection activity, canonical identity, competition/season mapping or fixture. ADP-04 through ADP-06 are also approved as recorded in the engine decision register.


## Approved ADP-04 — canonical identity promotion

The app may consume canonical identities only from the approved, versioned registries after the two-person review and append-only decision process in the engine decision register. It must validate the decision/registry versions and exact source namespace/native-ID crosswalk. No name/fuzzy matching, alias-only identity, or implicit application of worksheet proposals is permitted. Missing, duplicate, ambiguous or conflicting identities remain blocked.

## Approved ADP-05 — competition and season scope

The app must require an exact approved source-to-canonical competition/season crosswalk and exact season team-membership evidence. Both teams must map to approved canonical teams that belong to the exact season. Do not infer scope from names, date ranges, season labels or neighbouring seasons. Unresolved scope remains outside the v2 fixtures array and is reported through ADP-06 diagnostics.

## Approved ADP-06 — unmatched-candidate diagnostics sidecar

The app may consume openfooty-unmatched-candidate-report-v1 only as a separate, request-correlated diagnostics artifact, never as picker input. Validate exact request ID, window/scope, schema version, generation timestamp, provenance references, payload hash and reconciled counts. Display unresolved candidates only as non-selectable diagnostics/review links. Do not create fixture rows, canonical IDs, predictions, ledger entries or training examples from the sidecar. Missing, stale, mismatched or incomplete reports must be marked as diagnostics unavailable/failed, not interpreted as zero unmatched candidates. The engine quarantine remains the authoritative evidence store.
