# Phase C — Layer 2 consumer inventory (2026-12-02)

## Scope and method

This is a static source/call-site inventory prepared for Phase C. It distinguishes direct Layer 2 profile builders, app orchestration, downstream prediction/readiness consumers, and adjacent diagnostics. It is not a runtime trace, database parity result, or proof that every indirect/dynamic call path has been enumerated.

The audit in `layer2_real_history_parity_audit.py` currently compares only:
- `sportmonks_layer2.collect_repository_team_profiles`
- `provider_neutral_profiles.build_repository_team_profiles`

It does **not** yet compare all the consumers below.

## Identified consumers and boundaries

| Area | Identified module / call site | Relationship to Layer 2 | Phase C coverage |
|---|---|---|---|
| Sportmonks current-season profile | `app.py` → `sportmonks_layer2.collect_sportmonks_team_profile` | Builds the existing profile from provider-native fixtures, standings and enrichment | Not included in repository parity comparison |
| API-Football profile | `app.py` → `data_layer2.collect_team_profile` (via cached `get_profile`) | Separate provider-native Layer 2 profile path | Not included |
| CockroachDB repository profiles | `app.py` → `sportmonks_layer2.collect_repository_team_profiles` | Builds multiple team profiles from one shared canonical repository season snapshot | Included as one side of the current parity audit |
| Provider-neutral profile builder | `provider_neutral_profiles.build_repository_team_profiles` / `build_provider_neutral_team_profile` | Builds profiles from canonical team, fixture and statistic rows | Included as the other side of the current parity audit; standalone builder also used by offline readiness audits |
| Prediction feature capture | `app.py` → `engine.build_prediction_feature_snapshot` | Captures values passed from selected home/away profiles into the model feature record | Not compared to source history in current audit |
| Prediction readiness | `app.py` → `prediction_readiness.build_prediction_readiness`, `engine.build_prediction_component_readiness`, standard/OpenFooty gates | Validates profile completeness and prediction action eligibility | Not included in current profile-builder parity comparison |
| OpenFooty selected-fixture evidence | `app.py` → `openfooty_evidence_snapshot.build_openfooty_evidence_snapshot`; feature adapter and v1/v2 evidence modules | Separate engine-contract evidence path; feeds readiness and feature snapshot, with fail-closed blockers | Separate contract validation; not part of this DB season parity audit |
| Repository history diagnostics | `app.py` imports `get_repository_team_history`, `diagnose_repository_fixture_history`, `audit_all_repository_team_histories` | Historical repository coverage/quality diagnostics | Not included in profile parity totals |
| Repository statistics diagnostics | `app.py` imports `audit_repository_fixture_statistics`, `diagnose_fixture_statistics_coverage` | Statistics coverage and relational-integrity diagnostics | Not included in profile parity totals |
| Competition/season readiness | `competition_readiness_live_audit.py` uses `build_provider_neutral_team_profile` | Offline canonical-profile readiness evaluation | Not included in the current all-season profile comparison |

## Truncation finding and correction

Two runtime profile-loading helpers previously requested `fixture_limit=2000`:
- `sportmonks_layer2.load_repository_season_snapshot`
- `provider_neutral_profiles.load_repository_team_profiles`

That cap could silently make runtime profile histories incomplete for a season with more than 2,000 fixtures. Both helpers now request `fixture_limit=None`. The interactive/default repository API limit remains bounded for callers that do not explicitly request an unbounded snapshot; this change removes the cap from these Layer 2 full-season profile paths and from the Phase C audit path.

Statistics are still fetched in batches of 500 fixture IDs. Batching limits SQL parameter count, not the number of fixtures or statistics returned.


## Downstream feature-snapshot finding (2026-12-02)

The feature snapshot in `engine.build_prediction_feature_snapshot` preserves up to ten supplied history rows, raw kickoff values, fixture IDs, selected identity fields, numeric observation status and explicit source provenance references. It does not fetch or repair observations. The original identity status was only a presence check (fixture ID plus any non-empty kickoff); that was insufficient to distinguish a timezone-aware kickoff from a naive local timestamp.

Phase C now adds explicit kickoff evidence fields to each history-row identity and the selected target fixture:
- `kickoff_timezone_status`: `verified_aware`, `verified_epoch`, `timezone_unverified`, `invalid`, or `missing`.
- `verification_status`: `verified` only when a fixture ID is present and the kickoff is timezone-aware or supplied as an explicit positive epoch timestamp; otherwise `unverified`.
- Existing `identity_status` remains a structural presence check for compatibility. It must not be interpreted as timezone or schedule verification.

Regression tests cover naive history timestamps, aware history timestamps, naive target-fixture timestamps, and explicit epoch target timestamps. Boolean epoch values are rejected. These fields are diagnostic evidence only; this does not approve fixture identity, make a prediction-ready decision, or change prediction inputs/model weights.

## Runtime history timestamp enforcement (2026-12-02)

The follow-up consumer review found two additional runtime paths that still interpreted timezone-naive history kickoffs as UTC:

