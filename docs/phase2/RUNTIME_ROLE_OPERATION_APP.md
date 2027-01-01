# Runtime role operation — app side (WS1)

The app never sees a superuser: it reads the canonical world through
`OPENFOOTY_APP_READONLY_DATABASE_URL`, which must point at the dedicated
read-only login `openfooty_app_runtime` (created by the engine package
`scripts/security/roles.sql`; see engine
`docs/security/runtime_role_rotation_and_deployment.md`).

## Env summary

| Setting | Value shape | Notes |
| --- | --- | --- |
| `OPENFOOTY_APP_READONLY_DATABASE_URL` | `postgresql://openfooty_app_runtime:<pass>@<pooler>/openfooty?sslmode=require` | canonical `openfooty` database on Layerbase |
| `OPENFOOTY_PREDICTION_DATABASE_URL` | `postgresql://<lab-role>@<host>/openfooty_prediction_lab?sslmode=require` | separate Prediction Lab store (WS2) |
| `DATABASE_URL` | never used for canonical reads | ignored by the app; only a last-resort legacy Lab source (documented) |

## App-side guards (implemented + tested)

- `database_connection.environment_database_url()` reads **only**
  `OPENFOOTY_APP_READONLY_DATABASE_URL`; a platform-injected `DATABASE_URL` is
  deliberately ignored (the pool also defaults to `read_only=True`).
- `database_connection.environment_prediction_database_url()` reads **only**
  `OPENFOOTY_PREDICTION_DATABASE_URL`.
- `warn_on_obvious_superuser()` prints a loud warning at lookup time whenever a
  configured URL uses the `postgres` account, so a stale staging credential is
  visible immediately instead of silently being used.
- Regression tests: `tests/test_credential_safety.py`,
  `tests/test_schema_migrations.py` (runner never falls back to `DATABASE_URL`),
  `tests/test_prediction_lab_connection.py` (Lab resolution order + source).

## Credential rotation (operator)

1. Apply the engine role package with the new password:
   `OPENFOOTY_RUNTIME_ROLE_PASSWORD=... python scripts/security/apply_runtime_role.py --admin-url "$ADMIN_URL"`
   (idempotent; `ALTER ROLE ... PASSWORD` inside the DO block).
2. Update `OPENFOOTY_APP_READONLY_DATABASE_URL` in the Render dashboard /
   secret store with the new password.
3. Trigger the app's deployment health-check; confirm:
   - views read OK (the engine `verify_least_privilege.py` against the runtime
     login passes),
   - prediction views load in the app,
   - the warning about `postgres` is absent from logs.
4. Verify the old password is rejected in a throwaway client.

Never set `OPENFOOTY_APP_READONLY_DATABASE_URL` to a writable owner URL, and
never put the Prediction Lab URL in the canonical setting.