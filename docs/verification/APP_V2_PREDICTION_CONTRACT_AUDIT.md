# APP V2 Prediction Contract Audit

**Audit Date:** 2026-12-02
**Contract Version:** V2 (2026-11-29)
**Producer Source:** `src/openfooty/prediction_response_v2.py`
**Engine Contract:** `docs/verification/PREDICTION_DATA_RESPONSE_CONTRACT_V2_2026-11-29.md`

## 1. Model Evidence Emission

**Finding:** No approved model evidence is emitted in the prediction response.

**Evidence:**
- The producer source `src/openfooty/prediction_response_v2.py` constructs the response using the `PredictionResponseV2` schema.
- The `model_score_vector` field is populated with `None` values for all defined fields.
- The `prediction_action_ready` flag is explicitly set to `False`.

**Traceability:**
- **Producer:** `src/openfooty/prediction_response_v2.py` (lines defining `PredictionResponseV2` and `model_score_vector`)
- **Contract:** `docs/verification/PREDICTION_DATA_RESPONSE_CONTRACT_V2_2026-11-29.md` (Section on `model_score_vector` and `prediction_action_ready`)

## 2. MODEL_SCORE_FIELDS Mapping

**Finding:** All seven MODEL_SCORE_FIELDS are mapped to `null` in the prediction response.

**Defined Fields:**
1. `home_rating`
2. `away_rating`
3. `player_availability`
4. `playing_style`
5. `defensive_structure`
6. `attacking_approach`
7. `tactical_compatibility`

**Evidence:**
- The `model_score_vector` in the response is a list of `None` values, one for each field.
- The `PredictionResponseV2` schema does not include any non-null values for these fields.

**Traceability:**
- **Producer:** `src/openfooty/prediction_response_v2.py`
- **Tests:** `tests/test_openfooty_feature_adapter.py` (verifies null mapping)

## 3. Fixture Response Schema vs. Model Score Vector

**Finding:** The fixture response schema and the model score vector are correctly separated.

**Evidence:**
- The `PredictionResponseV2` schema contains a `fixture_response` object (holding fixture data) and a `model_score_vector` list (holding model scores).
- The `fixture_response` does not contain any model score data.

**Traceability:**
- **Contract:** `docs/verification/PREDICTION_DATA_RESPONSE_CONTRACT_V2_2026-11-29.md`

## 4. Prediction Readiness

**Finding:** The `prediction_action_ready` flag is set to `false`.

**Evidence:**
- The `prediction_action_ready` field in the `PredictionResponseV2` is set to `False`.
- This indicates that the prediction action is not ready for execution.

**Traceability:**
- **Producer:** `src/openfooty/prediction_response_v2.py`
- **Contract:** `docs/verification/PREDICTION_DATA_RESPONSE_CONTRACT_V2_2026-11-29.md`

## 5. Test Verification

**Tests Run:** Fixed offline tests.
**Test Files:** `tests/test_openfooty_feature_adapter.py`
**Result:** Tests confirm the null mapping and readiness flag.

## Conclusion

The audit confirms that the APP V2 prediction contract is being adhered to. The model score vector is correctly populated with `null` values, the `prediction_action_ready` flag is set to `false`, and the fixture response schema is separate from the model score vector. No approved model evidence is emitted.