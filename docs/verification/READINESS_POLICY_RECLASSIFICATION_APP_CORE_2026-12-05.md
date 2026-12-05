# App-Side Stared-Readiness Audit and Versioned Contract Specification

## Date: 2026-12-05
## Scope: openfooty_prediction_gate.py, openfooty_feature_adapter.py, openfooty_v2_compatibility.py, learning_dataset.py

### 1. Gate-to-Stage Mapping & Fixture Qualification
- **`assess_openfooty_prediction_action` (`openfooty_prediction_gate.py`)**: Acts as the definitive application entry point. It enforces strict preflight status, workflow success, request ID matching, and fixture identity consistency. For v2 payloads, it calls `_assess_openfooty_v2_prediction_action`, evaluating fixture selection readiness, diagnostics, and conflict states.
- **Fixture Qualification**: Relies on upstream contract validation (`validate_openfooty_response` / `validate_openfooty_v2_response`). Unqualified fixtures (missing IDs, failing schema validations, or unconfirmed workflows) are strictly blocked with explicit machine-readable blockers.

### 2. Full-Model & Provisional-Mode Boundaries
- **Full-Model Boundary**: The application retains a hard stop for approved model component scores (`MODEL_SCORE_FIELDS`). Because OpenFooty v1 and v2 transport raw evidence and team profiles rather than approved seven-component score vectors, adapters explicitly set these rating fields to `None` and enforce `prediction_execution_enabled = False` and `model_invoked = False`.
- **Provisional-Mode Boundary**: Operates in a read-only bridge mode. It preserves source-native structures, enforces newest-first sorting for history analysis while retaining source sequence order, and prevents silent imputation or weight redistribution (`missing_data_imputed = False`, `weights_redistributed = False`).

### 3. Learning Eligibility & Chronological Partitioning
- **Learning Eligibility (`learning_dataset.py`)**: Defined in `_eligible_row` and `_load_feature_snapshot`. Requires supported providers, valid pre-kickoff timestamps (`captured_at < predicted_at < kickoff_at`), verified actual scores, and leakage-free feature snapshots. Conflicting verified scores and duplicate fixtures are resolved or excluded deterministically.
- **Chronological Splits**: Validated rows are ordered ascending by kickoff time and fixture identity, partitioned into 70% train, 15% validation, and 15% test splits. The sample gate enforces a strict minimum offline experiment threshold (`MINIMUM_OFFLINE_EXPERIMENT_FIXTURES = 30`), restricting output strictly to offline experiment use without permitting production model promotion.

### 4. Coupling Conditions & Versioned Response/Status Contract
- **Coupling Conditions**: Readiness decision outcomes are strictly coupled to upstream schema validation, preflight execution status, workflow conclusion success, and matching fixture identifiers. Any discrepancy propagates blockers immediately, forcing `status = "blocked"` and halting ledger writes (`ledger_write_performed = False`).
- **Versioned Response/Status Contract**: Recommend standardizing contracts via explicit version strings (`openfooty-prediction-data-v2`, `openfooty-model-evidence-adapter-v2`, `football-learning-dataset-v2`) with explicit error propagation and zero heuristic fallback.
