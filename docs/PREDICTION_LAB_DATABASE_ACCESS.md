# Prediction Lab database access inventory

This document records what the repository does with the Prediction Lab database, states the permissions the runtime role holds today, and sets out a narrower arrangement as a **proposal only**. No grant, role, credential or row was changed to produce it, and none of the proposals below has been applied.

## Current state

The runtime role `openfooty_prediction_app` currently holds `SELECT`, `INSERT`, `UPDATE` and `DELETE` on all five Prediction Lab tables:

| Table | Current grants for `openfooty_prediction_app` |
| --- | --- |
| `prediction_ledger` | `SELECT`, `INSERT`, `UPDATE`, `DELETE` |
| `prediction_stages` | `SELECT`, `INSERT`, `UPDATE`, `DELETE` |
| `schema_migrations` | `SELECT`, `INSERT`, `UPDATE`, `DELETE` |
| `tipmaster_benchmark_records` | `SELECT`, `INSERT`, `UPDATE`, `DELETE` |
| `upcoming_fixture_staging` | `SELECT`, `INSERT`, `UPDATE`, `DELETE` |

Those grants are wider than the code needs. The application never writes and never deletes:

| Observation | Evidence |
| --- | --- |
| The application never writes | `tests/test_app_write_paths.py` resolves every write entry point, then proves no UI-surface module imports or calls one |
| The application never deletes | No `DELETE`, `TRUNCATE` or `DROP` statement exists for any Prediction Lab table |
| The application reads in read-only transactions | `prediction_storage.load_prediction_ledger`, `ledger_store_state`, `prediction_stage_postgres.load_prediction_stages` and `openfooty_neon_reader` all request `read_only=True` |
| Two granted tables are unused | `tipmaster_benchmark_records` and `upcoming_fixture_staging` are referenced by no module, script, workflow or SQL file |
| Table creation happens in the writer path | `prediction_storage._ensure_ledger_table` and the schema guard inside `prediction_stage_postgres.save_prediction_stage` run `CREATE TABLE IF NOT EXISTS` |

## Tables versus migration mechanism

The five names above are physical tables that exist in the Prediction Lab database. Only some of them are defined by this repository, and that distinction matters when deciding grants.

| Name | What it is | Defined by this repository? |
| --- | --- | --- |
| `prediction_ledger` | retained prediction history and supersession marks | yes, `schema_migrations.PREDICTION_LEDGER_DDL`, applied by `scripts/apply_schema_migrations.py` |
| `prediction_stages` | immutable forecast stages | yes, `schema_migrations.PREDICTION_STAGES_DDL`, same runner |
| `schema_migrations` | applied-migration bookkeeping | yes, `schema_migrations.SCHEMA_MIGRATIONS_DDL`, created by the runner before it records anything |
| `tipmaster_benchmark_records` | no code path in this repository | no. The name survives from the retired provider; only the name is referenced here |
| `upcoming_fixture_staging` | no code path in this repository | no |

Two other stores are created by the repository but are not Postgres tables, so they are never grant targets:

- `prediction_stages` in the offline SQLite store (`prediction_stage_store.py`), created with `sqlite3`.
- `prediction_settlements` in the SQLite settlement store (`prediction_stage_settlement.py`), also `sqlite3`.

The migration mechanism itself is `schema_migrations.ensure_schema`, which creates the three repository-defined tables and records each applied version. `scripts/apply_schema_migrations.py` is its only caller: it takes an advisory lock, lists pending migrations, and writes nothing unless `--apply` is given. Nothing in `app.py` or `pages/` imports it or calls it, and `tests/test_app_write_paths.py` proves that importing the read paths runs no migration.

## SQL operation inventory

Legend: **used** means a code path demonstrates it; **unused** means no code path exists.

| Table | SELECT | INSERT | UPDATE | DELETE | DDL | Purpose |
| --- | --- | --- | --- | --- | --- | --- |
| `prediction_ledger` | used | used | used | unused | used (writer path) | Retained prediction history and supersession marks |
| `prediction_stages` | used | used | unused | unused | used (writer path) | Immutable forecast stages |
| `schema_migrations` | used | used | unused | unused | used (migration runner) | Applied-migration bookkeeping |
| `tipmaster_benchmark_records` | unused | unused | unused | unused | unused | None in this repository |
| `upcoming_fixture_staging` | unused | unused | unused | unused | unused | None in this repository |

## Code paths behind each operation

### `prediction_ledger`

