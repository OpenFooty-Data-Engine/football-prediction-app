# OpenFooty App–Engine Gated Prediction Handoff
## Contract proposal v0.1 — draft for owner and audit review

**Status:** Design-only proposal. Not an implementation contract and not authorization for production changes.

**Date:** 5 December 2026  
**Scope:** Define the minimum safe handoff from the App's read-only OpenFooty v2 fixture picker into a future gated prediction, ledger, result-verification and learning path.

## 1. Executive summary

The current App and Engine already contain substantial read-only fixture evidence and readiness machinery. The missing work is not to invent a second fixture-readiness system. It is to connect the existing evidence through a versioned App–Engine handoff, supply approved model-component evidence, preserve canonical and provider-native identities independently, and prove the downstream ledger/result/learning path.

The current App deliberately renders the OpenFooty picker and then stops execution before the legacy provider-specific prediction path. This is fail-closed behavior, not a reason to remove the stop and fall through to legacy code.

No code, database, provider, prediction, training, model-weight or TVD changes are proposed in this document.

## 2. Verified current behavior

### 2.1 App

At the current App main entry point, `app.py`:
- Lines 157–161 enable `openfooty_main_picker_mode` and call `render_openfooty_picker(st)`.
- Lines 163–169 display the read-only-mode message and call `st.stop()`.
- The later legacy provider-specific prediction and ledger path is therefore unreachable while this main-picker mode is active.

In `openfooty_picker_ui.py::render_openfooty_picker`, the current picker:
- searches the Engine fixture catalogue and lets the user select a candidate;
- requests and retains correlated v2 data;
- checks the App team-identity bridge;
- adapts descriptive home/away evidence;
- invokes `assess_openfooty_prediction_action`;
- explicitly tells the user it does not populate model inputs, invoke another provider, create a prediction or write the ledger.

The v2 compatibility adapter deliberately does not derive missing component scores. The prediction gate remains fail-closed.

### 2.2 Engine v2

The current Engine `src/openfooty/prediction_response_v2.py` producer already emits:
- `contract_version`, `request_correlation_id`, `generated_at_utc`, `response_status`;
- `identity_namespace` with canonical namespace and registry/projection/assessment versions;
- `fixture.canonical_identity` with canonical fixture and home/away team IDs plus identity status;
- `fixture.source_identity` with source ID, source-native fixture ID and source record hash;
- source competition and season identifiers, lifecycle confirmation, schedule evidence, exact kickoff evidence, source provenance and freshness;
- `fixture_readiness.selection_ready`, blockers, `model_readiness`, and `prediction_action_ready`;
- team profiles and descriptive home/away evidence when the required reviewed identity and history are available;
- diagnostics for missing fields, invalid observations, conflicts, blockers and warnings.

The semantic validator in `src/openfooty/prediction_contract_v2.py` enforces cross-field readiness invariants, including reviewed canonical fixture/team identity, confirmed scheduled lifecycle, exact timezone-aware kickoff, source provenance, freshness and reviewed schedule evidence. It also validates team-history count/completeness, unique source fixture IDs and timezone-aware strictly ordered historical kickoffs.

**Important distinction:** the current v2 producer's base model state is blocked with `approved_model_component_evidence_missing`, `approved_evidence_ref: null`, and `prediction_action_ready: false`. The current feature-record module is explicitly non-scoring and non-predicting. It does not activate the existing model.

### 2.3 Seven model-component scores

The App adapter/gate expects seven approved component-score fields:
- `home_rating`
- `away_rating`
- `player_availability`
- `playing_style`
- `defensive_structure`
- `attacking_approach`
- `tactical_compatibility`

The current v2 response does not supply approved values and lineage for these seven fields. The App must not calculate replacements or infer scores from descriptive evidence.

## 3. Proposed versioned handoff envelope

Introduce a separate, additive App-consumer handoff envelope after the Engine v2 response has passed its existing validation. Do not silently reinterpret existing v2 fields.

