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
python -m pytest -q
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

Stage timestamps are compared as parsed datetimes, never as text. `…Z` and
`…+00:00` are the same instant, so text equality reported a reschedule that
never happened; and a non-UTC offset sorts after `Z` for the same wall clock
(`13:00+01:00` is 12:00 UTC), so text order can invert real order — it did let
an earlier stage through. `utc_moment` parses, `canonical_utc_timestamp` writes
one spelling, and `chronological` orders loaded rows. A timestamp without an
offset is rejected.

See `docs/PREDICTION_STAGE_RUNBOOK.md` for the package, stage, ledger and post-match commands.

`ai-provider-runtime-smoke.yml` runs `scripts/provider_runtime_smoke_test.py` on the exact production NVIDIA/Gemini routes, and `ai-provider-live-smoke.yml` runs `scripts/provider_model_qualification.py`. Both need `NVIDIA_API_KEY` and `GEMINI_API_KEY`, print no credentials, and touch no football data. Use them when an agent run fails on a provider error and you need to tell a bad key from a retired model.

## Dynamic state (experimental)

- Engine: `scripts/build_dynamic_team_strength.py` in the engine repo builds a timestamped snapshot from the persistent data. The model is a football-adapted Poisson state-space estimator with a Laplace/EKF update.
- App: `dynamic_state.py` validates the version, content hash, freshness and uncertainty, and builds a comparison block. The static forecast is preserved; the dynamic input is not activated.
- Evaluation: `scripts/evaluate_dynamic_vs_static.py`. On 670 matches the dynamic model had 48.36% accuracy but worse Brier (0.645315 vs 0.625807) and log loss (1.075793 vs 1.038409), so the static model remains the better probability model.

## UI

- One registry, four workspaces: `navigation_registry.py` declares every
  destination (key, file, title, stable URL, workspace, description, keywords).
  `app.py` builds `st.navigation` from it, and the sidebar, the phone dock's
  "More" sheet, breadcrumbs and global search all read the same registry, so a
  page cannot exist in one place and be missing from another. `/` stays the
  dashboard and the original seven URLs (`/Prediction_Lab`, `/OpenFooty_Data`,
  `/Upcoming_Fixtures`, …) are unchanged. Workspaces: Explore (Dashboard,
  Fixtures, Match Centre, Teams, Competitions, Calendar, OpenFooty Data), Predict
  (Prediction Lab, Prediction History), Evaluate (Model Performance, Model
  Comparison), System (Search, System Information).
- Page files live in `views/`, never `pages/`: a `pages/` directory is Streamlit's
  own router, so a deep link would run the page file without `app.py` and lose the
  startup guard, the build footer and the workspace navigation. `app.py` is the
  only router (`st.navigation` from the registry) and
  `tests/test_single_entrypoint_routing.py` fails if `pages/` returns.
- Pages hold product copy only: `views/0_Dashboard.py`, `1_Upcoming_Fixtures`,
  `2_Prediction_Lab`, `3_OpenFooty_Data`, `4_Prediction_History`,
  `5_Model_Performance`, `6_System_Information`, `7_Match_Centre`, `8_Teams`,
  `9_Competitions`, `10_Calendar`, `11_Model_Comparison`, `12_Search`.
- `ui_team_data` derives records, form, home/away splits, head-to-head and team
  comparisons from `openfooty.v_prediction_results`; a match only counts when a
  verified scoreline exists, so a scheduled fixture is never a 0-0. Strength of
  schedule deliberately returns nothing: it is an Engine contract, and a locally
  invented rating would be a prediction the model never made.
- `ui_match_centre` decides, per section, whether the evidence is available,
  partial, missing, unknown or conflicting, and draws a formation only when the
  stored profile carries a formation and in-pitch positions. `/Match_Centre?fixture=`
  is the single fixture destination; pages link to it instead of building their
  own fixture pickers.
- `ui_pagination` owns cumulative card pagination (no card list may silently stop
  at a fixed limit); `ui_search` ranks and describes results; `ui_preferences`
  keeps recents, favourites and saved views in session state only (never in the
  canonical store); `ui_calendar` groups fixtures by local kick-off date;
  `ui_data_state` is the one vocabulary for missing/unknown/not-exposed/verified
  zero/conflicting/stale. Filter state is written to the URL by
  `ui_shared.publish_query`, so a filtered view is a link.
