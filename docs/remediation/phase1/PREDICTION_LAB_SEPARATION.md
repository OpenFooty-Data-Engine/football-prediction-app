# Prediction Lab Separation Plan

- **Status:** Design + evidence. **No tables were moved or deleted; no live
  change was made.** The canonical operational database remains the official
  football-data source.
- **Date:** 2026-12-31 (read-only verification).

## 1. Current state (evidence)

### Connection paths traced in the application

| Path | Resolves via | Uses |
| --- | --- | --- |
| Views 0/1/3/7/8/9/10/12/18 (canonical) | `database_connection.readonly_database_url` → `OPENFOOTY_APP_READONLY_DATABASE_URL` (env first, then secrets) | `openfooty_neon_reader` read-only queries; `openfooty_neon_cache` |
| Views 2/4/5 (Prediction Lab) | `ui_shared.lab_database` → `OPENFOOTY_PREDICTION_DATABASE_URL` (env) then secrets `OPENFOOTY_PREDICTION_DATABASE_URL`, then legacy `DATABASE_URL` (secrets only) | `prediction_storage` / `prediction_stage_postgres` read paths |
| Migration runner | `scripts/apply_schema_migrations.py` → `--database-url` → `OPENFOOTY_PREDICTION_DATABASE_URL` → `DATABASE_URL` | applies `prediction_ledger`/`prediction_stages`/`schema_migrations` |
| Writer | `scripts/run_prediction_stage.py`, ledger jobs | writes stages/ledger (create-if-needed schema guards) |
| GH Actions monitors | `prediction-ledger-integrity-monitor.yml` env `OPENFOOTY_PREDICTION_DATABASE_URL` + `DATABASE_URL` | read-only integrity audits |

The app deliberately **ignores platform-injected `DATABASE_URL`** as the
canonical read target (it may be a writable attached-database credential).

### Why the lab tables are on the canonical database

Live inspection: `public.prediction_ledger`, `public.prediction_stages` and
`public.schema_migrations` (versions 1, 2) exist on the **canonical Layerbase
`openfooty`** database and are **empty**; the app migration runner's fallback
chain (`OPENFOOTY_PREDICTION_DATABASE_URL` → `DATABASE_URL`) allows the canonical
database to be selected as the migration target. The applied-at timestamps
(2026-12-31T18:06) match the app deployments. **There is no separate Prediction
Lab store in this environment** — the dedicated URL, if set, is on the Render
host and is not externally viewable, so the exact value that produced the
co-located DDL cannot be confirmed from here; the runner fallback is the
mechanism that permits it (and the only one needed to reproduce the observed
layout).

## 2. Target architecture

```mermaid
flowchart LR
    subgraph app["football-prediction-app (Render)"]
        lab_page["Prediction Lab pages (2/4/5)"]
        writer["scripts/run_prediction_stage.py (scheduled)"]
    end
    subgraph canon["Layerbase — canonical openfooty (official football data)"]
        views["openfooty.v_prediction_* read views"]
        tables["Canonical base tables (fixtures, results, …)"]
    end
    subgraph lab["Layerbase — dedicated 'prediction_lab' database"]
        stages["prediction_stages"]
        ledger["prediction_ledger"]
        sm["schema_migrations (app migrations 1,2)"]
    end
    lab_page -->|"read-only, lazy pool"| stages
    writer -->|"idempotent writes"| ledger
    lab_page -.->|"canonical read path unchanged"| views
    canon <-.->|"never written by lab records"| lab
```

Invariants:

1. **Canonical = sole football-data source.** Lab tables live in a dedicated
   database managed by the app's own migrations; no lab record is ever written
   through the canonical schema.
2. **Experimental records can never modify canonical football data.** The lab
   is a separate database with no DDL/write access to `openfooty.*`; the
   read-only app role (`openfooty_app_readonly`) has no INSERT/UPDATE/DDL at all.
3. **Lab failure never blocks the app.** Pages open the lab pool lazily; an
   unavailable lab renders "Prediction Lab temporarily unavailable" (never an
   empty dataset) and the canonical pages keep working (independent pools).
4. **Existing co-located tables stay put** until the separate store is live and
   the migration history is established — only then, in an owner-approved step,
   may the empty `public.prediction_*` tables be removed from canonical.

## 3. Migration/workflow

1. (Owner) Provision the dedicated `prediction_lab` database (Layerbase).
2. Set `OPENFOOTY_PREDICTION_DATABASE_URL` to the dedicated store on Render and
   in GH Actions secrets; keep the canonical read-only URL untouched.
3. (Owner) Run the migration runner **against the dedicated store only**
   (`--database-url` explicit or the env override), so `prediction_stages` /
   `prediction_ledger` / `schema_migrations` live there.
4. Verify: lab pages read from the dedicated store; canonical views still read
   the canonical DB; no writes hit `openfooty.*`.
5. (Owner, later) Remove the empty co-located `public.prediction_*` + their
   `public.schema_migrations` entries from canonical, and drop the
   `DATABASE_URL` production fallback once the dedicated URL is guaranteed.

The migrations themselves are unchanged (app migrations 1: create_prediction_ledger,
2: create_prediction_stages in `schema_migrations.py`); the plan changes only
**where** they run.

## 4. Non-actions

No tables moved/deleted; migration 055 untouched; no canonical schema change;
no V1-B activation or weight change; collection process untouched.