Proposed identifier: `openfooty-app-prediction-handoff-v1`.

The envelope should contain the following logical sections. Exact JSON names and types must be finalized against the App and Engine audit reports before implementation.

| Section | Required contents | Purpose |
|---|---|---|
| `contract` | handoff version, Engine v2 contract version, request correlation ID, generated-at UTC | Correlation and compatibility |
| `fixture_identity` | Engine canonical fixture UUID; canonical home/away team UUIDs; separately reviewed canonical competition and season IDs; identity registry versions | Stable target identity |
| `source_identity` | explicit upstream provider name, provider-native fixture ID, source record hash, source URL, retrieval time, parser version, retained artifact/run reference | Provenance and result-source lookup |
| `schedule` | exact UTC kickoff, lifecycle/confirmation status, freshness, reviewed schedule-evidence reference | Prevent stale, ambiguous or timezone-naive fixtures |
| `history` | both teams' ten-match histories, match/stat provenance, completeness and history policy version | Reproducible pre-match features |
| `model_evidence` | all seven approved component values, score scale/semantics, model/scoring version, per-component source references and calculation lineage, approval reference | Prove the existing full model's inputs |
| `readiness` | independent fixture qualification, full-model readiness and prediction-action decisions, each with blockers and evidence refs | Avoid one overloaded readiness flag |
| `snapshot` | immutable pre-kickoff feature snapshot, schema version, capture timestamp and content hash | Ledger and later audit/learning |
| `decision` | explicit user selection/action reference and model invocation status | Trace why a prediction was run |

### Identity rules

1. The Engine canonical fixture UUID is not the provider-native fixture ID.
2. The Engine's current `source_identity.source_id` must not be assumed to be a provider name until its semantics are explicitly documented and validated.
3. Current v2 `competition_id` and `season_id` are taken from the retained source fixture. They must not be treated as reviewed canonical competition/season IDs without an explicit crosswalk.
4. Store canonical and source-native identifiers in separate fields. Never overwrite one with the other.
5. Preserve source provenance even when several providers corroborate a fixture.
6. Do not infer a timezone, canonical ID, competition/season mapping or team mapping.

## 4. Independent readiness stages

Keep these decisions independent and explicit:

1. **Discovery:** an approved future-fixture source has returned a candidate.
2. **Fixture qualification:** canonical identity, sides, competition/season mapping, schedule confirmation, exact kickoff and freshness pass.
3. **History qualification:** the full required ten-match evidence is present for both teams, with source provenance and the existing 60/40 recency split reproducible.
4. **Full-model readiness:** all required features and seven approved component scores are present with versioned calculation lineage.
5. **Prediction action:** the user explicitly selects the qualified fixture and the full-model gate authorizes invocation.
6. **Persistence:** the prediction and pre-kickoff snapshot are durably stored with canonical identity and source provenance.
7. **Result verification:** exactly one valid provider-native final result maps to the same canonical fixture.
8. **Learning eligibility:** the stored forecast has a valid pre-kickoff snapshot and verified result and passes existing learning filters.
9. **Production promotion:** existing sample, performance, human-approval and rollback safeguards pass.

A stale competition-wide report must remain visibly stale; it should block only the stages that depend on that report. Quarantine only the affected fixture or field when possible. Do not weaken canonical identity or provenance gates.

## 5. Ledger and result handoff

The ledger extension must preserve, at minimum:
- Engine canonical fixture UUID;
- canonical competition, season and home/away team IDs;
- explicit upstream source provider and provider-native fixture ID;
- source record hash and retained provenance references;
- timezone-aware target kickoff and prediction capture timestamp;
- pre-kickoff feature snapshot, schema version and hash;
- model/scoring version, component evidence reference, probabilities and readiness decision;
- result verification status, result provider, provider-native result ID, verification timestamp and full-time score evidence.