- Shared pieces live in modules, not in pages: `ui_theme` (design tokens, two
  themes, one `inject()`), `ui_shared` (viewer filters, Arrow-safe table, status
  phrases, refresh controls, `load_lab_snapshot`, `fixture_coverage`,
  `next_upcoming_fixture`), `ui_dashboard` and `ui_predictions` (cards, panels,
  pills, the forecast card and probability bars).
- "Upcoming" always means a kick-off from now to seven days from now (inclusive):
  `fixture_windows.is_upcoming` and `split_by_kickoff` are the only definitions,
  shared by the fixture-period filter, the dashboard tiles, the Data page and the
  legacy picker. A kick-off after the window is "later" and stays in the total;
  the next-fixture-to-watch card is deliberately unwindowed (nearest future
  kick-off).

## Design system

- Two themes, `night` (Stadium Night, default) and `day` (Daylight), defined as
  token dicts `TOKENS`/`DAY_TOKENS` in `ui_theme.py`. `build_css(theme)` bakes
  the chosen theme's variables into `:root`; component CSS reads `--of-*`
  variables only and never hard-codes a colour.
- Streamlit does **not** execute inline `<script>` tags inside `st.html` (verified
  on 1.69). The theme swap and the mobile-dock "More" sheet must not rely on
  JavaScript: the theme is applied server-side per rerun, and the dock uses a
  `<details>` element, not a script.
- Token keys are Python identifiers and become CSS variables with dashes
  (`surface_2` -> `--of-surface-2`); `_vars_block` does that conversion and every
  `var(--of-*)` must resolve in both themes. Shape tokens (`radius`, `radius_sm`)
  live in `_SHAPE_TOKENS` because they do not change per theme.
- Streamlit keeps its own dark base theme; the app cannot flip it per session.
  Native widgets are therefore restated from the tokens (alerts, selects, date
  input, expanders, buttons, metric cards, Material icons). The one exception is
  `st.dataframe`/`st.table`, which paint onto a canvas from the base theme and so
  stay dark in Daylight: restyle it only by replacing the widget with app HTML.
- `views/*.py` each call `inject(st, active="...", page_key="...")`; `active`
  names the dock item and `page_key` the registry entry recorded as a recent
  destination. Pages other than the dashboard render
  `breadcrumbs(breadcrumb_trail("<key>"))` first. Every page pins
  `layout="wide"`; the CSS constrains content width on desktop and goes full-width
  on phones, where a fixed bottom dock replaces the sidebar as the primary nav.
- Builders are pure HTML and unit-tested in `tests/test_theme_and_dock.py`;
  real-browser viewport checks (overflow, dock, theme switch) live in
  `tests/test_browser_viewports.py`, which skips cleanly when Playwright or a
  Chromium binary is unavailable.
- The Prediction Lab reads through `load_lab_snapshot`, which caches one read per
  session TTL, keeps a failure as its exception class, and skips the ledger read
  when the stage store could not be read (one unreachable host is asked once).
- Helpers for the Lab stay in `prediction_lab_data.py`; `ui_shared` resolves
  collaborator modules per call, so a module replaced in `sys.modules` is still
  the object the page reads.
- History source: PostgreSQL (`prediction_stage_postgres`) when `OPENFOOTY_PREDICTION_DATABASE_URL` is set; the SQLite store is a local-development fallback only. The legacy `DATABASE_URL` is accepted only from Streamlit Secrets, never from a host-injected environment variable.
- Performance and data health read the retained `prediction_ledger` through `prediction_storage`; ledger reads are SELECT-only and never create schema. No provider snapshot or free-text path input is used.
- All Lab paths resolve through `prediction_lab_data.resolve_data_path` and must stay inside `data/`.

## Runtime surface

