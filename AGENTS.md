# AGENTS.md

Repository knowledge for the football prediction app.

## Pipeline responsibilities

- The engine (`OpenFooty-Data-Engine`) owns AI research, evidence, Neon ingestion and canonical promotion.
- This app reads only `openfooty.v_prediction_*` views through `OPENFOOTY_APP_READONLY_DATABASE_URL`. It decides readiness, scores V1/V2, maps scores to probabilities, stores immutable stage records and evaluates outcomes.
- The app never reads staging tables, writes to Neon, or rewrites canonical identities.

## Persistent artifacts

- Stage store: `data/prediction-stages.sqlite3` (gitignored; local fallback only).
- Default mapping: `data/probability-mapping-v1.json` (`pm:v1:afe4b3f41f1a`).
- Candidates, not activated: `data/probability-mapping-v2.json`, `data/probability-mapping-v2-tactical.json`.
- Optional dynamic state: `data/dynamic-team-strength.json` (inactive experiment).
- Keep app-owned artifacts under `data/`, never `/tmp`. Provider snapshots are not an app input.

## Forecast stages

- One fixture gets separate `early`, `updated` and `final` records.
- A blocked stage is not saved, so the previous forecast remains the latest.
- The final stage needs eleven confirmed starters for both teams.
- The frozen mapping stays the default so every stage is comparable.

## Commands

```bash
pip install -e /workspace/repos/engine -r requirements-dev.txt
python -m pytest -q --ignore=test_app_default_settings.py --ignore=test_streamlit_app_smoke.py
python scripts/run_prediction_stage.py --package <package> --stage early \
  --predicted-at <iso> --store data/prediction-stages.sqlite3 \
  --mapping data/probability-mapping-v1.json
python scripts/run_prediction_stage.py --package <package> --stage early \
  --predicted-at <iso> --database-url "$DATABASE_URL" \
  --mapping data/probability-mapping-v1.json
```

`--database-url` writes to PostgreSQL (`prediction_stages`) and is the production
path. `--store` is the offline SQLite path. Both enforce the same immutability
rules through `prediction_stage_store.validate_stage_record`.

Stage timestamps are compared as parsed datetimes, never as text: `…Z` and
`…+00:00` name the same instant and sort differently as strings. `utc_moment`
parses, `canonical_utc_timestamp` writes one spelling, and `chronological`
orders loaded rows. A timestamp without an offset is rejected.

See `docs/PREDICTION_STAGE_RUNBOOK.md` for the package, stage, ledger and post-match commands.

## Dynamic state (experimental)

- Engine: `scripts/build_dynamic_team_strength.py` in the engine repo builds a timestamped snapshot from the persistent data. The model is a football-adapted Poisson state-space estimator with a Laplace/EKF update.
- App: `dynamic_state.py` validates the version, content hash, freshness and uncertainty, and builds a comparison block. The static forecast is preserved; the dynamic input is not activated.
- Evaluation: `scripts/evaluate_dynamic_vs_static.py`. On 670 matches the dynamic model had 48.36% accuracy but worse Brier (0.645315 vs 0.625807) and log loss (1.075793 vs 1.038409), so the static model remains the better probability model.

## UI

- Prediction Lab: `pages/2_Prediction_Lab.py`, helpers in `prediction_lab_data.py`.
- Screens: upcoming fixtures, fixture prediction, prediction history, performance dashboard, data health.
- History source: PostgreSQL (`prediction_stage_postgres`) when `DATABASE_URL` is set; the SQLite store is a local-development fallback only.
- Performance and data health read the retained `prediction_ledger` through `prediction_storage`; no provider snapshot or free-text path input is used.
- All Lab paths resolve through `prediction_lab_data.resolve_data_path` and must stay inside `data/`.

## Runtime surface

