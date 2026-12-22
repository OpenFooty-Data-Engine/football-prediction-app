# Prediction Lab database access inventory

This is a dependency audit of the runtime role `openfooty_prediction_app`, which currently holds `SELECT`, `INSERT`, `UPDATE` and `DELETE` on five Prediction Lab tables. It records what the repository actually does, proposes the least privilege that would still support it, and stops before any production permission change.

No grant, role or policy was modified to produce this document.

## Why the current grants exceed what the application needs

| Observation | Evidence |
| --- | --- |
| The application never writes | `tests/test_app_write_paths.py` asserts that no UI-surface module calls a write entry point |
| The application never deletes | No `DELETE`, `TRUNCATE` or `DROP` statement exists for any Prediction Lab table |
| The application reads transactionally only | `prediction_storage.load_prediction_ledger`, `ledger_store_state`, `prediction_stage_postgres` reads and `openfooty_neon_reader` all open read-only transactions |
| Two granted tables are unused | `tipmaster_benchmark_records` and `upcoming_fixture_staging` have no reference in any module or script; only retired-provider guard tests mention the names |
| Table creation happens under the runtime role | `prediction_storage._ensure_ledger_table` and the schema guard inside `prediction_stage_postgres.save_prediction_stage` execute `CREATE TABLE IF NOT EXISTS` from the writer path |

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
| SELECT | `SELECT record_id, payload FROM prediction_ledger …` | `prediction_storage.load_prediction_ledger` (read-only transaction) | `prediction_lab_data.ledger_evaluation`, `learning_readiness_audit`, `scripts/backfill_ledger_duplicates.py`, pages |
| SELECT | `SELECT to_regclass('prediction_ledger') IS NOT NULL` | `prediction_storage.ledger_store_state` (read-only transaction) | `pages/2_Prediction_Lab.py` |
| INSERT / UPDATE | `INSERT … ON CONFLICT (record_id) DO UPDATE` | `prediction_storage.save_prediction_records` | `scripts/backfill_ledger_duplicates.py` only |
| DDL | `PREDICTION_LEDGER_DDL` | `prediction_storage._ensure_ledger_table`, `schema_migrations.ensure_schema` | writer path and the migration script |

### `prediction_stages`

| Operation | Statement | Entry point | Callers |
| --- | --- | --- | --- |
| SELECT | three `SELECT … FROM prediction_stages` queries | `prediction_stage_postgres.load_prediction_stages` (read-only transaction) | `prediction_lab_data.stage_summary`, `prediction_evaluation`, `scripts/classify_prediction_errors.py` |
| INSERT | `INSERT INTO prediction_stages …` | `prediction_stage_postgres.save_prediction_stage` | `scripts/run_prediction_stage.py` only |
| DDL | `PREDICTION_STAGES_DDL` | schema guard inside `prediction_stage_postgres.save_prediction_stage`, `schema_migrations.ensure_schema` | writer path and the migration script |

### `schema_migrations`

| Operation | Statement | Entry point | Callers |
| --- | --- | --- | --- |
| SELECT | `SELECT version FROM schema_migrations` | `schema_migrations.pending_migrations`, `scripts/apply_schema_migrations.py` | migration script |
| INSERT | `INSERT INTO schema_migrations … ON CONFLICT (version) DO NOTHING` | `schema_migrations.ensure_schema` | migration script |
| DDL | `CREATE TABLE IF NOT EXISTS …` for the ledger and stage tables | `schema_migrations.ensure_schema` | migration script |

### `tipmaster_benchmark_records` and `upcoming_fixture_staging`

**Historical record.** The `tipmaster_benchmark_records` name survives from the retired provider; this document references the table name only.

No module, script, workflow or SQL file reads or writes either table. The names appear only in tests that guard against retired provider modules
(`tests/test_runtime_import_surface.py`, `tests/test_no_retired_provider_modules.py`, `tests/test_streamlit_startup_import_contract.py`).

## Migration versus runtime responsibility

Migrations run through `scripts/apply_schema_migrations.py`, which takes an advisory lock, applies pending migrations and records them. They do not run at deploy time or from a web request: nothing in `app.py` or `pages/` calls `ensure_schema`.

The writer path still creates its own tables through `CREATE TABLE IF NOT EXISTS`. That keeps a first write working on a fresh database, and it is the only reason the runtime role needs DDL. Two options exist, and both need owner approval:

1. **Preferred:** the writer role loses DDL, and a write against a database without the table fails with an instruction to run the migration script.
2. **Status quo:** the writer role keeps DDL and the migration script stays the documented path.

## Proposed grants

| Table | Application role (pages, `app.py`, reader) | Writer role (`scripts/`) | Migration role (`apply_schema_migrations.py`) |
| --- | --- | --- | --- |
| `prediction_ledger` | `SELECT` | `SELECT`, `INSERT`, `UPDATE` | `CREATE`, `ALTER` |
| `prediction_stages` | `SELECT` | `SELECT`, `INSERT` | `CREATE`, `ALTER` |
| `schema_migrations` | none | `SELECT` | `CREATE`, `SELECT`, `INSERT` |
| `tipmaster_benchmark_records` | none | none | none |
| `upcoming_fixture_staging` | none | none | none |

`DELETE`, `TRUNCATE` and `TRIGGER` are not required by any table in any role.

### What would break, and the rollback

| Change | Consequence if applied wrongly | Rollback |
| --- | --- | --- |
| Remove `INSERT`/`UPDATE`/`DELETE` from the application role | Nothing: no UI-surface module writes. A scheduled writer using the same credential would start failing, so the credential must be split first | Re-grant the verbs on the five tables |
| Remove grants on the two unused tables | Nothing in this repository reads them. An external consumer outside the repository would break | Re-grant |
| Remove DDL from the runtime role | A write to a database without the table fails until the migration script runs | Re-grant `CREATE`, or run the migration first |

Verify each change against a disposable database or an isolated role. Do not test destructive permissions against production tables.

## Owner approval gate

Before any production grant changes:

1. Confirm which credential each scheduled workflow or automation uses. A writer that shares the application credential must move to the writer role first.
2. Confirm no consumer outside this repository reads the two unused tables.
3. Decide between the two migration options above.
4. Apply the changes in the database, then re-run `python scripts/check_neon_readonly.py` and the application smoke check.