| Operation | Statement | Entry point | Callers |
| --- | --- | --- | --- |
| SELECT | `SELECT record_id, payload FROM prediction_ledger …` | `prediction_storage.load_prediction_ledger` (read-only transaction) | `prediction_lab_data`, `learning_readiness_audit`, `scripts/backfill_ledger_duplicates.py`, pages |
| SELECT | `SELECT to_regclass('prediction_ledger') IS NOT NULL` | `prediction_storage.ledger_store_state` (read-only transaction) | `pages/2_Prediction_Lab.py` |
| INSERT / UPDATE | `INSERT … ON CONFLICT (record_id) DO UPDATE` | `prediction_storage.save_prediction_records` | `prediction_storage.supersede_ledger_rows` and `scripts/backfill_ledger_duplicates.py` |
| DDL | `PREDICTION_LEDGER_DDL` | `prediction_storage._ensure_ledger_table`, `schema_migrations.ensure_schema` | writer path and the migration script |

### `prediction_stages`

| Operation | Statement | Entry point | Callers |
| --- | --- | --- | --- |
| SELECT | three `SELECT … FROM prediction_stages` queries | `prediction_stage_postgres.load_prediction_stages` (read-only transaction) | `prediction_lab_data`, `prediction_evaluation`, `scripts/classify_prediction_errors.py` |
| INSERT | `INSERT INTO prediction_stages …` | `prediction_stage_postgres.save_prediction_stage` | `scripts/run_prediction_stage.py` |
| DDL | `PREDICTION_STAGES_DDL` | schema guard inside `prediction_stage_postgres.save_prediction_stage`, `schema_migrations.ensure_schema` | writer path and the migration script |

### `schema_migrations`

| Operation | Statement | Entry point | Callers |
| --- | --- | --- | --- |
| SELECT | `SELECT version FROM schema_migrations` | `schema_migrations.applied_versions`, `scripts/apply_schema_migrations.py` | migration script |
| INSERT | `INSERT INTO schema_migrations … ON CONFLICT (version) DO NOTHING` | `schema_migrations.ensure_schema` | migration script |
| DDL | `CREATE TABLE IF NOT EXISTS …` for the three repository-defined tables | `schema_migrations.ensure_schema` | migration script |

### `tipmaster_benchmark_records` and `upcoming_fixture_staging`

**Historical record.** The `tipmaster_benchmark_records` name survives from the retired provider; this document references the table name only.

No module, script, workflow or SQL file reads or writes either table. The names appear in tests that guard against retired provider modules (`tests/test_runtime_import_surface.py`, `tests/test_no_retired_provider_modules.py`, `tests/test_streamlit_startup_import_contract.py`) and in this inventory.

## Proposal, not applied

The arrangement below is a proposal. It exists so an owner can decide, apply and verify it deliberately. Nothing here has been executed.

| Table | Application role (`app.py`, pages, reader) | Writer role (`scripts/`) | Migration role (`scripts/apply_schema_migrations.py`) |
| --- | --- | --- | --- |
| `prediction_ledger` | `SELECT` | `SELECT`, `INSERT`, `UPDATE` | `CREATE`, `ALTER` |
| `prediction_stages` | `SELECT` | `SELECT`, `INSERT` | `CREATE`, `ALTER` |
| `schema_migrations` | none | `SELECT` | `CREATE`, `SELECT`, `INSERT` |
| `tipmaster_benchmark_records` | none | none | none |
| `upcoming_fixture_staging` | none | none | none |

`DELETE`, `TRUNCATE` and `TRIGGER` are not required by any table in any role.

### What would break, and the rollback

| Proposed change | Consequence if applied wrongly | Rollback |
| --- | --- | --- |
| Remove `INSERT`/`UPDATE`/`DELETE` from the application role | Nothing in this repository: no UI-surface module writes. A scheduled writer using the same credential would start failing, so the credential must be split first | Re-grant the verbs on the five tables |
| Remove grants on the two unused tables | Nothing in this repository reads them. A consumer outside the repository would break | Re-grant |
| Remove DDL from the writer path | A write against a database without the table fails until the migration script runs | Re-grant `CREATE`, or run the migration first |

Test any change against a disposable database or an isolated role. Do not test destructive permissions against production tables.

## Owner approval gate

Before any production grant changes:

1. Confirm which credential each scheduled workflow or automation uses. A writer that shares the application credential must move to the writer role first.
2. Confirm that no consumer outside this repository reads the two unused tables.
3. Decide whether the writer keeps DDL or the migration script becomes mandatory.
4. Apply the changes in the database, then re-run `python scripts/check_neon_readonly.py` and the application smoke check.

`tests/test_database_access_inventory.py` fails if the code grows a destructive statement or starts using a table this proposal calls unused, so the inventory cannot drift away from the code silently.