- `app.py` is the entry point: startup-error capture, a redacting log handler, then `openfooty_neon_picker_ui.render_openfooty_neon_picker(st)`. The legacy GitHub-workflow client and picker have been deleted.
- `openfooty_neon_reader.py` is the only database query layer. It reads `openfooty.v_prediction_*` only, forces read-only transactions and uses a bounded timeout.
- `openfooty_neon_cache.py` keeps a 60-second per-session TTL cache keyed by a SHA-256 database fingerprint, never by the raw URL. Failed reads are not cached; the refresh button clears the cache.
- `openfooty_contract_drift.py` compares `information_schema.columns` for every `openfooty.v_prediction_*` view with the app contract. Missing columns or type changes fail; extra columns warn. `deployment_smoke_check.py` runs it when `OPENFOOTY_APP_READONLY_DATABASE_URL` is set.
- `pages/2_Prediction_Lab.py` loads forecast history and ledger evaluation from PostgreSQL when `DATABASE_URL` is configured. Without it, the page says so and falls back to the local SQLite path. Performance metrics are hidden while the verified sample is below 30; per-competition metrics use the same gate and error attribution cites saved flags.
- `prediction_evaluation.load_openfooty_ledger_rows` joins app stages to `openfooty.v_prediction_results` on the canonical fixture UUID; see `docs/PREDICTION_LEDGER_CONTRACT.md`.
- `prediction_storage` rejects a second active forecast for the same `(fixture_id, stage)` unless the replacement sets `supersedes_record_id` and a later `predicted_at`. `scripts/backfill_ledger_duplicates.py` plans from `DATABASE_URL` or `--csv`, and `--apply` writes the marker without deleting rows.
- Database connections go through `database_connection.connect`, which retries transient `OperationalError` three times and requires TLS for non-local hosts.
- Schema DDL lives in `schema_migrations.py`; the stores import it and `scripts/apply_schema_migrations.py` applies and records versions. See `docs/DATABASE_MIGRATIONS.md`.
- `utc_time.as_utc` is the one UTC parsing rule for UI helpers (`pages/2`, `pages/3`, the picker). A `*_utc` value without an offset is read as UTC; returning it naive raises `TypeError` mid-render.
- `build_info.BUILD_TAG` is the single deployment build tag: `app.py` renders it as the caption and the readiness payload carries it, so the probe can tie a heartbeat to the build that produced it.
- `app.py` also writes a readiness heartbeat to `reports/deployment_readiness/latest.json` (`status: ready` after a full render, `startup_error` with the redacted traceback on the guard path) with stdlib resource metrics. `deployment_health_probe.combine_probe_and_readiness` turns that plus the runtime log into `running` / `degraded` / `reachable_unverified` / `unreachable` for the 30-minute verification workflow. See `docs/operations/P3_PRODUCTION_RELIABILITY.md`.
- Runtime error logs are committed to `reports/streamlit_runtime_logs/archive`. `report_retention.py` keeps the 50 newest and prunes at most 10 per upload. Retained historical crosswalk audit archives are capped at the 20 newest by commit, not by the API. See `docs/REPORT_RETENTION.md`.

## Retired provider boundary

- Football-provider clients, adapters, pipelines, tests, workflows and provider-era docs are deleted. The app is a pure Neon read-model consumer.
- `tests/test_no_retired_provider_modules.py` rejects provider files, imports and credentials. `tests/test_runtime_import_surface.py` imports the runtime path and rejects retired namespaces.
- Historical prediction ledgers and retained report JSON keep provider labels for data compatibility. Those labels are not clients.

## Known test state

- The full suite passes under pytest: 1327 tests, 4 skipped (the engine checkout is absent for some), 454 subtests. CI runs `python -m pytest -q`, which collects the `unittest.TestCase` classes and the module-level test functions that `unittest discover` skipped.
- `unittest discover` passes 1294 tests with 2 skips. `deployment_smoke_check.py` passes all 88 import/symbol checks.
- The security workflow audits `requirements.txt` and `requirements-dev.txt`. It currently fails on `pillow 13.0.0` (`CVE-2026-137940`) with no fixed release; `main` fails identically, so it is an upstream advisory, not a repository defect.
