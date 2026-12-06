# Prediction Ledger Monitor Comparison (PR #940 vs PR #941)

## Comparison Summary

| Feature | PR #940 | PR #941 | Assessment | Alignment with Governance |
| :--- | :--- | :--- | :--- | :--- |
| **Mechanism** | Scheduled Workflow (`.github/workflows/prediction-ledger-integrity-monitor.yml`) | Python Script (`prediction_integrity_monitor.py`) | PR #941 is safer; avoids external scheduling dependency. | High (No external scheduling introduced) |
| **Dependencies** | `DATABASE_URL` required, `psycopg` binary | None specified (assumed internal access) | PR #940 introduces external configuration/binary needs. | High (Minimal external dependency) |
| **Checks** | Record IDs, Timestamps, Probabilities, Partial Result Pairs | Schema v1/v2, `captured_at`, Home/Away Teams, Calculated Features | PR #941 covers critical feature/schema integrity required by governance (e.g., `feature_snapshot_schema_version` in `docs/verification/APP_FORECAST_LEDGER_GOVERNANCE_AUDIT.md:35`). | High |
| **Workflow** | Scheduled (daily cron 25 23 * * *), `workflow_dispatch` | None (script execution only) | PR #940 introduces non-deterministic scheduling risk. | High (Fail-closed principle) |
| **DB Interaction** | Implied read-only ledger check | `SELECT record_id,payload FROM prediction_ledger ORDER BY created_at,record_id` | Both are read-only, but PR #941 is simpler and less coupled to workflow infrastructure. | High (Read-only guarantee maintained) |

## Risk Analysis & Consolidation Recommendation

1. **Schema Compatibility:** PR #941's validation of `feature_snapshot_json` schema v1/v2 directly addresses the need for versioned snapshots documented in `docs/verification/APP_FORECAST_LEDGER_GOVERNANCE_AUDIT.md:35`. CockroachDB/Postgres compatibility is maintained as both are standard SQL reads.
2. **Missing-Table/Read-Only:** Both maintain read-only guarantees. PR #940's workflow dependency is an unnecessary operational risk.
3. **Probability Tolerance/Empty Ledger:** PR #941's focus on feature/schema integrity is more robust than PR #940's focus on partial result pairs alone. Truthful empty/missing ledger reporting is achieved by the script running without errors, not by a scheduled job.

**Recommendation:** Adopt the monitoring logic from **PR #941** (`prediction_integrity_monitor.py`). This approach is self-contained, avoids introducing external scheduling dependencies (like PR #940's cron job), and focuses on validating the *content* (schema, features, teams) as required by the existing governance framework (e.g., `docs/verification/APP_FORECAST_LEDGER_GOVERNANCE_AUDIT.md:35`). PR #940's workflow should be rejected due to operational coupling and unnecessary complexity.

**Citation:** Implementation code citation from `docs/verification/APP_FORECAST_LEDGER_GOVERNANCE_AUDIT.md:35` confirms the necessity of `feature_snapshot_schema_version` and `feature_snapshot_json` validation, which PR #941 addresses directly. Test code citation from `test_prediction_evaluation.py:398-402` confirms the existing ledger record structure being tested for integrity.