Do not use `fixture_provider = "sportmonks"` as a fallback for OpenFooty. Do not simply add `openfooty` to result-provider or learning allow-lists. The result resolver must understand the actual upstream provider-native identity and a reviewed crosswalk to the Engine canonical fixture.

The result matcher must verify the same home/away sides, competition, season, kickoff and terminal match status, and reject ambiguous or conflicting results. A provider-native result ID is not itself proof of canonical fixture identity.

## 6. Learning and governance boundary

A forecast may enter the eligible learning dataset only when:
- it was captured before the target kickoff;
- its feature snapshot is present, valid, versioned and reproducible;
- canonical fixture identity and source provenance remain intact;
- the final result is verified against the same canonical fixture;
- the verified-result timestamp is after the target kickoff;
- all existing provider, chronology, duplicate and governance filters pass.

Blocked, provisional, unverified or post-kickoff forecasts must remain excluded. Do not loosen learning thresholds or production promotion rules.

## 7. Required tests

### Positive path
Use one real, upcoming fixture and retain evidence at every stage. After kickoff and final-result verification, demonstrate the same canonical fixture UUID in the ledger, result crosswalk and eligible learning row. Do not use fabricated or synthetic fixture identities or results.

### Negative paths
- missing or conflicting canonical fixture/team identity;
- unreviewed competition/season crosswalk;
- provider-native ID confused with canonical fixture ID;
- timezone-naive or conflicting kickoff;
- stale or missing schedule evidence;
- fewer than ten verified historical matches;
- missing/invalid history statistics or provenance;
- any missing or unapproved model component score;
- stale readiness evidence;
- blocked prediction causes zero model invocation and zero ledger writes;
- OpenFooty fixture cannot silently default to Sportmonks;
- duplicate or ambiguous final-result matches;
- result sides, competition, season or kickoff do not match;
- result timestamp is before kickoff or final status is absent;
- missing or post-kickoff feature snapshot;
- provisional/unverified forecast excluded from learning and promotion.

## 8. Migration and compatibility risks

- Keep Engine v2 as the read-only upstream contract; add a separately versioned App handoff rather than silently changing v2 semantics.
- Preserve existing ledger rows and their original provider labels. Do not rewrite historical records to fit the new schema.
- New ledger fields should be additive and nullable for legacy rows; new OpenFooty writes must require the complete new identity/provenance envelope.
- Existing result and learning allow-lists must not be expanded until the resolver can prove canonical crosswalk behavior.
- Old App versions must continue to fail closed when they encounter unsupported handoff versions.
- Keep blocked-path tests proving no model invocation and no persistence when any required gate fails.

## 9. Implementation sequence after review

1. Reconcile the App and Engine audit reports and correct any source-line/version drift.
2. Finalize the versioned handoff schema and compatibility tests in both repositories.
3. Implement a read-only adapter that maps existing Engine v2 fields into the new envelope; do not enable prediction yet.
4. Add explicit model-evidence support only after the Engine has approved score values, semantics, lineage and tests.
5. Implement the explicit prediction action gate and prove blocked-path zero invocation/zero writes.
6. Extend ledger identity/provenance storage additively.
7. Implement provider-native result crosswalk and ambiguity tests.
8. Enable learning eligibility only after the same-fixture acceptance test passes.

Each step should be a small, separately tested PR. No App–Engine cutover should bypass the readiness gates.

## 10. Decisions still required

- Confirm the authoritative namespace and canonicality rules for competition and season IDs.
- Explicitly document how Engine `source_identity.source_id` maps to a provider name and how the native fixture ID is resolved for final-result lookup.
- Agree the exact schema for seven component scores, score scales, model version, calculation lineage and approval reference.
- Agree the ledger column/JSON schema and migration/backfill policy.
- Agree the result-provider crosswalk and the authority rule for conflicting provider results.
- Reconcile this proposal with the completed App and Engine audits before any implementation.

---

**Owner review requested:** confirm or amend this design. This document is a proposal only; it does not enable predictions, writes, training, provider collection, model changes or production promotion.
