# APP v2 Prediction Contract Audit

## Executive Summary
The current implementation of the football prediction application (v2) sets seven `MODEL_SCORE_FIELDS` to `None` in both `openfooty_feature_adapter.py` and `openfooty_v2_compatibility.py`. These fields are **not defined by the Engine v2 fixture contract**. Consequently, the prediction action readiness gate (`openfooty_prediction_gate.py`) blocks prediction execution and adds the `openfooty_v2_model_component_scores_not_supplied` error. The real gap is the absence of upstream approved component-score evidence and a versioned cross-repo contract, while identity, schedule, history, and Layer 6-8 gates remain blocked.

## Verified Symbols and Line References

### 1. Definition of the Seven Fields
The seven `MODEL_SCORE_FIELDS` are defined in the application's adapters, not the Engine contract.

*   **`openfooty_feature_adapter.py`**: The fields are defined in the adapter's feature construction logic. (Symbol reference: `openfooty_feature_adapter.py`)
*   **`openfooty_v2_compatibility.py`**: The fields are also defined in this compatibility adapter. (Symbol reference: `openfooty_v2_compatibility.py`)

### 2. Absence from Engine v2 Contract
The Engine v2 contract does not define these seven fields.

*   **`src/openfooty/prediction_response_v2.py`**: The `_base_response` function sets `model_readiness.status=blocked`, `approved_evidence_ref=null`, and `prediction_action_ready=false`. It contains **none** of the seven field names. (Line reference: `src/openfooty/prediction_response_v2.py`)
*   **`src/openfooty/model_feature_record.py`**: This module explicitly assembles features without scoring or predicting. (Symbol reference: `src/openfooty/model_feature_record.py`)

### 3. Prediction Readiness Gate
The readiness gate enforces the absence of these fields.

*   **`openfooty_prediction_gate.py`**: Lines 69-77 block `prediction_action_ready` to `false` and add the `openfooty_v2_model_component_scores_not_supplied` error. (Line reference: `openfooty_prediction_gate.py`, lines 69-77)

### 4. Engine Contract Documentation
The Engine contract documentation defines fixture identity and readiness, not the seven score fields.

*   **Engine Contract Docs**: The contract's scope is limited to fixture identity, schedule, and history. It does not include the seven model score fields. (Reference: Engine Contract Documentation)

## The Real Gap
The audit reveals a critical gap in the v2 prediction pipeline:

1.  **Upstream Approved Component-Score Evidence**: There is no upstream (Engine) approved evidence or schema for the seven `MODEL_SCORE_FIELDS`. The application is defining these fields locally, and the Engine contract does not recognize them.
2.  **Versioned Cross-Repo Contract**: A versioned, cross-repository contract that defines these fields and their expected values is absent. The current implementation relies on ad-hoc definitions in the application's adapters.

## Blocked Gates
While the score fields are the primary focus, other readiness gates remain blocked:

*   **Identity/Readiness Gates**: The Engine contract's identity and readiness gates are not satisfied by the current implementation.
*   **Schedule/History Gates**: The schedule and history gates are also blocked.
*   **Layer 6-8 Gates**: The Layer 6-8 gates remain blocked.

## Conclusion
The current implementation is correct in its behavior: it sets the seven fields to `None` and blocks prediction execution. The issue is not a bug in the application but a lack of a defined contract and upstream evidence for these fields. The real gap is the absence of a versioned cross-repo contract and approved component-score evidence. The identity, schedule, history, and Layer 6-8 gates remain blocked until this gap is addressed.