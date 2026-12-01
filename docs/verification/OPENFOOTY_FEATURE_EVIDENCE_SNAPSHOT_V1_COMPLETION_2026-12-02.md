# OpenFooty feature evidence snapshot — P8 and P10 technical integration review

## Decision

**P8 — App feature adapter and standard readiness: TECHNICAL INTEGRATION COMPLETE for the currently published v1/v2 OpenFooty contracts.**

The selected-fixture path now creates and archives a deterministic, read-only evidence snapshot before the standard prediction gate. The prediction gate remains fail-closed. This is not model activation and does not make the app prediction-ready.

## Existing work reused

The implementation reuses, rather than duplicates:

- `openfooty_contract.py` and `openfooty_v2_contract.py` for versioned response validation.
- `openfooty_feature_adapter.py` and `openfooty_v2_compatibility.py` for the existing v1/v2 model-profile mapping.
- `openfooty_home_away_evidence.py`, `openfooty_strength_of_schedule.py`, `openfooty_standings_evidence.py`, `openfooty_official_standings_comparison.py` and `openfooty_table_ranking.py` for existing read-only evidence consumers.
- `engine.build_prediction_feature_snapshot` for the existing model feature-snapshot shape.
- `engine.build_prediction_component_readiness` and `openfooty_prediction_gate.py` for strict readiness and prediction blocking.

## Changes merged in PR #690

1. V1 and v2 model-history views now expose the existing model schema aliases `fixture_id` and `kickoff_at`. The source-native history arrays remain unchanged, preserving original source IDs, UTC timestamps and chronology.
2. Added `openfooty_evidence_snapshot.py` to build `openfooty-model-evidence-snapshot-v1`.
3. Added a strict JSON Schema for the snapshot.
4. The snapshot preserves:
   - validated fixture context and request correlation;
   - model-shaped home/away profiles and source history order;
   - statistics, availability evidence, source provenance and freshness fields;
   - v2 home/away evidence;
   - explicit statistics coverage and availability missingness;
   - optional strength-of-schedule, standings-reconstruction, official-standings-comparison and table-ranking contract status;
   - a deterministic SHA-256 fingerprint.
5. Optional contracts are validated with existing consumers when supplied. Missing contracts are marked `NOT_SUPPLIED`; invalid contracts are marked `INVALID`. Neither is silently replaced.
6. The OpenFooty selected-fixture path now builds and archives the snapshot before the prediction gate. A missing, invalid or incomplete snapshot forces readiness false.
7. All model component scores, including all four tactical subcomponents for both teams, remain null in the evidence snapshot. The snapshot explicitly records that prediction execution, prediction writes, ledger writes, missing-data imputation and weight redistribution are false.

## P11 source-native SoS fixture identity correction — merged PR #696

The P10 bundle consumer originally had no separate source-native fixture identity fields. The SoS producer uses a source-native `target_fixture.fixture_id`, while the selected-fixture v2 response uses a canonical fixture UUID. These are not interchangeable.

The app bundle now carries both `source_id` and `source_fixture_id` alongside the canonical fixture identity. It validates the source fields against the v2 response's `source_identity` and the adapted selected-fixture context. The engine independently checks source namespace/source fixture ID, canonical home/away team IDs, source competition/season IDs and exact UTC kickoff.

- Engine PR #1106: 1,663 tests + 87 subtests passed; Ruff passed.
- App PR #696: 1,399 tests passed.
- No source fallback, natural collection, canonical ID promotion, prediction or ledger write.

This corrects the transport identity bridge only. It does not make SoS feature-eligible: the existing retained SoS build reports zero approved exact-scoped source links and zero emitted features. The competition-season scope catalogue also has no approved app-to-engine crosswalk.

## P10 companion feature-contract bundle — merged PR #694

The engine now publishes a separate `openfooty-prediction-feature-bundle-v1` artifact alongside the unchanged v1/v2 response files (engine PR #1104). The app consumes it through the selected-fixture workflow (app PR #694).

Before any optional payload is exposed, the app validates:
- the bundle JSON Schema and version;
- exact request correlation with the v2 response;
- exact canonical fixture, competition, season, home/away team and timezone-aware UTC kickoff binding;
- the envelope SHA-256 and each supplied contract payload SHA-256;
- status/payload consistency, including rejecting a `VALIDATED` entry without a bound payload.

The app then reuses its existing strength-of-schedule, standings, official-comparison and table-ranking validators. It does not duplicate their calculations. The validated bundle is embedded in the evidence snapshot before the standard prediction gate. Missing, invalid, mismatched, scope-unverified or non-feature-eligible contracts force readiness false.

## Current contract coverage

The currently published v1/v2 response carries history, match statistics, availability observations and v2 home/away evidence. The companion v1 feature-contract bundle now provides explicit fixture-bound slots for the standalone contracts. The engine's `data/prediction_feature_contracts/<canonical_fixture_id>/` directory currently contains only the input-format README and no fixture-scoped payload wrappers, so the four entries remain:

| Optional contract | Current bundle status |
|---|---|
| Strength of schedule | `NOT_SUPPLIED` |
| Standings reconstruction | `NOT_SUPPLIED` |
| Official standings comparison | `NOT_SUPPLIED` |
| Table ranking | `NOT_SUPPLIED` |

This is intentionally a blocker, not a reason to substitute local provider data or infer missing values. When wrappers are eventually supplied, the engine marks standings-family contracts `SCOPE_UNVERIFIED` until their competition/season display labels are independently resolved to canonical IDs. The app preserves this as a blocker. A successfully transported bundle is not equivalent to evidence coverage or model-feature eligibility.

## Readiness and safety

- The selected fixture ID must exactly match the validated response fixture ID.
- The request ID must match the expected preflight request.
- Unsupported or incomplete responses produce no model profiles or feature snapshot.
- The source-native history arrays are not mutated.
- Source provenance and raw statistics/availability values are retained in the model-profile evidence.
- Optional contract absence, invalidity, mismatch, unverified scope or non-feature-eligible status forces standard readiness false.
- The OpenFooty prediction gate remains before `predict_match`.
- No direct provider fallback is introduced for an OpenFooty-selected fixture.
- No prediction is executed and no prediction ledger record is written.

## Validation

- App PR #694: **1,397 Python tests passed** before merge; post-merge app main after payload-hash/status-coherence hardening: **1,399 tests passed**.
- App deployment verification on merged main commit `fcab0b485adb93e3f755dbec9d8fd0595dc8b383`: **105 checks passed**.
- Engine PR #1104: **1,662 tests and 87 subtests passed; Ruff passed**.
- Follow-up app payload-hash/status-coherence hardening: **1,399 main-branch tests passed**.
- No natural collection, provider request, prediction or ledger write was initiated by P10.

## Remaining blockers — prediction is still disabled

- Standalone strength-of-schedule, standings reconstruction, official standings comparison and table-ranking contracts are not currently supplied by the engine selected-fixture response.
- The v2 response does not provide approved component scores; all score fields remain null.
- Layer 7 and Layer 8 evidence coverage and feature readiness remain partial.
- Tactical compatibility remains unvalidated.
- No prospective calibration or evaluation evidence authorizes model activation.

## Model guardrails

- Existing model weights remain unchanged.
- The ten-match history window and 60% latest-five / 40% previous-five weighting remain unchanged.
- TVD and all earlier model layers remain unchanged.
- No partial standard prediction is allowed.
- No prediction, training or ledger write was performed by this integration.
