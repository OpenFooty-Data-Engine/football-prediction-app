# Football Prediction App

A Streamlit application whose sole football-data source is **OpenFooty-Data-Engine**.

## Data ownership boundary

- **OpenFooty-Data-Engine owns all football-provider integrations.** Provider credentials, source collection, provider reconciliation, canonicalization, data-quality checks and retained collection artifacts belong in the Engine repository.
- **football-prediction-app is an Engine consumer only.** The existing fixture picker dispatches the Engine's dedicated catalogue and stored-data workflows through `openfooty_client.py`. The separate OpenFooty Data page reads only the Engine-owned `openfooty.v_prediction_*` views through a least-privilege Neon login; it never reads canonical base tables.
- The app must not call Sportmonks, API-Football, API Ninjas, Highlightly, LiveScoreFootball, OpenScores or any other football provider directly. It must not contain provider API credentials or a provider-specific fallback path.
- If the Engine is unavailable, its snapshot is stale, or evidence is incomplete or mismatched, the app fails closed. It does not fall back to another provider or invent missing values.
- Historical provider adapters, diagnostics and records may remain in the repository for audit/history. Their presence does not authorize runtime use from the app.

## Configure the Streamlit app

In Streamlit Community Cloud → App → Settings → Secrets, configure:

```toml
OPENFOOTY_GITHUB_TOKEN = "YOUR_ENGINE_WORKFLOW_TOKEN"
OPENFOOTY_APP_READONLY_DATABASE_URL = "YOUR_READ_ONLY_NEON_CONNECTION_STRING"
GITHUB_REPORT_TOKEN = "YOUR_APP_REPORT_ARCHIVE_TOKEN" # optional, for diagnostic report archival
```

The OpenFooty token must be scoped to the `OpenFooty-Data-Engine/OpenFooty-Data-Engine` repository and permitted to dispatch the dedicated Engine workflows and read their run/artifact results. Do not place football-provider API keys in this app's secrets.

`OPENFOOTY_APP_READONLY_DATABASE_URL` must use the dedicated `openfooty_app_runtime` login on the Neon branch intended for this deployment. That login inherits SELECT-only access to `openfooty.v_prediction_*` views through `openfooty_app_readonly`; it must not be replaced with the database owner or ingestion role. The app forces read-only transactions, TLS for remote connections, and a bounded query timeout. The Neon Data page is an evidence browser only; it does not create predictions or change the model gate. The current populated database is on the isolated `rebuild-schema-dev` branch, so do not point the production deployment at it until the owner approves that branch for production.

Provider credentials are configured only in the Engine repository's Actions secrets and are used by Engine-owned collection workflows.

## Prediction readiness

The app uses the Engine's versioned fixture catalogue and stored-data response contracts. Fixture selection and evidence inspection are available only for validated canonical fixtures.

The current Engine response and companion feature bundle do not yet supply every approved model component score and identity binding required for standard prediction. Therefore the standard prediction action remains blocked until the complete evidence contract is satisfied. The app does not invoke the model, create a prediction, or write to the prediction ledger while those blockers remain.

No missing feature is imputed, no model weight is redistributed, and no partial prediction is allowed. This is an intentional safety boundary, not a provider fallback condition.

## Core files

- `app.py` — Streamlit interface; mandatory OpenFooty-only runtime
- `openfooty_client.py` — read-only client for Engine workflow responses
- `openfooty_contract.py`, `openfooty_v2_contract.py` — response validation
- `openfooty_evidence_snapshot.py` — deterministic evidence snapshot and readiness diagnostics
- `openfooty_prediction_gate.py` — fail-closed prediction action gate
- `openfooty_neon_reader.py` and `pages/3_OpenFooty_Data.py` — read-only Neon prediction-view consumer and data browser
- `engine.py` — existing prediction engine; model settings are not changed by the provider-boundary migration
- `tvd.py` — existing Tactical Vulnerability Detector

## Architecture reference

See [OpenFooty-only data architecture](docs/OPENFOOTY_ONLY_DATA_ARCHITECTURE.md) for the current app/Engine contract and migration rules.

`MULTI_SOURCE_API_ARCHITECTURE.md` is retained as a historical record of the former app-owned provider design. It is not the current runtime architecture.