- `provider_neutral_profiles._utc_datetime` now rejects naive strings and naive `datetime` objects. Such fixtures are excluded from profile history and counted under `excluded_invalid_kickoff`; they also cannot contribute to standings-derived opponent strength.
- `sportmonks_layer2._kickoff_timestamp` now accepts an explicit positive finite epoch or a timezone-aware ISO-8601 kickoff. It rejects booleans/invalid epochs and timezone-naive ISO values when no explicit epoch is supplied. The same parser is used by Sportmonks history and fixture-selection paths.

Regression coverage now checks naive and aware canonical timestamps, explicit Sportmonks epochs, timezone-aware Sportmonks ISO timestamps, and rejection of naive Sportmonks ISO timestamps. Test fixture helpers now use explicit UTC offsets rather than relying on implicit UTC interpretation.

These changes are limited to app-side interpretation. They do not alter source records, assign a timezone, reconcile provider conflicts, approve fixture identity, or modify the engine repository.

## Downstream model-input and action-gate checks (2026-12-02)

The downstream review found three additional integrity risks and added fail-closed handling:

- `engine._validate_team` now requires goals-for and goals-against to be finite, non-negative whole-number scores. Fractional goals and booleans cannot enter model calculations as scores.
- `engine._snapshot_number` no longer coerces booleans to numeric feature observations. The feature snapshot records them as invalid and retains the raw value.
- `prediction_readiness._team_readiness` derives history depth from the actual supplied `matches` rows. A stale `data_quality.matches_returned` count cannot overstate the available history; the report exposes whether the reported and actual counts agree.
- `standard_prediction_gate` now preserves provider namespaces when comparing selected and prediction fixture IDs. A provider-a ID cannot match a provider-b ID merely because the suffix is the same. The Sportmonks-native prefixed/unprefixed alias is accepted only when the prefix explicitly matches the declared provider.
- The parity comparator no longer treats boolean flags as numeric statistics (for example, `True` is not equivalent to the numeric value `1`); invalid boolean observations are not counted as matched numeric evidence.

Regression tests cover fractional/boolean goals, boolean feature observations, stale history-count metadata, and cross-provider fixture-ID namespace collisions. Existing OpenFooty v1/v2 contract tests continue to require validated response identity, timestamp format, provenance and freshness; v1/v2 evidence snapshots remain non-executable and do not supply approved model component scores.

## Remaining downstream verification

- Extend runtime integration coverage across all dynamic/indirect Layer 2 call paths; current inventory is static and does not claim exhaustive runtime tracing.
- Compare the provider-native `collect_sportmonks_team_profile` and API-Football `collect_team_profile` paths against the canonical repository profile contract where equivalent source evidence exists; report provider-specific fields separately.
- Execute the DB-backed multi-season audit once the manually dispatched workflow is run with the configured GitHub secret and CockroachDB root certificate.

## Required next coverage

1. Add explicit per-path tests for the two full-season runtime loaders, including a season larger than 2,000 fixtures.
2. Compare the provider-native `collect_sportmonks_team_profile` and API-Football `collect_team_profile` paths against the canonical repository profile contract where equivalent source evidence exists; report provider-specific fields separately rather than forcing equality.
3. Continue OpenFooty v1/v2 contract verification separately. Its source identities and fixture-bound evidence contracts must not be conflated with provider-native repository profile parity; approved component scores remain absent, so prediction stays blocked.
4. Keep repository history/statistics diagnostics as separate coverage/integrity checks; do not count their outputs as profile parity.
5. Record any uninspected dynamic/imported call paths as unknown until verified.

## Safety and interpretation

- This document records technical call-site scope only; it approves no competition, season, team, fixture or provider identity.
- The audit and loaders remain read-only.
- No missing values are imputed, no provider fallback is introduced, and no conflicting evidence is averaged.
- No prediction, training, ledger write, model-weight change or production cutover is authorized by this inventory.
- Fixture scope is unbounded where full-season profile or audit loading is requested. There is no daily fixture limit.


## Provider-native profile comparison findings (2026-12-02)

A static comparison of the API-Football, Sportmonks and canonical profile builders identified provider-specific eligibility and statistic-evidence differences. These paths must not be described as equivalent merely because they share the Layer 2 profile shape.

### API-Football history window

`data_layer2.collect_team_profile` previously requested the provider's latest ten raw fixtures and only then filtered non-final outcomes, missing scores and invalid/naive kickoffs. Invalid rows in that raw window could therefore leave fewer than ten eligible historical matches even when earlier valid fixtures were available.

The collector now requests the provider-supported maximum candidate window of 20, validates and sorts eligible completed matches first, selects the latest ten eligible matches, and requests statistics only for those selected fixtures. It reports the candidate-window size, whether the window was exhausted, and any remaining history shortfall. The provider API's 20-record maximum remains a provider boundary; it is not represented as complete history when ten eligible matches cannot be found.

### API-Football statistic conflicts and provenance

