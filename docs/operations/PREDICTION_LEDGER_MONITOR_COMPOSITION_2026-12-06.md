# Prediction Ledger Monitor Composition Decision Note (2026-12-06)

**Decision:** No prediction ledger monitor should be activated until a real, approved prediction ledger exists, as current evaluation is provisional (e.g., only one unique completed fixture verified against a minimum descriptive sample of 30, per `football-prediction-app/MULTI_SOURCE_API_ARCHITECTURE.md:386`).

**Safe Composition:** The safe composition is the scheduled runner utilizing the DB-read-only guard from proposal #940, coupled with feature snapshot validation from proposal #941, contingent upon correcting any false-healthy or empty-ledger semantics identified in the review.

**Merge/Rebase Sequence:** Rebase PR #975 onto the current stable branch, followed by verification of acceptance tests.

**Acceptance Tests:**
1. Verify read-only access to engine storage: `football-prediction-app/test_cloud_agent_patch_agent.py:572-574` (asserting `source["read_only"]` is true).
2. Verify snapshot integrity: `football-prediction-app/test_prediction_evaluation.py:157-161` (asserting merged feature snapshot matches original).

**Evidence Citation:**
- Evidence: `football-prediction-app/MULTI_SOURCE_API_ARCHITECTURE.md:386`
- Excerpt: `Only one unique completed fixture has a verified result against the current minimum descriptive sample of 30. Accuracy, Brier score and log loss remain provisional; no model calibration or weight changes are justified.`
