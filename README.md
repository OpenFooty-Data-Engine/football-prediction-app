# Football Prediction App

A Streamlit application whose sole football-data source is **OpenFooty-Data-Engine**.

## Data ownership boundary

- **OpenFooty-Data-Engine owns all football-provider integrations.** Provider credentials, source collection, provider reconciliation, canonicalization, data-quality checks and retained collection artifacts belong in the Engine repository.
- **football-prediction-app is an Engine consumer only.** The app reads only the Engine-owned `openfooty.v_prediction_*` views through a least-privilege Layerbase login. It never reads staging tables, canonical base tables, GitHub workflow artifacts or provider APIs.
- The app must not call Sportmonks, API-Football, API Ninjas, Highlightly, LiveScoreFootball, OpenScores or any other football provider directly. It must not contain provider API credentials or a provider-specific fallback path.
- If the Engine is unavailable, its snapshot is stale, or evidence is incomplete or mismatched, the app fails closed. It does not fall back to another provider or invent missing values.
- Retired football-provider clients, adapters, tests, workflows and provider-era documentation have been deleted. Historical prediction ledgers and retained report JSON remain as data; their provider labels are compatibility labels, not clients.

## Configure the Streamlit app

In Streamlit Community Cloud → App → Settings → Secrets, configure:

```toml
OPENFOOTY_APP_READONLY_DATABASE_URL = "YOUR_LAYERBASE_READ_ONLY_CONNECTION_STRING"
GITHUB_REPORT_TOKEN = "YOUR_APP_REPORT_ARCHIVE_TOKEN" # optional, for diagnostic report archival
```

Do not place football-provider API keys or the canonical/ingestion database URL in this app's secrets.

For a local run, copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and fill it in; that file is git-ignored.

The app reads the read-only URL from the environment first and from Streamlit
Secrets second, so the same image runs on Streamlit Community Cloud (secrets)
and on a container host such as Render (environment variables). Only
`OPENFOOTY_APP_READONLY_DATABASE_URL` is read from the environment: a host that
attaches its own database sets `DATABASE_URL` to a writable owner credential,
and the app must not pick that up by accident.

`OPENFOOTY_APP_READONLY_DATABASE_URL` must use the dedicated `openfooty_app_runtime` login against the canonical Layerbase `openfooty` database (read-only). That login inherits SELECT-only access to `openfooty.v_prediction_*` views through `openfooty_app_readonly`; it must not be replaced with the database owner or ingestion role. The app forces read-only transactions, TLS for remote connections, and a bounded query timeout. The picker and Data page are evidence browsers only; they do not create predictions or change the model gate. The post-merge audit confirms the canonical database is Layerbase; references to the retired Neon `rebuild-schema-dev` branch are historical.

The app does not need a GitHub workflow token. The Engine owns research and ingestion; the app only reads the Layerbase prediction views.

The Prediction Lab keeps its own setting and never reuses
`OPENFOOTY_APP_READONLY_DATABASE_URL`. It reads, in order:

1. `OPENFOOTY_PREDICTION_DATABASE_URL` from the environment (a container host);
2. `OPENFOOTY_PREDICTION_DATABASE_URL` from Streamlit Secrets;
3. `DATABASE_URL` from Streamlit Secrets, as a legacy fallback.

`DATABASE_URL` in the *environment* is never read, so a host that injects its
own database cannot redirect the Lab by accident. Every value above must be a
read-only credential; never put the owner or ingestion role here. With none of
them set the Lab reads a local SQLite file, which holds no data on a fresh
deployment and is reported as an unconfigured database rather than as empty
history.

Before changing the app, check the credential itself where it already lives:

```bash
OPENFOOTY_APP_READONLY_DATABASE_URL='postgresql://...' \
    python scripts/check_neon_readonly.py
```

It prints whether the role connects, whether it holds `SELECT` on each
`openfooty.v_prediction_*` view and the stage tables, how many fixtures exist and
how many have a kick-off after now. It never prints the URL or the password.
A password failure and a missing role are reported identically by the managed
host, so a failure there means resetting the role password in the console, not
editing the app.

## Prediction readiness

The app reads fixture identity, schedule, results, statistics, availability and tactical evidence from the Layerbase prediction views. Readiness is reported per fixture from `v_prediction_data_readiness`.

The prediction read model does not yet supply every approved model component score and identity binding required for standard prediction. Therefore the standard prediction action remains blocked until the complete evidence contract is satisfied. The app does not invoke the model, create a prediction, or write to the prediction ledger while those blockers remain.

No missing feature is imputed, no model weight is redistributed, and no partial prediction is allowed. This is an intentional safety boundary, not a provider fallback condition.

## Core files

> **Historical module names:** several modules and the read-only check
> script keep the `neon` name from the era when the canonical database was
> hosted on Neon. The canonical database is now Layerbase; the names are
> retained for compatibility and are not renamed by the remediation.


- `app.py` — Streamlit interface; mandatory OpenFooty-only runtime
- `openfooty_neon_picker_ui.py` — read-only fixture and evidence picker (runtime entry; module name is historical)
- `openfooty_neon_reader.py` — read-only query layer for `openfooty.v_prediction_*`
- `openfooty_contract.py`, `openfooty_v2_contract.py` — response validation
- `openfooty_evidence_snapshot.py` — deterministic evidence snapshot and readiness diagnostics
- `openfooty_prediction_gate.py` — fail-closed prediction action gate
- `navigation_registry.py` — the single registry of pages, workspaces, URLs and search text
- `views/1_Upcoming_Fixtures.py` — the fixture catalogue front door, filters and calendar preview
- `views/7_Match_Centre.py` — one fixture in full: results, statistics, head-to-head, availability, tactics, prediction, evidence
- `views/8_Teams.py` — team records, form, coverage and two-team comparison from verified results
- `views/9_Competitions.py` — competition hubs: teams, fixtures, coverage and readiness
- `views/10_Calendar.py` — day, week and month schedule views in the reader's timezone
- `ui_team_data.py` — verified-result records, form, head-to-head and comparisons
- `ui_match_centre.py` — per-section data states, scoreline conflicts and formation profiles
- `views/3_OpenFooty_Data.py` — detailed read-only prediction-view browser
- `engine.py` — existing prediction engine; model settings are not changed by the provider-boundary migration
- `tvd.py` — existing Tactical Vulnerability Detector

## Architecture reference

See [OpenFooty-only data architecture](docs/OPENFOOTY_ONLY_DATA_ARCHITECTURE.md) for the current app/Engine contract and migration rules.

The former app-owned provider design has been removed. Provider modules cannot be re-imported; `tests/test_no_retired_provider_modules.py` and `tests/test_runtime_import_surface.py` enforce the boundary.
