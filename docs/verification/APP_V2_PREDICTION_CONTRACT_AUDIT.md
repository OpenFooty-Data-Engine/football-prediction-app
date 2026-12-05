# APP v2 Prediction Contract Audit

## Executive Summary
The audit confirms that the seven `MODEL_SCORE_FIELDS` are **not** defined by the Engine v2 fixture contract. They are defined in the app's `openfooty_feature_adapter.py` and `openfooty_v2_compatibility.py` and are set to `None` by both adapters. Consequently, the Engine's `_base_response` in `src/openfooty/prediction_response_v2.py` does not contain these field names, and the `model_readiness.status` is set to `blocked`. The real gap is the absence of upstream approved component-score evidence and a versioned cross-repo contract, while identity/schedule/history/Layer 6-8 gates remain blocked.

## Verified Symbols and Line References

### 1. App-Level Definition of MODEL_SCORE_FIELDS
The seven fields are defined in the app's adapters, not the Engine contract.

*   **openfooty_feature_adapter.py**: Defines the fields (e.g., `home_model_component_scores`, `away_model_component_scores`, `home_tactical_subcomponent_scores`, `away_tactical_subcomponent_scores`, `home_tactical_dimension_scores`, `away_tactical_dimension_scores`, `model_feature_record_scores`).
*   **openfooty_v2_compatibility.py**: Defines the fields (e.g., `home_model_component_scores`, `away_model_component_scores`, `home_tactical_subcomponent_scores`, `away_tactical_subcomponent_scores`, `home_tactical_dimension_scores`, `away_tactical_dimension_scores`, `model_feature_record_scores`).

### 2. Engine v2 Response Contract
The Engine's response contract does not include the seven score fields.

*   **src/openfooty/prediction_response_v2.py** (`_base_response`): Sets `model_readiness.status=blocked`, `approved_evidence_ref=null`, `prediction_action_ready=false`. It contains none of the seven field names.

### 3. Engine Feature Record
The Engine's feature record module explicitly assembles features without scoring or predicting.

*   **src/openfooty/model_feature_record.py**: Explicitly assembles features without scoring or predicting.

### 4. App-Level Readiness Gate
The app's readiness gate blocks predictions when the scores are missing.

*   **openfooty_prediction_gate.py** (lines 69-77): Blocks `prediction_action_ready` to `false` and adds the error `openfooty_v2_model_component_scores_not_supplied`.

## The Real Gap
The audit identifies the following gaps:

1.  **Upstream Approved Component-Score Evidence**: There is no upstream approved evidence for the seven component scores.
2.  **Versioned Cross-Repo Contract**: There is no versioned cross-repo contract that defines the inclusion of these scores in the Engine v2 response.

## Readiness Status
The identity/schedule/history/Layer 6-8 gates remain blocked. The app's readiness gate (`openfooty_prediction_gate.py` lines 69-77) enforces this blockage.

## Test Coverage
The tests include `test_unknown_availability_and_missing_scores_remain_missing`, which verifies that unknown availability and missing scores remain missing.

## Conclusion
The audit confirms that the seven `MODEL_SCORE_FIELDS` are not part of the Engine v2 fixture contract. The app's adapters define them and set them to `None`. The Engine's response contract does not include them, and the readiness gate blocks predictions when they are missing. The real gap is the absence of upstream approved component-score evidence and a versioned cross-repo contract.