The previous API-Football statistic dictionary comprehension silently allowed later duplicate statistic names to overwrite earlier values. It now retains source-native statistic provenance and excludes a statistic name entirely when duplicate observations conflict. The profile reports conflict and provenance-observation counts. This is deliberately conservative: it does not average, impute, or claim cross-provider unit normalization.

### Sportmonks missing-season evidence

`sportmonks_layer2.collect_sportmonks_team_profile` records fixtures without an explicit `season_id` separately in `fixtures_missing_season_id` while allowing them into the season-scoped input's eligible set. The canonical builder rejects a fixture whose explicit season ID does not match the requested canonical season, including a missing ID. Consequently, missing-season Sportmonks records must remain separately identified and must not be counted as confirmed same-season matches in a cross-provider identity/parity claim.

### OpenFooty prediction boundary

The OpenFooty v1/v2 adapters preserve evidence and identity, but do not supply the approved seven-component model score vector. The standard prediction gate therefore remains blocked for OpenFooty-backed prediction actions; no scores are derived in the adapter, and no prediction or ledger write is enabled by evidence snapshot creation.

### Verification status

- API-Football candidate-window regression test and statistic-conflict/provenance regression test added.
- CI run [46872089507](https://github.com/OpenFooty-Data-Engine/football-prediction-app/actions/runs/46872089507) passed for the candidate-window change.
- CI run [46872365408](https://github.com/OpenFooty-Data-Engine/football-prediction-app/actions/runs/46872365408) passed for the combined candidate-window and statistic-conflict changes.
- These are code-level tests and static comparisons, not a live API-Football-vs-Sportmonks-vs-canonical database parity result.


## App orchestration source-selection trace (2026-12-02)

A targeted static trace through `app.py` confirms the following source-selection paths:

- In Sportmonks mode, the app first loads a season snapshot from CockroachDB and builds the two selected team profiles through `collect_repository_team_profiles`.
- If a repository profile lacks tactical evidence, the app may build a separate live Sportmonks profile to recover TVD evidence only. It records `tactical_evidence_source=live_sportmonks_fixture_statistics_fallback`.
- If the central repository load fails, a selected profile is missing, or a repository profile has fewer than five verified completed matches, the current app path builds a complete live Sportmonks profile instead. The archived `repository_profile_report` records `source=live_sportmonks_fallback` and `fallback_used=true` with the reason. This is an explicit, reportable fallback, not a silent one.
- Outside Sportmonks mode, the app uses the API-Football `get_profile` / `data_layer2.collect_team_profile` path.
- OpenFooty evidence is evaluated separately; its standard prediction action remains blocked unless its contract and model-score requirements are satisfied.

This trace matters for architecture claims: the central repository is the preferred history source in Sportmonks mode, but the current app is not strictly repository-only when that source fails or is too shallow. The live fallback is visible in the source report, but its history must not be labelled canonical CockroachDB evidence. The separate TVD-only enrichment must also retain its own source label. No fallback is hidden or represented as a successful canonical repository read.

This is a targeted source-code trace of the main prediction flow, not a complete runtime trace of every UI branch, cache, exception path or indirect import. Further dynamic/integration verification remains open.


## Engine ↔ App contract-schema synchronization (2026-12-02)

A direct cross-repository comparison found schema drift in two shared v1 contracts. The App's v1 prediction-response schema did not include the Engine's additive `diagnostics.source_snapshot` property, and the App's feature-bundle schema did not require the Engine's `cross_source_fixture_identity_registry` envelope. The App's runtime validators already enforce source-snapshot provenance and validate an embedded cross-source registry when present, but the schema copies were not exact.

The App's two schema files have now been synchronized byte-for-byte from Engine `main`. Current SHA-1 blob identities match across both repositories:

| Shared contract schema | Engine/App blob SHA | Result |
|---|---|---|
| `prediction-data-response.v1.schema.json` | `a3b6be818190d240705ba7550d4c25d3c0d2f237` | Identical |
| `prediction-data-response.v2.schema.json` | `e09fbc55759134a24ba91c3d7bdbd7607f881289` | Identical |
| `prediction-feature-bundle.v1.schema.json` | `1beb7b9673ddbb070fcb024ab477ce51a6edb3c6` | Identical |
| `home-away-performance-evidence.v1.schema.json` | `20685c8e40f21a99653e6344c405b1b5248069d7` | Identical |
| `home-away-performance-evidence.v2.schema.json` | `048bb43780bb8fb96ffad7dbb5ca41140a49959e` | Identical |

The v2 response and both home/away evidence schemas were already identical. The two v1 schema drifts are corrected in this PR branch. App v1 and v2 semantic validators remain separate: v2 requires exact request correlation, canonical fixture/schedule evidence, source freshness, unique chronological history and version-aware home/away evidence validation. The OpenFooty prediction action remains blocked because neither response contract supplies the App's approved seven-component model-score vector.

Verification: CI run [46873401183](https://github.com/OpenFooty-Data-Engine/football-prediction-app/actions/runs/46873401183) passed after schema synchronization. This verifies App tests and import/entrypoint smoke checks; it is not a live Engine-to-App workflow-artifact integration run.
