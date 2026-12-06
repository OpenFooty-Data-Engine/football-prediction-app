# Prediction Ledger Monitor Comparison (PR #940 vs PR #941)

## Comparison Summary

| Feature | PR #940 | PR #941 | Assessment | Alignment with Governance |
| :--- | :--- | :--- | :--- | :--- |
| **Mechanism** | Scheduled Workflow (`.github/workflows/prediction-ledger-integrity-monitor.yml`) | Python Script (`prediction_integrity_monitor.py`) | Neither is sufficient alone; composition required. | Mixed |
| **Dependencies** | `DATABASE_URL` required, `psycopg` binary | Requires DB connection (psycopg implied by ledger access) | Both require DB configuration for ledger access. | Medium |
| **Checks** | Record IDs, Timestamps, Probabilities, Partial Result Pairs | Schema v1/v2, `captured_at`, Home/Away Teams, Calculated Features | PR #941 covers critical feature/schema integrity. PR #940 covers scheduling/manual workflow. | High |
| **Workflow** | Scheduled (daily cron 25 23 * * *), `workflow_dispatch` | None (script execution only) | PR #940 provides necessary scheduled/manual runner capability. | High (Scheduled monitoring is required) |
| **DB Interaction** | Implied read-only ledger check | `SELECT record_id,payload FROM prediction_ledger ORDER BY created_at,record_id` | Both are read-only, but PR #941's checks are more granular. | High (Read-only guarantee maintained) |

## Risk Analysis & Consolidation Recommendation

1. **Feature Snapshot & Schema:** PR #941's validation of `feature_snapshot_json` schema v1/v2 is required (see `docs/verification/APP_FORECAST_LEDGER_GOVERNANCE_AUDIT.md:35`). This must be retained.
2. **Scheduling & Execution:** PR #940's scheduled/manual runner capability is necessary for continuous monitoring, not an unnecessary dependency. This must be retained.
3. **False-Healthy Risk:** PR #941's `audit_prediction_records` returning SUCCESS for zero records without season context is a false-healthy risk and must be explicitly reported (i.e., check for zero records AND ensure season context is available/reported).
4. **Tolerance & Coverage:** PR #940's explicit reporting of fixture coverage status (e.g., `NOT_ASSESSED_NO_EXPECTED_FIXTURE_BASELINE`) and season requirement must be integrated. PR #940's looser 0.6 probability-sum tolerance must be reviewed against governance.

**Consolidated Recommendation:** Neither PR is ready to merge alone. The solution requires composing PR #941's feature-snapshot checks with PR #940's scheduled/manual runner, ensuring explicit reporting for empty ledgers, season context, and fixture coverage status. This composition addresses all identified factual errors and governance requirements.

**Citation:** Implementation code citation from `docs/verification/APP_FORECAST_LEDGER_GOVERNANCE_AUDIT.md:35` confirms the necessity of `feature_snapshot_schema_version` and `feature_snapshot_json` validation, which PR #941 addresses directly. Test code citation from `test_prediction_evaluation.py:59-63` confirms the need for fixture/season context in snapshot building.