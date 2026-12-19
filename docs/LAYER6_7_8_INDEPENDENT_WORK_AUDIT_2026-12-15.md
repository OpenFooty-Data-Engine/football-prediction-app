# Layer 6–8 independent-work audit — 2026-12-15

**Verified commit:** `1c21491678705f800be6fc0732114578617f6dd3` (`main`, merge of PR #1016)
**Scope:** application Interface/UX (Layer 6), testing/security/reliability (Layer 7), deployment/production readiness (Layer 8)
**Purpose:** replace the last recorded layer statuses with a fresh, evidence-based inventory, and split each outstanding item into immediately executable work versus work that waits on the data pipeline.

The inventory sections below describe the repository as found; the implementation update records what changed afterwards. Every claim cites a file, a line, a test run or a workflow run.

---

## Implementation update — 2026-12-15

The first batch of independent work was implemented directly after this inventory.

| Item | Change | Verification |
|------|--------|--------------|
| B1 | `render_openfooty_picker` accepts an injected `token` and `client_factory`; `tests/test_openfooty_picker_ui.py` renders the configured path with a fake client | 6 rendered-path tests pass |
| B2 | Loading indicators around the three blocking client calls | covered by the refresh and inspect tests |
| B6 | Real read-only ledger and feature-snapshot monitors, plus a daily workflow | 18 monitor tests pass |
| B7 | `deployment_smoke_check.py` imports 13 live `openfooty_*` modules and symbol-checks 7 of them; `test_deployment_smoke_check.py` guards the coverage | smoke check 141/141 |
| B9 | `.github/dependabot.yml` and `.github/workflows/security-scan.yml` (`pip-audit`, `contents: read`) | `pip-audit -r requirements.txt` reports no known vulnerabilities |
| B10 | `database_connection.connect` retries transient `OperationalError` and enforces TLS; `provider_data_storage` uses it with `verify-full` and the CA certificate | retry, TLS and override tests pass |
| B13 | Deleted the legacy UI: `app.py` 4,559 → 139 lines; removed `automated_prediction_run.py` and its test, which existed only to drive the deleted widgets | AppTest boot test and picker tests pass |
| B14 | Forecast history moved to PostgreSQL (`prediction_stage_postgres`); the Lab, stage writer and error classifier read or write it | 14 stage-store tests pass |
| B8 | `.streamlit/config.toml` (headless, CORS/XSRF enabled); the devcontainer no longer disables transport protection | config test asserts both settings and the absence of the flags |
| B11a | Bounded retention for `reports/streamlit_runtime_logs`: keep 50, prune at most 10 per upload, dry-run script | 11 retention tests pass; audit reports untouched |
| B11b | Capped `reports/free_fixture_crosswalk_audit/archive` at the 20 newest archives plus `latest.json`; 124 superseded files removed | `reports/` drops from 133 MB to 59 MB; crosswalk tests pass |
| B14 | Ordered schema migrations with a version table and a dry-run runner; stores import the shared DDL | 11 migration tests pass; stores still create tables on first use |
| B15 | Layer 6 UI pass: dashboard shell, catalogue filters, empty states, fixture deep links | 13 new UI tests; 2241 total pass |

Findings 6.1 (documented monitor did not exist), 6.2 (smoke check validated dead code), 6.5 (no live UI tests) and 6.6 (empty Prediction Lab) are closed. Findings 6.3 and 6.4 remain open.

Full suite after the changes: 2210 tests pass, 4 skipped, 595 subtests pass (pytest).

---

## 1. Method

- Cloned `main` at the commit above and inspected the runtime entry point, UI modules, storage modules, workflows and operations docs.
- Installed the pinned `requirements.txt` and ran the CI command `python -m unittest discover`.
- Queried GitHub Actions run history for `main` and inspected the logs of the most recent failing scheduled workflow.
- Probed the documented Streamlit deployment URL read-only.

Result of the test run:

```
Ran 2087 tests in 49.542s
OK (skipped=2)
```

The two skips are the engine-checkout-dependent cases in `tests/test_component_difference_leakage.py:242`.

---

## 2. What the fresh audit changes about the recorded status

Four corrections matter more than the item-by-item list.

### 2.1 The recorded test state is stale

`AGENTS.md` records "five pre-existing failures". At this commit the full suite passes: 2087 tests, 0 failures, 2 skips. The recorded state should be replaced.

### 2.2 The production UI is not the UI in `app.py`

`app.py` is 4,559 lines and contains prediction dashboards, ledger views, performance charts, provider controls and diagnostic panels. Almost none of it runs in production.

`app.py:159` sets `openfooty_main_picker_mode = True`; `app.py:163-169` renders `render_openfooty_picker(st)`, prints an informational message, then calls `st.stop()`.

The live surface is therefore:

- `openfooty_picker_ui.py` — the read-only OpenFooty catalogue, evidence and gate view;
- `pages/2_Prediction_Lab.py` — a separate multipage entry that reads a local SQLite stage store.

Everything below `app.py:169` is unreachable at runtime. Any Layer 6 work done there is invisible to users, and any Layer 7 test of it tests dead code. This is the single most important finding for planning.

### 2.3 Most data-bearing Layer 6 screens are not independent of the pipeline

The Prediction Lab can render probabilities, component scores, explanations and history, but only from an engine evidence package consumed offline by `scripts/run_prediction_stage.py` into `data/prediction-stages.sqlite3`.

That file is gitignored (`.gitignore:4`) and the deployment target is Streamlit Community Cloud, whose filesystem is ephemeral. In production the Lab therefore has no records to show. The live picker cannot produce predictions either: `openfooty_prediction_gate` blocks the standard prediction action until the engine supplies the approved model-component score vector (documented in `docs/verification/APP_V2_PREDICTION_CONTRACT_AUDIT.md`).

So "build the complete user-facing application with simulated data" is only partly true. Shell, navigation, filtering, mobile layout and loading/error states are independent. Screens whose content is a forecast, a confidence value, an explanation or measured performance are not.

### 2.4 Layer numbering is overloaded in this repository

This audit uses the project-layer meaning confirmed by `docs/LAYER10_STATUS_REPORT_2026-11-15.md:60` ("Layer 6 — Application Interface and UX").

`docs/verification/ENGINE_READINESS_BRIDGE_REFRESH_2026-12-01.md` uses "Layer 6/7/8" for engine evidence domains (standings, match statistics, player availability). The two schemes are unrelated and will keep causing confusion unless qualified in every issue title.

---

## 3. Layer 6 — Interface and UX

| # | Item | Status | Evidence | Independent now? |
|---|------|--------|----------|------------------|
| 6.1 | Prediction dashboard | **Partial** | `app.py` now opens with a status line (token configured, fixtures loaded, selectable count), a link to the Prediction Lab and an explanation of the three surfaces. The live prediction view still needs the engine score vector. | Shell done; live forecast still needs engine output |
| 6.2 | Fixture browsing and filtering | **Done, minus pagination** | Engine-side team search and horizon, plus viewer-side competition filter, team filter, selectable-only toggle and four sort orders (`picker_filters.py`, rendered above the table). A `Showing X of Y` count and an empty state explain when filters exclude everything. No pagination yet. | Done |
| 6.3 | Prediction detail pages | **Partial** | One fixture selector now drives every Lab tab and the URL keeps it (`?fixture=`), so a forecast has a shareable link (`pages/2_Prediction_Lab.py`). Still a single page, not a route per fixture. | Deep links done; separate routes not needed yet |
| 6.4 | Display confidence and uncertainty | **Absent in live path** | No confidence field rendered by the picker. Dynamic-state uncertainty exists only in `pages/2_Prediction_Lab.py:146-179`, and its input file is gitignored. | No — needs calibrated model output |
| 6.5 | Prediction explanations | **Partial, offline only** | Explanations are generated in `prediction_evidence_consumer.py:427-465` and rendered at `pages/2_Prediction_Lab.py:136-137`. The live picker never shows them. | No — needs package at runtime |
| 6.6 | Historical prediction tracking | **Partial, dead in production** | History tab at `pages/2_Prediction_Lab.py:181-219`, backed by local SQLite (`prediction_lab_data.py:18-26`). Store absent on Streamlit Cloud. | No — needs durable stage storage |
| 6.7 | Team comparison interface | **Absent** | The picker shows a per-fixture home/away split table (`openfooty_picker_ui.py:411-450`), not a two-team comparison view. | Yes, for the selected fixture's evidence |
| 6.8 | Competition selection | **Done as a filter** | The readiness table remains, and a Competition selector now filters the catalogue by `competition_id` (`picker_filters.competition_options`). Season is still display-only. | Done for competition; season filtering not exposed |
| 6.9 | Prediction performance dashboard | **Dead / offline only** | `app.py:4270-4445` unreachable; Prediction Lab performance tab (`pages/2_Prediction_Lab.py:220-252`) needs `data/espn_snapshot_*` which is gitignored. | No — needs settled results + evaluation dataset |
| 6.10 | Mobile-first interface | **Partial** | The catalogue table now leads with Home / Away / Kickoff, drops the long fixture UUID, and the filter controls sit in two-column rows that stack on narrow screens. Prediction Lab stays `layout="centered"`. The app shell is still `layout="wide"`. | Further polish possible |
| 6.11 | Error states and loading indicators | **Partial** | Fail-closed `st.error`/`st.warning` paths throughout the picker, and the three blocking calls do run inside `st.spinner` (the earlier claim that none existed was wrong). New empty states explain when filters exclude every fixture or when nothing in view is selectable. | Remaining gap: no retry button on a failed catalogue call |

### Layer 6 conclusion

The genuinely independent Layer 6 backlog is smaller than the recorded plan implies: competition filtering (6.2, 6.8), mobile layout (6.10), loading states (6.11) and a team-comparison view over already-returned evidence (6.7). Everything that displays a forecast depends on Track A plus durable storage.

---

## 4. Layer 7 — Testing, security and reliability

| # | Item | Status | Evidence |
|---|------|--------|----------|
| 7.1 | Comprehensive unit tests | **Strong, with named gaps** | 2087 passing tests. 13 non-test modules are not referenced by any test, including `openfooty_picker_ui` (the live UI), `openfooty_v2_contract`, `prediction_integrity_monitor` and `prediction_ledger_integrity_monitor`. |
| 7.2 | Integration tests | **Partial** | Contract, client, gate and evidence tests exist (`tests/test_openfooty_client.py`, `tests/test_openfooty_v3_contract.py`, `tests/test_openfooty_prediction_gate.py`). No test drives the picker's render path against a fake engine response. |
| 7.3 | End-to-end tests | **Partial, offline by design** | `tests/test_pipeline_end_to_end.py` pins package → stages → evaluation on a fixture. No live end-to-end run exists, and that is intentional. |
| 7.4 | Prediction calculation validation | **Strong** | V1 conformance, frozen and ordered probability mappings, stage settlement and error taxonomy all have dedicated tests (`test_v1_spec_conformance.py`, `test_probability_mapping*.py`, `test_prediction_stage_settlement.py`). |
| 7.5 | Authentication and authorization | **Platform-level only** | The deployment returns `303` to `share.streamlit.io/-/auth/app`, so Streamlit Cloud enforces authentication. The app itself has no login, roles or per-user authorization. Acceptable for a read-only owner-operated app; required before any write path. |
| 7.6 | Secrets management | **Partial** | `st.secrets` usage and a redaction helper (`app.py:28-42`) cover startup logs. No secret scanning, no rotation policy, no least-privilege inventory in CI. |
| 7.7 | Database security | **Partial** | SQL is parameterized; the only interpolated table names come from a fixed allowlist (`football_repository.py:195-210`) and the provider filter is a constant (`provider_data_storage.py:784-789`). `connect_timeout=10` is set. There is no `sslmode` enforcement and no documented least-privilege role. All DB code is unreachable in the live read-only mode. |
| 7.8 | Input validation | **Strong** | Request validation in `openfooty_client.py:102-118`, artifact host and size checks (`:218-270`), schema validation via `openfooty_v2_contract` / `openfooty_v3_contract`. |
| 7.9 | Error recovery | **Partial** | Fail-closed is consistent. `database_connection.connect` now retries transient connection failures three times and enforces TLS, and the provider storage path uses it. `prediction_storage` and `tipmaster_storage` still call `psycopg.connect` directly. |
| 7.10 | API timeout handling | **Strong** | `timeout_seconds=20` per request, bounded polling, explicit timeout error (`openfooty_client.py:82-199`). Weakness is presentation, not behaviour: no progress feedback during the 180 s wait. |
| 7.11 | Duplicate prediction prevention | **Strong** | `UNIQUE (fixture_id, stage)` plus a content hash and immutable-conflict error (`prediction_stage_store.py:38`, `:65-157`); ledger primary key with merge-on-upsert (`prediction_storage.py:32-46`). |
| 7.12 | Data corruption protection | **Partial** | Hash chain verification exists (`prediction_stage_store.py:180`). The ledger and feature-snapshot monitors now run real read-only checks in a daily workflow. The stage store still has no scheduled verification. |
| 7.13 | Regression testing | **Strong** | `.github/workflows/tests.yml` runs compile, the full suite and the smoke check on every PR and push to `main`, with `contents: read`. |
| 7.14 | Failure simulation | **Partial** | Artifact tampering, contract mismatch, wrong request ID, blocked gate and duplicate-stage cases are covered. Missing: client timeout, network drop mid-poll, malformed catalogue, and UI failure rendering. |

### Layer 7 conclusion

The core reliability posture is stronger than recorded. The real gaps are concentrated and cheap to close: tests for the live UI, real integrity monitors, smoke-check coverage of the live import path, and DB retry behaviour. Two tests also give false confidence — `test_app_default_settings.py` and `tests/test_streamlit_app_smoke.py` assert that provider controls are absent, but they run with no `OPENFOOTY_GITHUB_TOKEN`, so `render_openfooty_picker` returns after the info message and never renders the configured UI.

---

## 5. Layer 8 — Deployment and production readiness

| # | Item | Status | Evidence |
|---|------|--------|----------|
| 8.1 | Production configuration | **Partial** | Versioned pins in `config/` and `requirements.txt`. `.streamlit/config.toml` now sets headless mode and keeps CORS and XSRF protection enabled. |
| 8.2 | Application health checks | **Partial — blind spot** | `deployment_health_probe.py` plus `.github/workflows/streamlit-deployment-verification.yml` (every 30 min). The deployed `/_stcore/health` itself redirects to auth, so the workflow reports `protected_reachable` and passes without proving the Streamlit script executes. |
| 8.3 | Database connection resilience | **Partial** | `database_connection.connect` retries transient `OperationalError` three times and requires TLS for remote hosts. `provider_data_storage`, `prediction_storage` and `tipmaster_storage` use it. There is still no connection pool. |
| 8.4 | Deployment automation | **Partial** | Streamlit Cloud git integration plus verification. No deploy trigger, no rollback path, no release version endpoint. Branch protection could not be verified (API returned `403` for this token); `docs/DEPLOYMENT_AUTOMATION.md` states `main` was unprotected when the automation was added. |
| 8.5 | Logging and error reporting | **Partial — bounded for runtime logs** | Redacted runtime traces upload to the repository through the contents API (`app.py:45-105`). Retention keeps the 50 newest `streamlit_runtime_logs` archives and deletes at most 10 older ones per upload (`report_retention.py`). The crosswalk audit archive is capped at the 20 newest runs, taking `reports/` from 133 MB to 59 MB. `print()` still appears in ~98 modules. |
| 8.6 | Resource monitoring | **Absent** | No CPU/memory/latency metrics, no thresholds, no alerting beyond workflow pass/fail. |
| 8.7 | Backup and recovery | **Absent** | No backup job, no restore procedure, no tested recovery objective for the ledger or provider databases. |
| 8.8 | Database migration management | **Absent** | Schema is created with `CREATE TABLE IF NOT EXISTS` only (`prediction_storage.py:19-26`, `prediction_stage_store.py:27-39`). No version table, no ordered migrations. |
| 8.9 | Environment separation | **Partial** | One configuration and one deployment. The devcontainer no longer disables CORS or XSRF (`devcontainer.json:22`). |
| 8.10 | Application restart recovery | **Partial** | The UI is stateless. Forecast history now survives a restart through PostgreSQL; the SQLite store remains a local fallback. |
| 8.11 | Production security checks | **Partial** | CI uses `contents: read`; Dependabot, `pip-audit` and dependency review are in place, and `SECURITY.md` documents the disclosure path and existing controls. Missing: secret scanning, branch-protection enforcement evidence. |

### Layer 8 conclusion

Deployment is real but thin: one platform, one verification workflow, no operational safety net. The most valuable work is not "more deployment" but closing the blind spots — an app-level health signal, DB retry, bounded log retention, and a migration/backup story before any durable prediction data exists.

---

## 6. Defects found during the audit

These are concrete, current and independent of the data pipeline.

### 6.1 Documented monitor does not exist — closed

`docs/operations/PREDICTION_LEDGER_MONITOR_COMPOSITION_2026-12-06.md:14` and `..._COMPARISON_2026-12-06.md:7` described `.github/workflows/prediction-ledger-integrity-monitor.yml` and `test_prediction_ledger_integrity_monitor.py`. Neither file existed at the time of the audit, and the two monitor scripts were placeholders. The workflow now exists, the ledger monitor performs a real read-only audit (stable IDs, JSON-safe payloads, probability sums), and the feature-snapshot monitor validates the before-kickoff invariants. Tests live in `tests/test_prediction_ledger_integrity_monitor.py` and `tests/test_prediction_integrity_monitor.py`.

### 6.2 Smoke check validates dead code — closed

Before the fix, `deployment_smoke_check.py:16-60` imported 44 legacy modules and checked symbols in 23 of them, but no `openfooty_*` module. The live entry path — `openfooty_client`, `openfooty_prediction_gate`, `openfooty_picker_ui`, `openfooty_evidence_snapshot` — was not smoke-tested, even though a failure there is exactly what produces the startup-error screen. It now covers 13 live modules and symbol-checks 7 of them.

### 6.3 Scheduled audit is failing on `main`

Run `49388084868` (`Read-only Layer 2 real-history parity audit`, 2026-12-14) failed at the comparison step with `OperationalError`, after the credential-presence check passed. The provider storage path now retries transient `OperationalError` three times through `database_connection.connect`, so a transient failure no longer ends the run immediately. The next scheduled run will show whether that was the whole cause; the failure is still only visible in Actions.

### 6.4 Production health check cannot detect a broken app

Because `/_stcore/health` is behind authentication, the 30-minute verification classifies the deployment as `protected_reachable` and exits successfully. A crashed or misconfigured Streamlit script would look identical.

### 6.5 UI test coverage is effectively zero — closed

Before the fix, `openfooty_picker_ui.py` had no test reference and the two AppTest tests exercised only the no-token branch. The configured path — catalogue table, selection, evidence, gate — had never been rendered under test. `tests/test_openfooty_picker_ui.py` now renders all of it with a fake client.

### 6.6 Prediction Lab is empty in production by construction — closed

`pages/2_Prediction_Lab.py` defaulted to `data/prediction-stages.sqlite3`, which is gitignored and ephemeral on Streamlit Cloud. Forecast history now loads from PostgreSQL (`prediction_stage_postgres`) whenever `DATABASE_URL` is configured. The SQLite path remains an explicit local-development fallback, and the page states which source it used. The performance tab still depends on evaluation dataset files, which is Track A work.

---

## 7. Immediately executable backlog

Ordered by value per unit of effort. None of these require the engine, provider collection or a live fixture.

| ID | Work | Acceptance |
|----|------|-----------|
| B1 | Make the live picker testable: inject the client, split rendering from dispatch, add AppTest coverage for unconfigured, success, empty, gate-blocked and client-error paths | `openfooty_picker_ui` is imported by tests; five rendered-path tests pass |
| B2 | Add progress/loading states around the three 180 s client calls; show the workflow stage being awaited | No picker action blocks without visible status; test asserts the spinner path |
| B3 | Add competition/season filtering and an explicit empty-state to the catalogue, using the IDs already present in each row | Filter reduces rows deterministically; test covers zero-match filter |
| B4 | Mobile pass on the live picker: replace wide tables with stacked cards on narrow viewports, keep `layout` consistent | Manual check at 390 px width; no horizontal scroll on primary views |
| B5 | Team comparison view from the selected fixture's home/away evidence | Side-by-side view renders from the existing response; test covers missing history |
| B6 | Replace the two placeholder integrity monitors with real read-only checks and wire them into a scheduled workflow | No `Placeholder` string; tests cover pass, corruption and DB-unavailable paths |
| B7 | Extend `deployment_smoke_check.py` to import and symbol-check the live `openfooty_*` modules | Smoke check fails if any live module or symbol is missing |
| B8 | Add `.streamlit/config.toml` with production-safe server settings; remove `enableXsrfProtection false` from the devcontainer | Config committed; devcontainer flags corrected |
| B9 | Add dependency and secret scanning as read-only CI (Dependabot or `pip-audit`, plus a secret scanner) | New workflow runs on PR and `main` with `contents: read` |
| B10 | Add bounded retry/backoff and `sslmode` enforcement to the DB layer | Transient `OperationalError` retried three times; remote URLs without `sslmode` get `require`; tests use a fake connector |
| B11 | **Retention done** (`docs/REPORT_RETENTION.md`). Remaining: replace `print()` with structured logging | One logging configuration; `print()` removed from the app path |
| B12 | Add resource metrics and an app-level readiness marker that the deployment probe can verify without a session | Probe distinguishes "running" from "reachable"; metrics exposed |

B1, B2, B7, B8 and B9 are the highest-value first batch: they are small, they close known blind spots, and they do not depend on any Track A work.

---

## 8. Backend-dependent backlog

| Work | Waits on |
|------|----------|
| Prediction dashboard, detail view, confidence and uncertainty display | Engine emitting the approved model-component score vector; gate opening |
| Runtime bridge from the engine response to `prediction_evidence_package` | Track A contract completion plus a package builder in the app |
| History and performance screens with real data | Durable stage storage (Track C) plus settled results and the evaluation dataset |
| Competition selection across the full catalogue | Engine canonical competition/season mapping coverage |
| Live end-to-end acceptance | An authorised live fixture run; deliberately excluded from routine work |

The design constraint from the recorded plan still holds and should be kept: build the UI against documented contracts, not against provider internals. But the audit adds a second constraint — do not build data-bearing screens on the local SQLite store and call them delivered.

---

## 9. Recommended sequencing

1. **Week 1 — close blind spots.** B1, B2, B7 and B9 are done; B8 remains. These are independent, small and make the live path observable.
2. **Week 2 — reliability.** B6 is done and B10 covers the connection layer. B11 remains; it also affects the red scheduled audit.
3. **Week 3 — UX depth.** B3, B4, B5.
4. **After the contract lands.** Data-bearing screens, durable stage storage and performance views.

Layer 8 items 8.7 (backup) and 8.8 (migrations) should be scheduled before the first durable prediction record is written, not after.

---

## 10. Corrections to the recorded plan

- "Layer 6 can start immediately with simulated data" — only the shell, filtering, mobile and loading work is independent. Forecast-bearing screens are blocked, and demo-only screens risk being built twice.
- "Layer 7 is mostly independent using fixtures" — true for logic, false for the UI. The live UI has no tests; start there.
- "Layer 8 can progress independently" — partly. Backup, migrations and environment separation need database access and platform administration; the health check needs an authenticated signal to be meaningful.
- "Do not wait for Layer 12" — correct, and the same applies to Layers 10 and 11. None of the items above require provider identity work.
- Do not extend the unreachable UI in `app.py`. Either delete it or route it behind an explicit flag before adding to it.

---

## Appendix — commands used

```bash
git clone https://github.com/OpenFooty-Data-Engine/football-prediction-app.git
python -m pip install -r requirements.txt
python -m unittest discover            # Ran 2087 tests ... OK (skipped=2)
python deployment_smoke_check.py       # passed; legacy modules only
curl https://<app>.streamlit.app/_stcore/health   # 303 -> share.streamlit.io auth
gh api repos/.../actions/runs/49388084868/jobs    # OperationalError, incomplete
```
