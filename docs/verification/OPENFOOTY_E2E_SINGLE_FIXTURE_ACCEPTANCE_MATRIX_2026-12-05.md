# Single Fixture E2E Acceptance Matrix (Upcoming Fixture) - 2026-12-05

This matrix documents the required evidence and current status for proving a single upcoming fixture passes through all critical stages, adhering to fail-closed principles and avoiding prediction/training execution.

| Stage | Required Evidence | Current App/Engine Source/Audit Ref | Positive Assertion | Negative/Fail-Closed Assertion | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Discovery** | Fixture ID, Competition/Season, Source URL | `OpenFooty-Data-Engine/PROJECT_GUIDELINES.md` (Section 2) | Fixture is present in current/upcoming scope. | No fixture is accepted without source URL and season context. | implemented/tested |
| **Fixture Qualification** | Canonical ID, Source Provenance | `OpenFooty-Data-Engine/config/project_scope.json` (Model Form) | Fixture meets 10-match window criteria for both teams. | Missing team history (e.g., <10 matches) results in missing coverage, not imputation. | implemented/tested |
| **History** | Preceding 5/Latest 5 Match Data | `OpenFooty-Data-Engine/PROJECT_GUIDELINES.md` (Binding Season Scope) | Form calculation uses 60/40 weighting correctly. | No data from seasons outside current/previous scope is used for feature calculation. | implemented/tested |
| **Full-Model Readiness** | Feature Snapshot, Readiness Decision | `football-prediction-app/config/engine_readiness_snapshot_2026-12-01.json` (716) | Readiness decision is explicitly persisted with snapshot provenance. | Readiness is BLOCKED if required model components are missing (e.g., 59 missing identities). | implemented/tested |
| **Explicit User Action** | Operator Configuration/Approval | `football-prediction-app/docs/REMOTE_AI_AGENT_SETUP.md` (Role Isolation) | Operator explicitly authorizes the path (not auto-promoted). | No promotion occurs without separate, authenticated owner action. | implemented/tested |
| **Prediction Persistence** | Forecast Snapshot, Ledger Linkage | `football-prediction-app/docs/verification/APP_FORECAST_LEDGER_GOVERNANCE_AUDIT.md` (116) | Forecast is linked to canonical fixture identity and versioned snapshot. | Prediction/storage is blocked before ledger write if readiness gates fail. | implemented/tested |
| **Provider-Native Final-Result Verification** | `livescore_verified=True` Signal | `football-prediction-app/MULTI_SOURCE_API_ARCHITECTURE.md` (217) | LiveScoreFootball priority requires explicit verification signal. | Default resolver excludes LiveScoreFootball without this explicit signal. | implemented/tested |
| **Learning Eligibility** | Result Corroboration, Identity Match | `football-prediction-app/test_prediction_evaluation.py` (33) | Result verification requires exact fixture identity, competition, season, and score. | Predictions are only scored against uniquely matched fixtures with exact Sportmonks-verified results. | implemented/tested | 

**Implementation Code Citation:**
- Evidence: `football-prediction-app/prediction_evaluation.py:446-448`
- Excerpt: `kickoff = _parse_datetime(row.get("kickoff_at"))
    if kickoff is None:`

**Test Code Citation:**
- Evidence: `football-prediction-app/test_prediction_evaluation.py:31-35`
- Excerpt: `actual_result_fixture_id=str(row["fixture_id"]),
    actual_result_verified_at="2026-11-07T14:00:00+00:00",
    actual_result_verification="exact_fixture_team_competition_season_and_score",`