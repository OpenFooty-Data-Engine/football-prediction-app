# OpenFooty-only data architecture

**Status:** Required architecture for `football-prediction-app` as of 4 December 2026.

## 1. Single-provider rule

`OpenFooty-Data-Engine` is the only football-data provider for `football-prediction-app`.

The Engine may collect from multiple independently managed upstream sources. That source diversity belongs inside the Engine boundary. The app must not know which upstream provider supplied a record, hold those provider credentials, or call upstream provider APIs directly.

## 2. Responsibilities

### OpenFooty-Data-Engine

The Engine owns:

- upstream football-provider adapters and credentials;
- scheduled/manual collection and source-specific rate-limit handling;
- provider observation retention and provenance;
- entity/fixture reconciliation and canonical identity decisions;
- freshness, lifecycle, timezone and completeness validation;
- canonical collection artifacts and versioned fixture/data response contracts;
- fixture-scoped feature-contract bundles and their payload hashes;
- the Neon canonical database and its SELECT-only `v_prediction_*` read model.

### football-prediction-app

The app owns:

- the Streamlit user interface;
- dispatching the Engine's dedicated catalogue, selected-fixture and unmatched-candidate workflows;
- validating request correlation, response schemas, canonical fixture identity, provenance, freshness and artifact hashes;
- building a read-only model-evidence snapshot from validated Engine data;
- displaying canonical fixture, result, statistics, availability and tactical evidence from the Engine's Neon prediction views through `openfooty_neon_reader.py`;
- the existing prediction model and ledger boundary, subject to the strict readiness gate.

The app must not collect, reconcile, promote or refresh football data from upstream providers.

## 3. Runtime contract

The app uses `OpenFootyTriggerClient` from `openfooty_client.py`. It may dispatch only the dedicated workflows in the Engine repository:

- `prediction-fixture-catalogue.yml`
- `prediction-fixture-request.yml`
- `unmatched-candidate-report.yml`

The client validates the response envelopes, request ID, artifact identity, file sizes, payload schemas and hashes before returning data to the app.

No other provider client, fallback adapter, or app-owned collection workflow is permitted in the active runtime. Engine errors, missing artifacts, stale snapshots, invalid contracts, mismatched fixture IDs and missing evidence must remain visible blockers.

The separate `pages/3_OpenFooty_Data.py` page is a read-only database browser, not a replacement prediction contract. It queries only `openfooty.v_prediction_fixtures`, `v_prediction_data_readiness`, `v_prediction_results`, `v_prediction_team_statistics`, `v_prediction_player_statistics`, `v_prediction_availability`, `v_prediction_tactical_profiles` and `v_prediction_tactical_assessments`. It does not read canonical base tables, infer missing values, calculate model scores or write predictions.

## 4. Credential boundary

- Upstream provider credentials belong only in the Engine repository's Actions secrets.
- `OPENFOOTY_GITHUB_TOKEN` in Streamlit Secrets is transport access to the Engine's dedicated workflows and their run/artifact results; it is not an upstream football-provider credential.
- `GITHUB_REPORT_TOKEN`, if configured, is used only for app diagnostic-report archival.
- `OPENFOOTY_APP_READONLY_DATABASE_URL` is a dedicated login that inherits SELECT-only permissions from `openfooty_app_readonly`; it is used only by the Neon Data page and never by client-side JavaScript.
- The app's `DATABASE_URL`, if configured, remains separate and is used for prediction-stage history; do not reuse it as the canonical data connection unless it is explicitly provisioned for that purpose.
- Do not add upstream provider keys to Streamlit Secrets, app workflow environments, app deployment settings or app source code.
- Never copy Engine provider secrets into app workflows or report artifacts.

## 5. Prediction safety

The Engine response is evidence, not permission to predict. The app must verify the exact selected fixture and both team identities, the required historical match set, timestamps, provenance and every required feature contract.

The current v2 response and feature bundle do not yet supply the complete approved model-component score vector and identity bindings. Until the complete contract is present and validated:

- the prediction action remains disabled;
- the model is not invoked;
- no prediction or ledger row is written;
- no missing value is imputed;
- model weights are not redistributed;
- no direct-provider fallback is permitted.

A missing Engine feature is a readiness blocker to be resolved in the Engine data/evidence pipeline, not a reason to query a second provider from the app. The Neon Data page exposes the stored evidence and readiness counts for inspection only; `core_inputs_present` is not equivalent to model approval or prediction readiness.

## 6. Legacy files and records

Historical provider adapter modules, tests, provider observations, canonical records, reports, mappings and prediction history may be retained for audit and migration compatibility. Their continued presence does not make them active app providers.

App GitHub Actions workflows that directly collect, audit, reconcile or sync football-provider data are retired. Provider collection and reconciliation must be implemented in the Engine repository.

## 7. Change-control rule

Any future app change that adds a direct football-provider client, provider API secret, provider-specific fallback, or app-owned collection workflow violates this architecture and must be rejected.

Changes to the Engine response contract must be versioned, schema-validated, tested against the app consumer, and retain explicit fail-closed behavior. Do not weaken fixture identity, freshness, provenance, completeness or model-readiness checks to make a prediction appear available.
