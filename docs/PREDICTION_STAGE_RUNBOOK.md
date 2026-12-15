# Prediction stage runbook

The target is Brighton & Hove Albion vs Ipswich Town, ESPN event `401878739`,
kickoff `2026-12-20T14:00:00Z`.

All evidence and stage records live under `data/`, not `/tmp`, so a temporary
directory cleanup cannot destroy them. The snapshot and stage store are
gitignored.

## Persistent paths

- Snapshot: `data/espn_snapshot_2024_25`
- Stage store: `data/prediction-stages.sqlite3`
- Default mapping: `data/probability-mapping-v1.json` (`pm:v1:afe4b3f41f1a`)
- Candidates: `data/probability-mapping-v2.json`, `data/probability-mapping-v2-tactical.json`

The frozen mapping stays the default so every stage is comparable. The v2 and
v3 candidates are evaluated but not activated.

## Shared steps

Rebuild the snapshot (about 15 minutes) before each stage so fixture freshness
is inside the 24-hour limit:

```bash
cd /workspace/repos/engine
PYTHONPATH=src python scripts/build_espn_snapshot.py \
  --start-date 2024-08-01 --end-date 2026-12-31 \
  --target-date 2026-12-20 --target-event 401878739 \
  --output-dir /workspace/repos/app/data/espn_snapshot_2024_25 \
  --request-output /workspace/repos/app/data/espn_snapshot_2024_25/request.json \
  --sleep-seconds 0.2 --max-summaries 1000
```

Build the evidence package and save the stage:

```bash
cd /workspace/repos/app
NOW=$(date -u +%Y-%m-%dT%H:%M:%SZ)
PYTHONPATH=/workspace/repos/engine/src python -m openfooty.prediction_evidence_package \
  --request data/espn_snapshot_2024_25/request.json \
  --data-dir data/espn_snapshot_2024_25/processed \
  --team-registry data/espn_snapshot_2024_25/team-registry.json \
  --fixture-registry data/espn_snapshot_2024_25/fixture-registry.json \
  --schedule-evidence data/espn_snapshot_2024_25/schedule-evidence.json \
  --as-of-utc "$NOW" --output data/espn_snapshot_2024_25/evidence-package.json
python scripts/run_prediction_stage.py \
  --package data/espn_snapshot_2024_25/evidence-package.json \
  --stage <early|updated|final> --predicted-at "$NOW" \
  --store data/prediction-stages.sqlite3 \
  --mapping data/probability-mapping-v1.json
```

A blocked stage is reported and not saved, so the previous forecast remains
the latest forecast.

Production history lives in PostgreSQL. Pass the connection string instead of a
SQLite path:

```bash
python scripts/run_prediction_stage.py \
  --package data/espn_snapshot_2024_25/evidence-package.json \
  --stage <early|updated|final> --predicted-at "$NOW" \
  --database-url "$DATABASE_URL" \
  --mapping data/probability-mapping-v1.json
```

The `prediction_stages` table is created on first write and enforces the same
rules as the SQLite store: one row per fixture and stage, idempotent re-saves,
lifecycle order, and no rewrites. `--store` remains supported for offline work.

`pages/2_Prediction_Lab.py` reads PostgreSQL whenever `DATABASE_URL` is present
in Streamlit Secrets. The SQLite path is a local-development fallback only.

## T-3 updated stage (2026-12-17)

Run the shared steps with `--stage updated`. The early record is never
overwritten; a new updated record is inserted.

## Final stage (2026-12-20, around 13:00 UTC)

1. Run the shared snapshot rebuild.
2. Collect confirmed team sheets:

```bash
cd /workspace/repos/engine
PYTHONPATH=src python scripts/collect_espn_team_sheets.py \
  --target-event 401878739 --output /workspace/repos/app/data/espn_snapshot_2024_25
```

3. Run the shared package and stage steps with `--stage final`.
   The final stage is blocked unless both teams have eleven confirmed starters.

## Dynamic team-strength experiment

Build the snapshot (engine repo):

```bash
cd /workspace/repos/engine
PYTHONPATH=src python scripts/build_dynamic_team_strength.py \
  --snapshot /workspace/repos/app/data/espn_snapshot_2024_25 \
  --as-of "$NOW" --updated-at "$NOW" \
  --output /workspace/repos/app/data/espn_snapshot_2024_25/dynamic-team-strength.json
```

Compare it with the static model (app repo):

```bash
cd /workspace/repos/app
python scripts/evaluate_dynamic_vs_static.py \
  --snapshot data/espn_snapshot_2024_25 \
  --dataset data/espn_snapshot_2024_25/component-dataset.json \
  --mapping data/probability-mapping-v1.json \
  --output data/espn_snapshot_2024_25/dynamic-vs-static.json
```

The dynamic input stays inactive while its Brier and log loss are worse than the static model.

## Post-match

After the verified result, rebuild the snapshot with the result and run the
history evaluation against the stored stages:

```bash
cd /workspace/repos/app
python scripts/evaluate_prediction_history.py \
  --dataset data/espn_snapshot_2024_25/component-dataset.json \
  --mapping data/probability-mapping-v1.json \
  --output data/espn_snapshot_2024_25/evaluation.json
```

The evaluation reports accuracy, Brier score, log loss and calibration for the
frozen mapping and the candidates. Old forecasts are never rewritten.
