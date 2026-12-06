# E2E Prediction to Ledger Path Audit

**Date:** 2026-12-06
**Audit Type:** Source-Inspection / Trace
**Target:** Exact writer trace from prediction record creation to Neon persistence.

## 1. Trace of Actual App Prediction Action

The following evidence confirms the path from prediction record creation to database persistence.

- Evidence: `app.py:230`
- Excerpt: `count = save_prediction_records(DATABASE_URL, st.session_state["prediction_ledger"])`

This line in the Streamlit app is the entry point for persisting predictions. It calls the `save_prediction_records` function with the database URL and the current session's prediction ledger.

- Evidence: `prediction_storage.py:39-42`
- Excerpt: `UPSERT_SQL = """
INSERT INTO prediction_ledger (record_id, payload)
VALUES (%s, %s)
ON CONFLICT (record_id) DO UPDATE"""`

The `save_prediction_records` function in `prediction_storage.py` constructs and executes an SQL UPSERT statement. This confirms the storage table is `prediction_ledger` in the legacy Neon/Postgres DB, with a `record_id` (primary key) and a `payload` (JSONB). This is separate from the CockroachDB `football_repository.py`.

- Evidence: `test_prediction_storage.py:18-20`
- Excerpt: `if normalized.startswith("SELECT record_id, payload FROM prediction_ledger"):`

The test suite for `prediction_storage.py` explicitly queries the `prediction_ledger` table, further confirming the table's existence and the expected schema.

## 2. Automated Prediction Run

- Evidence: `automated_prediction_run.py:146-150`
- Excerpt: `raise ValueError("Automated CI prediction currently supports the Sportmonks current-season path (season start year 2025 or later).")`

The CI AppTest in `automated_prediction_run.py` is configured to use the Sportmonks provider and its secrets. It does not use the Engine v2 path.

## 3. Read-Only Components

- Evidence: `openfooty_picker_ui.py:1-3`
- Excerpt: `"""Read-only OpenFooty v2 fixture-picker UI, extracted from the Streamlit entry point."""`

The v2 picker is a read-only UI component. It does not execute predictions.

- Evidence: `openfooty_picker_ui.py:17-23`
- Excerpt: `"""Render the existing read-only picker without changing its gate or side effects."""`

The picker's purpose is to display and select fixtures, not to generate predictions.

## 4. Diagnostic Flags and Guards

- Evidence: `app.py:1656`
- Excerpt: `"neon_prediction_ledger_modified": False,`

The `neon_prediction_ledger_modified` flag is a diagnostic field in the report payload, not a guard condition. It is not used to block or control the prediction or persistence logic.

## 5. Missing Integration

The audit identifies a critical missing integration: **The Engine v2 fixture/evidence selection is not connected to the legacy prediction writer.**

- The v2 picker (openfooty_picker_ui.py) is the only component that interacts with the Engine v2 selection catalogue. It is read-only and cannot execute predictions.
- The legacy prediction writer (app.py -> prediction_storage.py) is the only component that persists predictions to the Neon ledger.
- The CI AppTest (automated_prediction_run.py) uses a different provider (Sportmonks) and does not use the Engine v2 path.

**Conclusion:** There is no active, integrated path that takes Engine v2 fixture/evidence and writes it to the Neon prediction_ledger. The v2 picker's selection is a dead end for the prediction writer.

## 6. Test Citations

- Evidence: `test_prediction_storage.py:4-8`
- Excerpt: `import prediction_storage as storage
from prediction_storage import _clean_record, save_prediction_records`

The test file imports the storage module and its functions, confirming the test scope.

- Evidence: `test_prediction_storage.py:139-143`
- Excerpt: `assert sum(
    query.startswith("SELECT record_id, payload FROM prediction_ledger")
    for query in fake_connection.execute_calls
) == 1`

The test verifies the SQL query used to read from the `prediction_ledger` table, providing evidence of the table's role in the storage layer.

- Evidence: `test_prediction_evaluation.py:607-611`
- Excerpt: `def evaluate_prediction_ledger(records: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Evaluate one latest valid pre-kickoff forecast per identifiable fixture."""

The test file for `prediction_evaluation.py` confirms the existence of a function to evaluate the prediction ledger, validating the data flow from storage to evaluation.
