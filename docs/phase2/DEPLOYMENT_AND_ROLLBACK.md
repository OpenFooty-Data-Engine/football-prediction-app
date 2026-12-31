# Phase 2 — deployment, rollback and operations

Covers the operator-facing steps for every Phase 2 improvement, across both
repositories. **Phase 2 PRs make no live change by themselves**; the items
below are the approval-gated steps an operator runs after merge.

## 0. Merge order (recommended)

1. Engine WS1 (#1502) — least-privilege runtime role **package** (code+SQL+tests).
2. App Phase 1 (#1077/#1078) then app Wave-2 (WS1 #1079, WS2 #1080, WS3 #TBD).
3. Engine WS4 (#1503 reconciliation + 055 plan; #1504 neon-cleanup + architecture).
All engine PRs are additive/docs-only and do not require a single live step to
merge.

## 1. Runtime role (engine WS1 + app WS1)

- Deploy: apply `scripts/security/roles.sql` on the Layerbase canonical
  database (set the runtime password via `apply_runtime_role.py`); set
  `OPENFOOTY_APP_READONLY_DATABASE_URL` to
  `postgresql://openfooty_app_runtime:<pw>@<pooler>/openfooty?sslmode=require`;
  re-run the deployment health check.
- Verify: `scripts/security/verify_least_privilege.py` (24 positive + 18
  negative PASS), plus the app's prediction views load.
- Rollback: point `OPENFOOTY_APP_READONLY_DATABASE_URL` back at the previous
  read-only credential and `DROP ROLE openfooty_app_runtime` /
  `DROP ROLE openfooty_app_readonly` (no data dependency; grants only).
- Rotate: monthly or on credential incident (see
  `docs/security/runtime_role_rotation_and_deployment.md`).

## 2. Prediction Lab separation (app WS2)

- Deploy:
  1. Confirm `LAB` store exists with `prediction_ledger`/`prediction_stages`.
  2. Run `scripts/prediction_lab/verify_separation.py --canonical-url $CANONICAL --lab-url $LAB` → all PASS.
  3. Apply the printed DROP DDL in a quiet window:
     `DROP TABLE IF EXISTS "public"."schema_migrations"; … "public"."prediction_ledger"; … "public"."prediction_stages";`.
  4. Re-run `verify_separation.py` → canonical objects absent.
- Verify: Lab page still reads/writes; `check_neon_readonly.py` shows legacy
  objects absent/ok.
- Rollback: re-run the app's schema DDL (prediction_ledger + prediction_stages
  (+ runner log)) against the canonical database with a writable owner URL.
  Empty tables → zero data impact in either direction.

## 3. Hibernation + scheduled processing (app WS3)

- Deploy: merge the app WS3 PR; the connection-manager behaviour is already in
  the code path (Phase 1 + WS1). No live step required.
- Opt-in scheduler: run `scheduled-prediction-jobs.yml` via `workflow_dispatch`
  or uncomment its `schedule` block, and add `OPENFOOTY_PREDICTION_DATABASE_URL`
  as a repository secret.
- Verify: run `deployment_smoke_check.py`; confirm boot-with-no-DB import tests
  pass; confirm a cold Layerbase recovers within the wake window.
- Rollback: keep the workflow disabled (default) — nothing else changes.

## 4. Migration 055 (engine WS4-A)

- Deploy (operator-approved window):
  1. `scripts/deploy/check_migration_055_readiness.py --url $CANONICAL` → all PASS.
  2. Apply only `migrations/055_prevent_duplicate_accepted_results.sql`.
  3. Record the ledger row; re-run post-checks (index present, plan uses it,
     duplicate-insert rejected in a rolled-back transaction).
- Rollback: `DROP INDEX openfooty.fixture_results_one_accepted_idx` (metadata-only).

## 5. Ledger/backport normalisation (engine WS4-A)

- Backfill the missing ledger rows (035-046/048/049/053/054) and backport the
  absent migration files (021-030, 056-059) as operator metadata — no SQL
  re-run. Leave 034 empty (documented gap); leave 055 until §4.

## 6. Neon cleanup + architecture (engine WS4-B)

- Docs-only; no deployment step. The updated architecture diagram and
  historical-naming policy live in `docs/phase2/`.

## 7. Acceptance checklist (Phase 2 closeout)

- [ ] WS1: runtime role created live; app read-only URL set; verify script 42/0 PASS against live.
- [ ] WS2: canonical `public` legacy stores absent; Lab owns its stores.
- [ ] WS3: boot-with-no-DB proven; empty ≠ unavailable proven; no keep-alive in place.
- [ ] WS4: ledger normalisation recorded; 055 applied+verified.
- [ ] Backups run on schedule (engine package), not only on change.
- [ ] Architecture diagram matches deployed state.
- [ ] This checklist signed off by the operator.

## 8. Cold-start (no keep-alives)

Nothing in Phase 2 adds a keep-alive. Render hibernation and Layerbase cold
starts are handled by lazy pools + wake-gate retries. If a future operator
retrofit wants a warmth guarantee, the first step is capacity review, not a
ping — see `HIBERNATION_AND_CONNECTIONS.md`.