- `app.py` is the entry point: startup-error capture, a redacting log handler, then `openfooty_neon_picker_ui.render_openfooty_neon_picker(st)`. The legacy GitHub-workflow client and picker have been deleted.
- `openfooty_neon_reader.py` is the only database query layer. It reads `openfooty.v_prediction_*` only, forces read-only transactions and uses a bounded timeout.
- `openfooty_neon_cache.py` keeps a 60-second per-session TTL cache keyed by a SHA-256 database fingerprint, never by the raw URL. Failed reads are not cached; the refresh button clears the cache.
- `openfooty_contract_drift.py` compares `information_schema.columns` for every `openfooty.v_prediction_*` view with the app contract. Missing columns or type changes fail; extra columns warn. `deployment_smoke_check.py` runs it when `OPENFOOTY_APP_READONLY_DATABASE_URL` is set.
- Production is the Render service `openfooty-football-prediction-app` (`https://openfooty-football-prediction-app.onrender.com`). The retired `*.streamlit.app` address is not a verification target: the workflow fails on it, and `deployment_smoke_check.py` reports `deployment_verified: false` unless it is given `--deployment-url` and that origin is the production one.
- The running commit is published at `/app/static/build.json` by `build_info.publish_build_identity`, called once by `start_server.py` before it `exec`s Streamlit — never by `app.py`, because a document published from a session left a freshly deployed instance unverifiable until someone opened the page. Publication is idempotent on one filesystem (a document already naming the commit is left alone, so two workers cannot race; Render's container filesystem starts empty, so a restart republishes the same commit with a new publication time) and atomic (`fsync` + `os.replace`), and on Render a process that cannot publish it exits instead of serving an unidentifiable release. `.streamlit/config.toml` keeps `server.enableStaticServing` on, and `static/.gitkeep` keeps the directory in the checkout because Streamlit registers the route when it boots. The Render start command must stay `python start_server.py`; running `streamlit run app.py` publishes nothing. `tests/test_build_identity_startup.py` pins the contract and `tests/test_build_identity_static.py` runs the hook with `static/` removed. The document carries identity only (commit, publication time, Python, environment) and an unexpected field makes the verifier reject it.
- `deployment_smoke_check.verify_release` is the only release decision: it compares full 40-character commits, ignores a short SHA, never follows a redirect, and fails closed with `verified`, `wrong_origin`, `unhealthy`, `identity_missing`, `identity_invalid`, `commit_mismatch` or `timeout`. The origin is defined once in `deployment_smoke_check.PRODUCTION_ORIGIN`; `OPENFOOTY_DEPLOYMENT_URL` may only repeat it.
- `streamlit-deployment-verification.yml` calls that verifier with `--expected-commit`, and opens the page once with Playwright when the identity is missing, because Streamlit publishes anything only inside a session.
- Render-specific settings are recorded in `docs/DEPLOYMENT_AUTOMATION.md`: health check path `/_stcore/health` (the same constant `deployment_smoke_check.HEALTH_PATH` probes), branch `main`, the three configuration names, and the verified fact that auto-deploy does not fire on this service: every deploy in its history carries `trigger: api`, so a merge has to be deployed through the API with its full commit pinned. A failed deploy leaves the previous commit serving traffic, so a green workflow or a passing health probe does not prove the new commit is live.
- `app_report_persistence.report_token` reads `GITHUB_REPORT_TOKEN` from Streamlit Secrets and then from the process environment: Streamlit reads secrets only from `.streamlit/secrets.toml`, which a container host never provides, so the readiness heartbeat could not be published on Render at all.
- `app._redact_runtime_trace` also redacts the values of the named secret environment variables, because all configuration arrives as environment variables on the current host.
- Every Prediction Lab read (`prediction_storage.load_prediction_ledger`, `ledger_store_state`, `prediction_stage_postgres` reads, `openfooty_neon_reader`) opens a read-only transaction. The production role holds INSERT/UPDATE/DELETE for the writer scripts, so read-only mode is what keeps a page render from writing; `tests/test_app_write_paths.py` pins both the transactions and the absence of write entry points in the UI surface.
- `views/2_Prediction_Lab.py` loads forecast history and ledger evaluation from PostgreSQL when `DATABASE_URL` is configured. Without it, the page says so and falls back to the local SQLite path. Performance metrics are hidden while the verified sample is below 30; per-competition metrics use the same gate and error attribution cites saved flags.
- `prediction_evaluation.load_openfooty_ledger_rows` joins app stages to `openfooty.v_prediction_results` on the canonical fixture UUID; see `docs/PREDICTION_LEDGER_CONTRACT.md`.
- `prediction_storage` rejects a second active forecast for the same `(fixture_id, stage)` unless the replacement sets `supersedes_record_id` and a later `predicted_at`. `scripts/backfill_ledger_duplicates.py` plans from `DATABASE_URL` or `--csv`, and `--apply` writes the marker without deleting rows.
- Database connections go through `database_connection.connect`, which retries transient `OperationalError` three times and requires TLS for non-local hosts.
- Schema DDL lives in `schema_migrations.py`; the stores import it and `scripts/apply_schema_migrations.py` applies and records versions. See `docs/DATABASE_MIGRATIONS.md`.
- `utc_time.as_utc` is the one UTC parsing rule for UI helpers (`views/2`, `views/3`, the picker). A `*_utc` value without an offset is read as UTC; returning it naive raises `TypeError` mid-render.
- `build_info.BUILD_TAG` is the single deployment build tag, derived from the host's commit variable (`RENDER_GIT_COMMIT`), never a hand-written date: `app.py` renders it as the caption and the readiness payload carries it plus a `build` block, so the probe can tie a heartbeat to the commit that produced it. `deployment_health_probe.classify_deployed_commit` compares that commit with the head of `main`.
- `openfooty_neon_reader.load_fixture_catalogue` bounds two kickoff cohorts (upcoming ascending, recent descending) under one row cap. A single ascending slice filled the cap with the season's oldest fixtures, so the Upcoming filter was empty on real data.
- `prediction_stage_store.validate_stage_record` also requires three-way probabilities in `[0, 1]` summing to 1 (tolerance 0.006, the same as `precomputed_prediction_batch`) and `predicted_at_utc` strictly before `kickoff_at_utc`. Both the SQLite and Postgres stores write through it, so a post-kickoff or unnormalised forecast cannot be persisted.
- `prediction_storage.ledger_store_state` separates an absent `prediction_ledger` table from an empty one; `load_prediction_ledger` still returns `[]` for both, so the page asks the state first and reports an unprovisioned ledger as a setup state rather than as zero performance.
- `openfooty_neon_picker_ui.numeric_column` gives each evidence `Value` column one dtype before `st.dataframe`. psycopg returns `NUMERIC` as `Decimal`, and mixing `Decimal`, `None` and text in one column raises an Arrow conversion error at render time.
- `.python-version` pins the deployed interpreter and the **Python runtime checks** CI job installs that same file. The **Python 3.11 checks** job name is part of the branch-protection contract and must not be renamed.
- `deployment_smoke_check` also publishes secondary resource telemetry: `load_readiness_artifact` and `summarize_resource_metrics` read the committed heartbeat, `resource_metrics_markdown` is the summary block, and `--metrics-summary` writes it without probing anything. The workflow runs that step with `if: always()` and `continue-on-error: true`. A missing heartbeat is reported as `not_published` / unavailable and never changes `release_verified`; `READINESS_MAX_AGE_MINUTES` only labels the block fresh or stale.
- `app.py` also writes a readiness heartbeat to `reports/deployment_readiness/latest.json` (`status: ready` after a full render, `startup_error` with the redacted traceback on the guard path) with stdlib resource metrics. That heartbeat is optional telemetry: the verification workflow decides with `deployment_smoke_check.verify_release`, whose only passing state is `verified`. The `running` / `degraded` / `reachable_unverified` / `unreachable` classifier in `deployment_health_probe.py` still describes the heartbeat path and is marked superseded in `docs/operations/P3_PRODUCTION_RELIABILITY.md`.
- Runtime error logs are committed to `reports/streamlit_runtime_logs/archive`. Every report family except those listed in `report_retention.EVIDENCE_REPORTS` keeps the 50 newest archives and prunes at most 10 per upload; without that cap one family reached 587 archives. Retained historical crosswalk audit archives are capped at the 20 newest by commit, not by the API. See `docs/REPORT_RETENTION.md`.

## Module boundary

Every root module belongs to exactly one bucket, and `tests/test_module_boundary.py`
recomputes the buckets from the import graph, so a module cannot drift between
them without the move being recorded in that file:

- **App (26 modules)** — reachable from `app.py` or `views/`. `ui_shared` holds what
  the fixture surfaces share: the viewer filters and sorting, the Arrow-safe
  display table, the readable status phrase, the refresh/clear controls and the
  Lab snapshot; `ui_theme` holds the design tokens and the one CSS injection.
- **Operations (17)** — reachable from `scripts/`, a `__main__` entry point or a
  workflow, but not from the app.
- **Contract-only (33)** — reachable only from tests or from each other. These
  encode the OpenFooty data contract (`openfooty_v2_contract`,
  `openfooty_v3_contract`, `openfooty_feature_bundle`, `openfooty_readiness`,
  `prediction_results`, `tvd`, …) and are deliberately not wired into the app:
  the runtime reads the versioned Neon views instead. They are not dead code.
- `form_analyzer` and `strength_analyzer` had no importer at all and were
  deleted. Anything else with no importer belongs in the contract-only list with
  a reason, or it should be deleted.

## Workflows

- 20 workflows. Six are dispatch-only operations tools, started by a human on purpose: the auto-merge gate, the two AI-provider smokes, the cloud-agent connectivity check, the read-only audit and the runner probe.
- `agent-evidence-review.yml` and `agent-independent-auditor.yml` are not duplicates: both run `scripts/agent_roles/pr_review.py` and differ only by `ROLE_MODE` (`evidence` / `auditor`) and by what they do afterwards.
- `ai-provider-live-smoke` qualifies live models; `ai-provider-runtime-smoke` checks the read-only production path. `cloud-ai-agent-connectivity` pings the runner; `cloud-ai-agent-runner-probe` proves the Blacksmith label boots. Neither pair is redundant.
- `tests/test_workflow_inventory.py` pins the workflow list and each first-level trigger. Adding a workflow or changing a trigger means editing that file in the same change.
- `cloud-ai-agent-runner-probe.yml` declared `workflow_dispatch` without the trailing colon, which made the event invalid so the probe never fired. Fixed.

## Report output

- `reports/` holds generated JSON. The app commits it through the GitHub API, not through `git`, so `.gitignore` lists `reports/*` and re-includes only the four families still produced: `competition_readiness`, `fixture_history`, `fixture_history_diagnostics` and `streamlit_runtime_logs`. Adding a family means adding a negation.
- The other thirty families were audit output from the deleted provider pipeline: 1427 files and 54 MB with no writer and no reader, so they are not tracked. The suite passed unchanged before and after removing them.
- Configuration precedence is environment, then `st.secrets`: `database_connection.environment_database_url()` reads only `OPENFOOTY_APP_READONLY_DATABASE_URL`, because a container host may set `DATABASE_URL` to a writable owner credential. Streamlit Community Cloud supplies secrets only; a container host supplies environment variables only, and `st.secrets` never sees those.
- `report_retention.py` prunes every family except `EVIDENCE_REPORTS` (`competition_readiness`, `fixture_history`, `fixture_history_diagnostics`). A pruned archive is still readable in git history; a family that must survive belongs in that tuple.
- `app_report_persistence.upload_report_to_github` writes the archive and `latest.json` in a single commit through the Git Data API, so the pair cannot diverge and one report costs one commit.

## Timestamps

- Two rules, both pinned by `tests/test_timestamp_policy.py`. Display code uses `utc_time.as_utc`, which reads a missing offset as UTC and turns junk into `None` so a page renders a dash. Contract code rejects: `utc_time.strict_utc` is the shared parser for the contract layer (the OpenFooty contract, readiness, SOS freshness, identity bridge, cross-source identity, unmatched report and engine readiness bridge all call it), and `prediction_stage_store.utc_moment`, `prediction_evidence_consumer._utc` and `prediction_ledger_integrity_monitor._timestamp` refuse a timestamp whose zone is unknown.
- Do not collapse one into the other. Coercing in a contract path reinterprets a stored forecast; rejecting in a display path crashes a render.

## Retired provider boundary

- Football-provider clients, adapters, pipelines, tests, workflows and provider-era docs are deleted. The app is a pure Neon read-model consumer.
- `tests/test_no_retired_provider_modules.py` rejects provider files, imports and credentials. `tests/test_runtime_import_surface.py` imports the runtime path and rejects retired namespaces.
- Historical prediction ledgers and retained report JSON keep provider labels for data compatibility. Those labels are not clients.

## Known test state

- Every test lives in `tests/`. The root `conftest.py` puts the repository on `sys.path`, so tests import application modules by name under pytest and `unittest discover` alike; a test that needs a repository file resolves it with `Path(__file__).resolve().parents[1]`.
- The full suite is exercised by pytest CI with coverage enforcement (82% application-code floor); it passes with 1668 tests, 4 skipped and 482 subtests, and application coverage measures 84%. `tests/test_mobile_layout.py` pins the 390x844 phone-layout regressions: no static tables, clipped navigation labels or overflowing tabs.
- `deployment_smoke_check.py` passes all 88 import/symbol checks. With `--deployment-url https://openfooty-football-prediction-app.onrender.com` it also probes the live health endpoint and reports `deployment_verified`; verified passing on 2026-12-15.
- `tests/test_openfooty_component_evidence_gate.py` pins the standard-prediction gate's consumption of the Engine's `model-component-evidence-v1` artefact: an approved, fixture-bound artefact clears the score block, and every shortfall keeps the action blocked with its reason. The audit behind that repair is `docs/AUDIT_2026-12-25_PREDICTION_PIPELINE.md`.
- The security workflow audits `requirements.txt` and `requirements-dev.txt`. It currently fails on `pillow 13.0.0` (`CVE-2026-137940`) with no fixed release; `main` fails identically, so it is an upstream advisory, not a repository defect.
