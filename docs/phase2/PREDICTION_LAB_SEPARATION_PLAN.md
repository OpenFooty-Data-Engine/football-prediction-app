# Prediction Lab separation plan (WS2)

Target: the Prediction Lab's `prediction_ledger` / `prediction_stages` stores
live **only** in the Laboratory database referenced by
`OPENFOOTY_PREDICTION_DATABASE_URL`, never co-located in the canonical
`openfooty` database.

## 1. Current state (verified read-only, 2026-12-31)

| Object | Location | Rows | Meaning |
| --- | --- | --- | --- |
| `public.prediction_ledger` | canonical `openfooty` DB | **0** | legacy app co-located store |
| `public.prediction_stages` | canonical `openfooty` DB | **0** | legacy app co-located store |
| `public.schema_migrations` | canonical `openfooty` DB | 2 | the app's own migration-runner log (app versions 1–2) |
| `openfooty.schema_migrations` | canonical `openfooty` DB | 40 | the **engine's** ledger — must never be touched |

The co-located Legacy stores are empty, so separation is pure removal + a
guard, with zero data migration. This is the best-case outcome and changes the
plan from "export and redirect" to "verify-empty and remove".

## 2. Why the Ledge is safe to empty

The Lab path already resolves its URL strictly from
`OPENFOOTY_PREDICTION_DATABASE_URL` (never the canonical read-only env; see
`tests/test_prediction_lab_connection.py` and Phase 2 WS1's
`test_credential_safety.py`). The engine's `openfooty.schema_migrations` ledger
is in a different schema and is never affected by removing the public-schema
Legacy app tables.

## 3. Steps (operator, approval-gated)

1. Run `scripts/prediction_lab/verify_separation.py --canonical-url $CANONICAL --lab-url $LAB`.
   - All PASS required: Lab owns `prediction_ledger` + `prediction_stages`;
     canonical `public.prediction_ledger`/`public.prediction_stages` are
     **absent or empty**.
   - The script prints (and never executes) the DROP DDL.
2. In a quiet window, apply the printed DDL:
   ```sql
   DROP TABLE IF EXISTS "public"."schema_migrations";
   DROP TABLE IF EXISTS "public"."prediction_ledger";
   DROP TABLE IF EXISTS "public"."prediction_stages";
   ```
3. Post-checks:
   - Re-run `verify_separation.py` → all PASS, all three canonical objects now
     absent.
   - The Lab page still reads/writes (forecast → ledger → evaluation) against
     the Lab DB.
   - `check_neon_readonly.py` reports the legacy objects as absent/ok (see §4).

## 4. Guard (this PR)

- `check_neon_readonly.py` no longer requires `prediction_stages` /
  `prediction_ledger` to exist in the canonical database; it reports them as
  legacy contamination and treats **non-empty** canonical copies as a problem.
- The app-side guards (WS1) keep the canonical read path bound to the
  read-only env and warn on any configured superuser URL, so the app cannot
  drift back into writing canonical co-located stores.

## 5. Rollback

Re-run the app's schema migrations (versions 1–2) against the canonical DB with
a writable owner URL to recreate the three tables, or simply leave them
un-dropped — because they are empty, no data is lost in either direction.
Recreating the stores has no effect on the engine's `openfooty` schema.

## 6. Test coverage

- `tests/test_prediction_lab_separation.py` — drift guard: the DROP DDL
  printed by `verify_separation.py` targets exactly the two legacy stores and
  the app runner log in `public` only, and the script refuses any operational
  ("apply"/"drop") argument.
- Existing: `tests/test_prediction_lab_connection.py`,
  `tests/test_credential_safety.py` (Phase 2 WS1).