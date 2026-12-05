# Readiness Policy Reclassification and Narrow Evidence Audit — 5 December 2026

## Scope and Authority
This document provides an audit and reclassification mapping for the prediction readiness, contract translation, learning dataset export, and model governance subsystems. All actions are read-only and conform strictly to the constraints of Issue #626 and comments #7432409678 and #7432628003.

## Contract and Gate Mapping

### 1. Fixture Qualification & V2 Compatibility
- **Gate / Adapter Contracts:** `openfooty_prediction_gate.py`, `openfooty_feature_adapter.py`, and `openfooty_v2_compatibility.py` implement strict fail-closed evaluations.
- **Behavior:** OpenFooty v1 and v2 responses provide schema-validated structural observations and provenance metadata. However, because they lack approved seven-component score vectors (`home_rating`, `away_rating`, `player_availability`, `playing_style`, `defensive_structure`, `attacking_approach`, `tactical_compatibility`), standard prediction execution is blocked by default (`prediction_action_enabled: false`).

### 2. Full-Model Readiness & Provisional Mode
- **Readiness Criteria:** Standard model execution requires all required components and subcomponents to be fully present without imputation or weight renormalization.
- **Provisional Mode:** A future separately versioned provisional mode is conceptualized to handle partial observations, but remains strictly disabled in current source modules to maintain integrity bounds.

### 3. Ledger Acceptance & Result Verification
- **Storage Contract:** `prediction_storage.py` and `learning_dataset.py` ensure immutable persistence and leakage-safe dataset extraction.
- **Verification Criteria:** Records require valid pre-kickoff predictions, independent result verifications, and non-conflicting scoring data. Chronological partitioning (70% train, 15% validation, 15% test) preserves temporal separation.

### 4. Learning and Promotion
- **Governance:** `learning_governance.py` enforces rigorous evaluation thresholds (e.g., minimum 200 total verified fixtures, minimum relative Brier improvement of 0.02, maximum log loss/calibration regressions) and requires explicit human approval, rollback plans, and monitoring plans before any candidate model release review.

## Recommended Tests
1. **Golden Contract Tests:** Validate exact responses against V1/V2 expected schemas under valid and adversarial conditions.
2. **Gate Assertion Tests:** Verify that any missing or unapproved component score vectors immediately trigger fallback blockers and prevent model invocation and ledger writes.
3. **Dataset Leakage Tests:** Ensure `learning_dataset.py` rejects any snapshots captured at or after kickoff.

## Unresolved Questions Requiring `app.py` Review
*Note: `app.py` was excluded from this agent run due to size constraints. The following questions remain open for subsequent review:*:
1. How does the primary entrypoint route incoming HTTP requests to `openfooty_prediction_gate.py`?
2. What mechanism invokes `prediction_storage.py` during live request cycles?
3. Are there unversioned fallback paths or cache layers bypassing the strict prediction gate?
