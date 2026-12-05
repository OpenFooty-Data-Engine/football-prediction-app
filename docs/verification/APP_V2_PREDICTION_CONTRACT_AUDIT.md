# App v2 Prediction Contract Audit

**Audit date:** 2026-12-05  
**Scope:** App v2 consumer, seven model-profile score fields, Engine v2 producer and the strict prediction-action gate.  
**Decision:** BLOCKED — the seven fields are defined in the app, but the Engine does not emit approved values for them.

## Executive summary

The seven model score fields are already defined by the app. They are not part of the Engine v2 fixture/data response contract. Both app adapters deliberately map the fields to null because the Engine has not supplied approved component-score evidence. The app's strict prediction gate blocks the OpenFooty v2 action and explicitly refuses to derive scores in the bridge.

The correct gap is therefore not a missing field definition in the app. It is the missing Engine-side approved component-score output and the missing versioned contract section that would carry those values and their evidence. The existing Engine v2 fixture/data contract is versioned, but it defines fixture identity, provenance and separate readiness states; it does not define the seven model scores.

## 1. Exact seven-field consumer contract

The app defines these seven fields:

1. `home_rating`
2. `away_rating`
3. `player_availability`
4. `playing_style`
5. `defensive_structure`
6. `attacking_approach`
7. `tactical_compatibility`

Source evidence:

- `openfooty_feature_adapter.py`, `MODEL_SCORE_FIELDS` (lines 17–25), defines the tuple. Its `_model_profile` function (lines 72–75) assigns `None` to every field and explains that v1 supplies evidence, not approved component scores.
- `openfooty_v2_compatibility.py`, `MODEL_SCORE_FIELDS` (lines 14–17), defines the same seven fields. Its `_profile` function (lines 59–60) assigns `None`; its response includes `model_score_fields_unavailable_from_v2` (line 126).

These are app model-profile fields. They are not fields in the Engine v2 fixture response schema.

## 2. Engine v2 producer and contract

- `docs/verification/PREDICTION_DATA_RESPONSE_CONTRACT_V2_2026-11-29.md` is the existing versioned fixture/data response contract. It separates source and canonical identity, fixture selection readiness and model readiness. It does not define the seven model score fields.
- `src/openfooty/prediction_contract_v2.py` validates the Engine response shape and readiness semantics; it contains none of the seven score field names.
- `src/openfooty/prediction_response_v2.py`, `_base_response` (lines 160–167), initializes `model_readiness.status` as `blocked`, `approved_evidence_ref` as null, and `prediction_action_ready` as false. The initial response has null team profiles and home/away evidence. Later producer logic may populate history profiles and descriptive home/away evidence when prerequisites pass, but the producer contains none of the seven score field names and does not emit the seven-field score vector.
- `docs/verification/PREDICTION_RESPONSE_V2_PRODUCER_A3_5A_2026-11-29.md` states that approved model-component evidence is not provided, so `prediction_action_ready` remains false and model readiness remains blocked. It also says home/away evidence is descriptive evidence, not a home/away model score.

## 3. App prediction-action gate

- `openfooty_prediction_gate.py` checks that `prediction_action_ready` is true (line 69). Its v2 branch adds `openfooty_v2_model_component_scores_not_supplied` (lines 74–77) and explicitly says not to derive scores in the bridge.
- The v1 branch separately adds `approved_model_component_scores_not_supplied_by_openfooty_v1` (line 188). This is a fail-closed consumer gate, not a score-generation implementation.
- `tests/test_openfooty_feature_adapter.py`, `test_unknown_availability_and_missing_scores_remain_missing` (line 53 onward), verifies missing score fields remain null.
- `tests/test_openfooty_prediction_gate.py`, `test_matching_fixture_still_blocks_until_approved_scores_exist` (line 88 onward), verifies a matching fixture remains blocked without approved scores. This test exercises the v1 response path; the v2 hard blocker is also explicit in the gate implementation.

## 4. Supporting Engine evidence is not an approved score vector

- `src/openfooty/model_feature_record.py` assembles temporal, strength-of-schedule, tactical and availability feature evidence. Its module docstring says “without scoring or predicting”. The builder adds `WEIGHTED_SCORING_NOT_IMPLEMENTED` and `PREDICTION_AND_TRAINING_USE_DISABLED`, and returns `prediction_ready=false`, `prediction_score=null`, and `weights_applied=false`.
- `src/openfooty/layer8_prematch_availability.py` retains availability observations but marks `player_impact_score_validated=false` and feature activation false. Layer 8 remains observations-only/partial; unknown availability is not a fit declaration.
- `data/verification/tactical_compatibility_validation_2026-11-27.json` records `NOT_VALIDATED_FOR_PRODUCTION_NO_SCORE_GENERATED`, `compatibility_score_generated=false`, and `tactical_compatibility_component_activated=false`. Its retained validation is limited to one competition/source, has unresolved upstream lineage, and does not establish production value.
- Layer 7 metric semantic equivalence and upstream independence remain unresolved; no metric family is approved for model use. Tactical raw observations are not approved component scores.
- Identity, schedule, history, and Layer 6–8 readiness have their own blockers. They are not all caused by the missing score vector; each must pass independently.

## 5. Field-level conclusion

| App field | Defined in app | Present in Engine v2 response contract | Approved Engine score emitted |
|---|---:|---:|---:|
| `home_rating` | Yes | No | No |
| `away_rating` | Yes | No | No |
| `player_availability` | Yes | No | No |
| `playing_style` | Yes | No | No |
| `defensive_structure` | Yes | No | No |
| `attacking_approach` | Yes | No | No |
| `tactical_compatibility` | Yes | No | No |

Underlying observations and feature builders exist for some domains, but that does not establish complete, comparable, provenance-backed, approved score values.

## 6. Minimum safe next step

1. Extend the existing versioned Engine response contract with a clearly separate model-component evidence object, or define a separately versioned model-component contract. Do not confuse it with fixture identity/readiness.
2. Define the exact seven fields, score ranges/units, algorithm version, exact fixture/team/season identity, field-level evidence references, retrieval/as-of timestamps, and approval status.
3. Implement Engine-side scoring only after the required history, statistics, opponent-strength, availability-impact and tactical evidence gates are complete and approved.
4. Add positive and negative Engine producer/schema and app adapter/gate tests. Positive tests must use evidence-complete real fixture inputs; missing, stale, conflicting or unapproved inputs must remain blocked.
5. Preserve the existing weights, tactical split, ten-match window and 60/40 recency weighting. Do not impute, redistribute missing weights, or enable training/prediction on partial data.

## Conclusion

The app's seven score fields are defined, but the Engine does not currently compute or emit approved values for them. The fixture/data contract exists and is versioned; its model-component score section is missing. The correct state remains BLOCKED until the Engine produces approved component evidence and the independent identity, schedule, history and Layer 6–8 gates pass. No weights, TVD, identity approvals, predictions, ledger entries or training runs were changed by this audit.
