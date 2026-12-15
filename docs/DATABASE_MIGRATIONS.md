# Database migrations

The PostgreSQL tables used to be created with `CREATE TABLE IF NOT EXISTS` at
first use, with no record of which schema a database was running. Schema
changes now go through an ordered, recorded migration list.

## Source of truth

`schema_migrations.py` holds the DDL and the ordered list:

```python
MIGRATIONS = (
    Migration(1, "create_prediction_ledger", PREDICTION_LEDGER_DDL),
    Migration(2, "create_prediction_stages", PREDICTION_STAGES_DDL),
)
```

The stores import those constants (`prediction_storage.CREATE_TABLE_SQL`,
`prediction_stage_postgres.SCHEMA_SQL`), so the DDL exists once. Their
create-if-needed path keeps working: a database that predates the version table
simply has its tables adopted on the next run, because every statement is
idempotent.

Applied versions are recorded in:

```sql
CREATE TABLE schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
)
```

## Running

Dry-run first. It opens a read-only transaction and writes nothing:

```bash
python scripts/apply_schema_migrations.py --database-url "$DATABASE_URL"
```

Apply:

```bash
python scripts/apply_schema_migrations.py --database-url "$DATABASE_URL" --apply
```

`DATABASE_URL` is used when `--database-url` is omitted.

## Adding a migration

1. Append a `Migration` with the next version number.
2. Keep the statement idempotent (`IF NOT EXISTS`, `ADD COLUMN IF NOT EXISTS`)
   so existing databases adopt it without a manual step.
3. Never edit a migration that has shipped. Add a new one instead.
4. Run the dry-run, then apply, then re-run the dry-run: it should report zero
   pending migrations.

## Scope

Covered now: `prediction_ledger` and `prediction_stages`, the two tables that
hold prediction history and are expected to evolve.

Not yet covered: `tipmaster_storage`, `temporary_fixture_store`,
`livescore_standings_evidence_stage` and `provider_official_team_scope_stage`.
They still create their own tables on first use. They should adopt the same
list when their schema changes.

## Safety

- The dry-run is read-only; a missing `schema_migrations` table is treated as
  "nothing applied yet".
- `ensure_schema` records versions with `ON CONFLICT (version) DO NOTHING`, so
  two concurrent runners cannot fail each other.
- No migration in the list drops or rewrites data.
