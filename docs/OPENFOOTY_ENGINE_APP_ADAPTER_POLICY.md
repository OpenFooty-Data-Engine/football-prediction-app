# OpenFooty engine-to-app adapter policy

**Status:** read-only v2 consumer implemented; offline CI verified. Live credential smoke testing remains pending.

## Purpose and current boundary

The engine retains `openfooty-fixture-candidate-review-packet-v1` as a separate human-review artifact and emits `openfooty-fixture-selection-catalogue-v2` from canonical snapshots plus versioned identity and schedule evidence. The app's read-only GitHub Actions client dispatches the catalogue workflow, validates the v1/v2 responses and exposes only `selection_ready=true` rows. The review packet is not used as a wire-format substitute.

The review packet's official fixture corroboration is historical audit evidence. It does not establish canonical fixture/team UUIDs, current schedule lifecycle, a current kickoff, or freshness. The review-decision validator also validates proposals only; it does not apply them to canonical registries.

This specification documents the implemented read-only boundary and the evidence conditions that still block individual candidates.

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
| `schedule_evidence` | Exact publisher, HTTPS source URL, actual UTC retrieval timestamp, payload SHA-256, retained artifact reference, evidence references, reviewer and review timestamp; also preserves the organiser's date, local clock, IANA timezone or exact UTC/offset kickoff and the derived UTC instant. Includes computed age and the fixed 24-hour limit. | Missing provenance/review metadata, stale/future evidence or age greater than 24 hours blocks selection. A fresh fixture snapshot cannot make stale schedule evidence fresh. |
| `provenance` | Exact source URL, retrieval timestamp, parser version and retained snapshot run/artifact/commit metadata. | Missing optional provenance stays null; do not synthesize identifiers or timestamps. Snapshot must be independently validated. |
| `freshness` | Compute freshness separately for the source fixture observation and the reviewed schedule-evidence observation, each from its own actual retrieval timestamp to adapter evaluation time using `limit_hours: 24`. Both must be fresh. The 36-hour canonical artifact lookup is a snapshot-availability check, not a substitute for either evidence-age check. | Missing or future timestamps, stale evidence or an age greater than its limit blocks readiness. No source-specific exceptions are approved. |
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

## Approved policies and remaining operational prerequisites

- **ADP-01 — freshness:** approved 24-hour maximum age for every source fixture and schedule-evidence observation relied on for readiness. The engine v2 producer and app validators now enforce separate retrieval timestamps and fail closed on missing, future, stale or internally inconsistent ages.
- **ADP-02 — schedule evidence:** approved technical evidence requirements include publisher/source role, exact source reference, retrieval timestamp, payload hash, retained artifact reference, explicit lifecycle, confirmation and conflict handling. These requirements do not create a source-permission gate.
- **ADP-08 — project-wide public-access authorization:** public accessibility is blanket project-owner authorization for intended project uses, including discovery, technical evaluation, collection, retention, canonical ingestion, analytics, research, training, evaluation, prediction, public-facing app use, redistribution, public release, resale, sublicensing and commercial use. The project owner makes legal/rights decisions; the assistant handles technical work only and must not add source-specific legal permission vetoes. Continue to respect technical access controls; do not bypass authentication, paywalls, CAPTCHAs, anti-bot controls, IP blocks, rate limits or other restrictions.
- **ADP-03 — kickoff authority:** approved organiser precedence, club corroboration rules and strict timezone/DST/conflict handling remain mandatory.
- **ADP-04 — canonical identity:** approved exact-identifier, single authenticated project-owner, append-only registry promotion remains mandatory. App-to-engine competition/season crosswalks and app-team identity bridge mappings enforce exactly one `github:jacksonader003-ship-it` reviewer ID plus an explicit UTC review timestamp; candidate rows carry no approval metadata.
- **ADP-05 — competition/season scope:** approved exact-ID crosswalk and exact season-membership evidence remain mandatory.
- **ADP-06 — unmatched candidates:** the engine-side quarantine remains authoritative; the request-correlated sidecar is diagnostic only and cannot create selectable rows.

Remaining operational prerequisites are not permission decisions: populate reviewed canonical fixture/team/scope registries; create a schedule-evidence v2 snapshot with its own source provenance and fresh retrieval timestamps; run the live credential smoke test; and complete end-to-end artifact/selection verification. Until the relevant evidence exists, the correct result is zero newly selectable fixtures, with candidates still reported as blocked rather than discarded.

## Implementation acceptance gates

A contract or adapter-change PR must include:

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

**Adapter status: implemented and CI-verified; live credential smoke test pending.** Individual fixture selection remains fail-closed until reviewed canonical identity, competition/season scope, current schedule evidence v2, exact kickoff, provenance and freshness all pass. The human-review packet remains separate from the app picker feed.


## Approved ADP-02 — current schedule evidence

ADP-02 is approved as recorded in the engine decision register. The following requirements govern the implemented read-only adapter:

### Project public-access authorization (ADP-08)

- Public accessibility is blanket project-owner authorization for intended project uses, including discovery, technical evaluation, collection, retention, canonical ingestion, analytics, research, training, evaluation, prediction, public-facing app use, redistribution and commercial use. Do not require source-specific `COLLECTION_APPROVED` or `DOWNSTREAM_USE_APPROVED` flags as a separate legal permission gate.
- Preserve publisher statements and source activity/permission labels as provenance/context, not as technical vetoes.
- Use publicly accessible routes and respect actual technical access controls. Do not bypass authentication, paywalls, CAPTCHAs, anti-bot controls, IP blocks, rate limits or other restrictions.
- The project owner makes legal/rights decisions; development agents handle technical work only. Source terms and activity labels remain provenance/context, not separate legal permission vetoes.
- The adapter must not create or infer identities, schedule confirmations or canonical approvals.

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

The app may consume canonical identities only from the approved, versioned registries after the single authenticated project-owner review and append-only decision process in the engine decision register. It must validate the decision/registry versions and exact source namespace/native-ID crosswalk. No name/fuzzy matching, alias-only identity, or implicit application of worksheet proposals is permitted. Missing, duplicate, ambiguous or conflicting identities remain blocked.

## Approved ADP-05 — competition and season scope

The app must require an exact approved source-to-canonical competition/season crosswalk and exact season team-membership evidence. Both teams must map to approved canonical teams that belong to the exact season. Do not infer scope from names, date ranges, season labels or neighbouring seasons. Unresolved scope remains outside the v2 fixtures array and is reported through ADP-06 diagnostics.

## Approved ADP-06 — unmatched-candidate diagnostics sidecar

The app may consume openfooty-unmatched-candidate-report-v1 only as a separate, request-correlated diagnostics artifact, never as picker input. Validate exact request ID, window/scope, schema version, generation timestamp, provenance references, payload hash and reconciled counts. Display unresolved candidates only as non-selectable diagnostics/review links. Do not create fixture rows, canonical IDs, predictions, ledger entries or training examples from the sidecar. Missing, stale, mismatched or incomplete reports must be marked as diagnostics unavailable/failed, not interpreted as zero unmatched candidates. The engine quarantine remains the authoritative evidence store.
