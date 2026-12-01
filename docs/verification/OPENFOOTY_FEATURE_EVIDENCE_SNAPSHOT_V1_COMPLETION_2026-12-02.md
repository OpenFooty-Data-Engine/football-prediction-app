# OpenFooty feature evidence snapshot — P8 technical completion review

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

## Current contract coverage

The currently published v1/v2 response carries history, match statistics, availability observations and v2 home/away evidence. The standalone optional contracts are supported by the snapshot adapter but are not currently supplied through the selected-fixture response wrapper:

| Optional contract | Current snapshot status |
|---|---|
| Strength of schedule | `NOT_SUPPLIED` unless explicitly attached |
| Standings reconstruction | `NOT_SUPPLIED` unless explicitly attached |
| Official standings comparison | `NOT_SUPPLIED` unless explicitly attached |
| Table ranking | `NOT_SUPPLIED` unless explicitly attached |

This is intentionally a blocker, not a reason to substitute local provider data or infer missing values. The engine-to-app contract bundle remains a future coordination requirement.

## Readiness and safety

- The selected fixture ID must exactly match the validated response fixture ID.
- The request ID must match the expected preflight request.
- Unsupported or incomplete responses produce no model profiles or feature snapshot.
- The source-native history arrays are not mutated.
- Source provenance and raw statistics/availability values are retained in the model-profile evidence.
- Optional contract absence or invalidity forces standard readiness false.
- The OpenFooty prediction gate remains before `predict_match`.
- No direct provider fallback is introduced for an OpenFooty-selected fixture.
- No prediction is executed and no prediction ledger record is written.

## Validation

Merged app main commit: `2fe0f8b394f5fdb8ac04dc3da33467f7aef60c4d`.

- Python tests: **1,391 passed**.
- Deployment verification: **105 checks passed**.
- PR #690 checks passed before merge.
- The feature snapshot unit tests cover v1/v2 identity mapping, UTC kickoff mapping, statistics/provenance retention, missing and invalid optional contracts, fixture mismatch, blocked responses, deterministic hashing and non-mutation.
- Static app integration tests verify that snapshot creation and archival occur before the OpenFooty prediction gate, and that incomplete snapshots force readiness false.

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
