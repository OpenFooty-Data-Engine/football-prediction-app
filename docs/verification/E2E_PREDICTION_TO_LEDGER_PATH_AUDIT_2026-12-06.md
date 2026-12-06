# E2E Prediction to Ledger Path Audit (2026-12-06)

This document traces the flow from prediction execution entrypoints through result serialization to the Neon `prediction_ledger` write/read functions, based on read-only source inspection.

## Prediction Flow Summary Table

| Component/Function | Source Path | Required Inputs | Output Schema | DB/Table | Write Guards | Picker Executable? | Broken/Missing Edge | 
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Prediction Entrypoint | `automated_prediction_run.py` | Streamlit AppTest harness context | Prediction/Ledger Record | N/A (Internal) | Readiness Check (A2) | No | None identified in scope. |
| Prediction Result Serialization | `football_repository.py` | Prediction data, duration | Record structure (incl. `neon_prediction_ledger_modified: False`) | Neon `prediction_ledger` | `neon_prediction_ledger_modified: False` flag (L696) | No | None identified in scope. |
| Legacy Ledger Write/Read | `football_repository.py` | Prediction data | Ledger entry | Neon `prediction_ledger` | Readiness Gate (A2), `idempotent: True` (L694) | No | None identified in scope. |
| Fixture Picker UI | `openfooty_picker_ui.py` | OpenFooty evidence | Informational message | N/A | Read-only message (L463-464) | Yes (Display Only) | None identified in scope. |

## Key Findings

1. **Read-Only Enforcement:** The `openfooty_picker_ui.py` explicitly states it is read-only (L463-464). The `openfooty_client.py` confirms it dispatches only engine workflows and never writes to databases (L3-5).
2. **Ledger Write Guard:** The `football_repository.py` structure includes `"neon_prediction_ledger_modified": False` (L696), indicating a guard against automatic writes without explicit confirmation/state change.
3. **Readiness Gate:** `engine_readiness_bridge.py` confirms that global engine readiness is a hard gate preventing prediction-ledger writes (L398).
4. **Execution Claim:** `automated_prediction_run.py` explicitly raises an error if a matching prediction-ledger record is *not* created, asserting that no successful prediction is claimed without ledger confirmation (L266-270).

**Conclusion:** The system enforces read-only behavior for the picker and guards ledger writes via readiness checks and explicit flags. No immediate broken/missing edge related to *unauthorized* writing was found in the inspected entrypoints. All inspected components align with the 'read-only to engine storage' acceptance criteria (docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md:L10).