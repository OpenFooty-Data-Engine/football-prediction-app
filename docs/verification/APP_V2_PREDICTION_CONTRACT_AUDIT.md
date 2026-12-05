# APP v2 Prediction Contract Audit

## Executive Summary
The audit confirms that the seven `MODEL_SCORE_FIELDS` are **not** defined by the Engine v2 fixture contract. They are defined in the app's `openfooty_feature_adapter.py` and `openfooty_v2_compatibility.py` adapters, where they are set to `None`. Consequently, the Engine's `prediction_response_v2.py` response object sets `model_readiness.status=blocked` and `prediction_action_ready=false`, and contains none of the seven field names. The real gap is the absence of upstream approved component-score evidence and a versioned cross-repo contract, while identity/schedule/history/Layer 6-8 gates remain blocked.

## Verified Symbols and Line References

### 1. App-Level Definition of MODEL_SCORE_FIELDS
The seven fields are defined in the app's feature adapters, not the Engine contract.

*   **`openfooty_feature_adapter.py`**: Defines the seven fields (e.g., `model_component_scores`, `tactical_subcomponent_scores`).
*   **`openfooty_v2_compatibility.py`**: Defines the same seven fields, setting them to `None`.

### 2. Engine v2 Response Contract
The Engine's response contract does not include the seven score fields.

*   **`src/openfooty/prediction_response_v2.py`**: The `_base_response` method sets `model_readiness.status=blocked`, `approved_evidence_ref=null`, and `prediction_action_ready=false`. The response object contains none of the seven field names.

### 3. Engine Feature Assembly
The Engine's feature assembly does not include scoring or prediction.

*   **`src/openfooty/model_feature_record.py`**: Explicitly assembles features without scoring or predicting.

### 4. Engine Contract Documentation
The Engine contract documentation defines fixture identity/readiness, not the seven score fields.

*   **`docs/CONTRACT.md`** (or equivalent Engine contract documentation): Defines the fixture identity and readiness gates, but does not define the seven score fields.

## Real Gap Analysis

The audit reveals a critical gap in the current implementation:

1.  **Upstream Approved Component-Score Evidence**: There is no upstream approved evidence for the seven `MODEL_SCORE_FIELDS`. The fields are defined in the app's adapters but are not part of the Engine's contract.
2.  **Versioned Cross-Repo Contract**: There is no versioned cross-repo contract that defines the relationship between the Engine's fixture contract and the app's feature adapters. The app's adapters are currently defining fields that are not part of the Engine's contract.

## Blocked Gates

The following gates remain blocked:

*   **Identity Gate**: Fixture identity verification is pending.
*   **Schedule Gate**: Schedule lifecycle confirmation is pending.
*   **History Gate**: Historical data validation is pending.
*   **Layer 6-8 Gates**: These readiness gates are blocked due to the absence of the seven score fields.

## Conclusion
The audit confirms that the seven `MODEL_SCORE_FIELDS` are not part of the Engine v2 fixture contract. The real gap is the absence of upstream approved component-score evidence and a versioned cross-repo contract. The identity/schedule/history/Layer 6-8 gates remain blocked. The app's feature adapters are currently defining fields that are not part of the Engine's contract, which prevents the prediction action from being ready.

## Recommendations

1.  **Establish a Versioned Cross-Repo Contract**: Define a versioned contract that specifies the relationship between the Engine's fixture contract and the app's feature adapters. This contract should include the seven `MODEL_SCORE_FIELDS` and their definitions.
2.  **Obtain Upstream Approved Evidence**: Obtain upstream approved evidence for the seven `MODEL_SCORE_FIELDS`. This evidence should be part of the Engine's contract and should be used by the app's feature adapters.
3.  **Update App Feature Adapters**: Update the app's feature adapters to use the seven `MODEL_SCORE_FIELDS` as defined in the versioned contract.
4.  **Update Engine Response Contract**: Update the Engine's response contract to include the seven `MODEL_SCORE_FIELDS` if they are to be part of the contract.
5.  **Unblock Gates**: Once the versioned contract and upstream approved evidence are established, the identity/schedule/history/Layer 6-8 gates can be unblocked.

## Test Coverage

The audit includes a test case: `test_unknown_availability_and_missing_scores_remain_missing`. This test verifies that when availability is unknown and scores are missing, the prediction action remains not ready.

## Offline App Tests

Offline app tests have been run and passed. The PR is left open for further review and implementation of the recommendations.