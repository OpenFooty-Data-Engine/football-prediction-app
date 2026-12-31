# Render Environment Verification Report

- **Status:** Repository-evidence verification. The Render host is external;
  its live environment variables cannot be read from here and **no secrets are
  printed or exported anywhere in this report.**
- **Date:** 2026-12-31

## 1. What can be verified from the repository

### Intended environment variable names (source: code + docs)

| Variable | Intended target | Used by |
| --- | --- | --- |
| `OPENFOOTY_APP_READONLY_DATABASE_URL` | Canonical `openfooty` read-only role on Layerbase | all canonical pages via `database_connection` |
| `OPENFOOTY_PREDICTION_DATABASE_URL` | Dedicated Prediction Lab store | Lab pages + migration runner + writer |
| `DATABASE_URL` | **Excluded** as an app read target; used by GH Actions monitors as legacy | guards/tests |

Code assertions that pin these names:

- `database_connection.READONLY_DATABASE_URL_ENV = "OPENFOOTY_APP_READONLY_DATABASE_URL"`.
- `database_connection.PREDICTION_DATABASE_URL_ENV = "OPENFOOTY_PREDICTION_DATABASE_URL"`.
- `database_connection.environment_database_url()` honors **only** the
  read-only name and deliberately ignores platform-injected `DATABASE_URL`
  (tested in `test_database_connection.py`).
- `.streamlit/secrets.toml.example` documents
  `OPENFOOTY_APP_READONLY_DATABASE_URL` with the `openfooty_app_runtime` role
  (matching the role spec) on a `?sslmode=require` connection.
- `deployment_smoke_check.py` reads
  `OPENFOOTY_APP_READONLY_DATABASE_URL` and `OPENFOOTY_DEPLOYMENT_URL` (the
  canonical production origin is hard-coded and cannot be overridden to another
  host).

### How connections are opened (independent of host values)

- Canonical + Prediction Lab resolve **independently** (two env names, two
  distinct code paths, two pools in `database_session`).
- `connect()` applies `sslmode=require` for remote hosts, a connect timeout,
  read-only transactions, and a bounded statement timeout.
- No credential is placed in source or logs; addresses are masked in
  diagnostics (`openfooty_neon_reader._safe_diagnostics` redaction).

## 2. What CANNOT be verified from here (external host)

- The live values of the Render environment variables (wrapped secrets).
- Whether `OPENFOOTY_PREDICTION_DATABASE_URL` currently points at the canonical
  DB or a (nonexistent) separate store — the co-located empty `public.prediction_*`
  tables are strong evidence it resolved to the canonical DB (or the runner
  fell back to `DATABASE_URL`), but the exact value is not externally readable.
- Render's hibernation/wake behaviour and its automatic restart decisions.

These items require operator access to the Render dashboard and are recorded as
**pending operator verification** (see `OPERATOR_APPROVAL_LIST.md`); nothing in
this report claims live deployment verification.

## 3. Configuration hygiene checklist for the operator

1. Set `OPENFOOTY_APP_READONLY_DATABASE_URL` → `postgresql://openfooty_app_runtime:<pw>@<layerbase-pooler>/openfooty?sslmode=require`.
2. Set `OPENFOOTY_PREDICTION_DATABASE_URL` → dedicated Prediction Lab store.
3. Do **not** rely on platform-injected `DATABASE_URL` for any app read path.
4. Re-run `python scripts/check_neon_readonly.py` (rename pending) and the
   deployment smoke check after role creation to confirm least-privilege reads.