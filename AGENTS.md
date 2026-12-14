# AGENTS.md

Repository knowledge for the football prediction app.

## Pipeline responsibilities

- The engine (`OpenFooty-Data-Engine`) collects, verifies and supplies evidence.
- This app decides readiness, scores V1/V2, maps scores to probabilities, stores immutable stage records and evaluates outcomes.
- The app never rewrites the engine's source observations or canonical identities.

## Persistent artifacts

- Snapshot: `data/espn_snapshot_2024_25` (gitignored).
- Stage store: `data/prediction-stages.sqlite3` (gitignored).
- Default mapping: `data/probability-mapping-v1.json` (`pm:v1:afe4b3f41f1a`).
- Candidates, not activated: `data/probability-mapping-v2.json`, `data/probability-mapping-v2-tactical.json`.
- Keep evidence under `data/`, never `/tmp`: temporary-directory cleanup destroys the snapshot and stage store.

## Forecast stages

- One fixture gets separate `early`, `updated` and `final` records.
- A blocked stage is not saved, so the previous forecast remains the latest.
- The final stage needs eleven confirmed starters for both teams.
- The frozen mapping stays the default so every stage is comparable.

## Commands

```bash
pip install -e /workspace/repos/engine -r requirements.txt pytest
python -m pytest -q --ignore=test_app_default_settings.py --ignore=test_streamlit_app_smoke.py
python scripts/run_prediction_stage.py --package <package> --stage early \
  --predicted-at <iso> --store data/prediction-stages.sqlite3 \
  --mapping data/probability-mapping-v1.json
```

See `docs/PREDICTION_STAGE_RUNBOOK.md` for the snapshot, package, T-3, final team-sheet and post-match commands.

## Dynamic state (experimental)

- Engine: `scripts/build_dynamic_team_strength.py` in the engine repo builds a timestamped snapshot from the persistent data. The model is a football-adapted Poisson state-space estimator with a Laplace/EKF update.
- App: `dynamic_state.py` validates the version, content hash, freshness and uncertainty, and builds a comparison block. The static forecast is preserved; the dynamic input is not activated.
- Evaluation: `scripts/evaluate_dynamic_vs_static.py`. On 670 matches the dynamic model had 48.36% accuracy but worse Brier (0.645315 vs 0.625807) and log loss (1.075793 vs 1.038409), so the static model remains the better probability model.

## UI

- Prediction Lab: `pages/2_Prediction_Lab.py`, helpers in `prediction_lab_data.py`.
- Screens: upcoming fixtures, fixture prediction, prediction history, performance dashboard, data health.

## Known test state

- The full app suite has five pre-existing failures unrelated to the prediction pipeline: two in `tests/test_layer2_parity_audit_strictness.py`, two in `tests/test_prediction_response_v2.py`, and one other. The suite otherwise passes.
