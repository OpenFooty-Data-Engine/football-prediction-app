# OpenFooty-only data architecture

> **Historical record.** This document defines the target architecture and is
> still current on that point; the retired-provider references below
> (`openfooty_client`) describe the state it replaced. The live contract is
> `docs/PREDICTION_LEDGER_CONTRACT.md` and `AGENTS.md`.

**Status:** Required architecture for `football-prediction-app` as of 21 December 2026.

## 1. Single-source rule

`OpenFooty-Data-Engine` owns the canonical PostgreSQL database (hosted on Layerbase in the standard deployment). The app is a read-only consumer. It does not collect, reconcile, promote or refresh football data.

## 2. Responsibilities

### OpenFooty-Data-Engine

The Engine owns:

- AI research and evidence packets;
- Neon ingestion staging and controlled canonical promotion;
- identity, fixture, schedule, result, statistic, availability and tactical tables;
- freshness, lifecycle, timezone and completeness checks;
- the `openfooty.v_prediction_*` read model;
- the least-privilege `openfooty_app_readonly` grants.

### football-prediction-app

The app owns:

- the Streamlit user interface;
- read-only queries through `openfooty_neon_reader.py`;
- fixture, readiness and evidence display;
- the existing prediction model and ledger boundary, subject to the strict readiness gate.

The app must not call football providers, dispatch Engine collection workflows, hold provider credentials, or write to the canonical database.

## 3. Runtime contract

The runtime picker is `openfooty_neon_picker_ui.py`. It uses
`OPENFOOTY_APP_READONLY_DATABASE_URL` and queries only:

- `openfooty.v_prediction_fixtures`
- `openfooty.v_prediction_data_readiness`
- `openfooty.v_prediction_results`
- `openfooty.v_prediction_team_statistics`
- `openfooty.v_prediction_player_statistics`
- `openfooty.v_prediction_availability`
- `openfooty.v_prediction_tactical_profiles`
- `openfooty.v_prediction_tactical_assessments`

It never reads staging tables or canonical base tables. It does not infer missing values, calculate model scores or write predictions. Queries use read-only transactions, TLS for remote hosts and a bounded statement timeout.

The fixture catalogue is scoped to the latest season per competition before the row limit is applied. This keeps older seasons from consuming the bounded result set and hiding current-season fixtures.

The separate `views/3_OpenFooty_Data.py` page is a detailed browser over the same views.

## 4. Credential boundary

- `OPENFOOTY_APP_READONLY_DATABASE_URL` is a dedicated login that inherits SELECT-only permissions from `openfooty_app_readonly`.
- `GITHUB_REPORT_TOKEN`, if configured, is used only for app diagnostic-report archival.
- `OPENFOOTY_PREDICTION_DATABASE_URL` is the dedicated Prediction Lab database credential for forecast-stage history and the evaluation ledger. It must point to the separate Prediction Lab store, never the canonical OpenFooty database. A legacy `DATABASE_URL` is accepted only from Streamlit Secrets; host-injected `DATABASE_URL` is ignored.
- Do not add football-provider keys or the canonical/ingestion database URL to Streamlit Secrets, app workflow environments, deployment settings or source code.
- The legacy `OPENFOOTY_GITHUB_TOKEN` workflow path is not part of the runtime picker.

## 4.1 Forecast and evaluation records

- `prediction_stages` is the immutable forecast record, unique by canonical fixture UUID and stage.
- `prediction_ledger` is the evaluation record; it never replaces a stage row.
- `prediction_evaluation.load_openfooty_ledger_rows` joins the two records to `openfooty.v_prediction_results` on the canonical fixture UUID. The row contract is in `docs/PREDICTION_LEDGER_CONTRACT.md`.
- The Prediction Lab resolves all sources server-side. It rejects paths outside `data/`, and without `OPENFOOTY_PREDICTION_DATABASE_URL` it reports that the database is not configured instead of reading a provider snapshot.

## 5. Prediction safety

The canonical (Layerbase) read model is evidence, not permission to predict. The app must verify the exact selected fixture and both team identities, the required historical match set, timestamps, provenance and every required feature contract.

The current canonical read model does not yet supply the complete approved model-component score vector and identity bindings. Until the complete contract is present and validated:

- the prediction action remains disabled;
- the model is not invoked;
- no prediction or ledger row is written;
- no missing value is imputed;
- model weights are not redistributed;
- no provider fallback is permitted.

`core_inputs_present` is not equivalent to model approval or prediction readiness.

## 6. Legacy files and records

The retired football-provider clients, adapters, tests, workflows and provider-era documentation have been deleted. `openfooty_client.py` and `openfooty_picker_ui.py` no longer exist. Historical prediction ledgers and retained report JSON remain as data; their provider labels are data-format compatibility, not clients. `tests/test_no_retired_provider_modules.py` and `tests/test_runtime_import_surface.py` prevent reintroduction.

## 7. Change-control rule

Any future app change that adds a direct football-provider client, provider API secret, provider-specific fallback, app-owned collection workflow or a second canonical store violates this architecture and must be rejected.

Changes to the canonical read model must be versioned, schema-validated, tested against the app consumer, and retain explicit fail-closed behavior. Do not weaken fixture identity, freshness, provenance, completeness or model-readiness checks to make a prediction appear available.
