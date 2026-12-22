# Automated build and Streamlit release

## What is automated

The app already has a GitHub Actions workflow named **Python tests**. It runs on pull requests targeting `main` and on pushes to `main`. It installs the pinned dependency ranges plus `requirements-dev.txt`, compiles the Python files, runs the full pytest suite, and executes `deployment_smoke_check.py`. CI uses pytest rather than `unittest discover`, because `unittest` does not collect module-level `test_...` functions.

The **Streamlit deployment verification** workflow added alongside this document runs after a successful `Python tests` workflow on a push to `main`. It polls the deployment health endpoint for up to six minutes. It can also be started manually from the Actions tab, and it runs every 30 minutes on a schedule.

The workflow also reads the readiness artifact the app commits to `reports/deployment_readiness/latest.json` and the runtime error log at `reports/streamlit_runtime_logs/latest.json`. It classifies the deployment as `running`, `degraded`, `reachable_unverified` or `unreachable`, publishes the app's resource metrics in the step summary, and fails only when the app is demonstrably broken. See `docs/operations/P3_PRODUCTION_RELIABILITY.md`.

The step summary reports four separate signals, because they fail for different reasons:

- the workflow itself reached the end (so the job is green);
- the HTTP health endpoint answered;
- the application rendered at least once recently, proven by a fresh readiness heartbeat;
- the commit in that heartbeat is the head of `main`.

A commit mismatch is a warning, not a failure: Render deploys asynchronously, so for a few minutes after a merge the running build is legitimately older than the branch head. A mismatch that persists means the deployment failed or the service is pinned to another ref.

## Deployment mechanism

Production runs on the Render service **`openfooty-football-prediction-app`** at:

`https://openfooty-football-prediction-app.onrender.com`

Render deploys from this repository's `main` branch and exposes the deployed commit to the process as `RENDER_GIT_COMMIT`. `build_info.py` turns that into the build tag shown in the app caption and in the readiness heartbeat, so the heartbeat names the commit that produced it instead of a hand-written date. GitHub Actions does not trigger the Render deployment; the workflow verifies the resulting deployment.

The health check defaults to that Render origin. If the deployment URL changes, set the GitHub Actions repository variable `OPENFOOTY_DEPLOYMENT_URL` to the new HTTPS origin (no path).

The retired Streamlit Community Cloud address
`https://football-prediction-app-keeycyggjqcdavewtugibm.streamlit.app` is never a valid verification target. It answered for a different app, so a green run against it proved nothing about production. The workflow now fails on any `*.streamlit.app` host, which also protects against a stale repository variable.

`deployment_smoke_check.py` keeps its default behaviour of checking code only. It reports `deployment_verified: false` unless it is given `--deployment-url`, and it refuses any origin other than the production one. A passing import check is therefore never readable as evidence that the deployment is healthy.

## Render service settings

These are dashboard settings, not files in this repository. They are recorded here so the deployed configuration can be checked against the code.

- **Health check path**: `/_stcore/health`, which is the path Streamlit serves and the path `deployment_smoke_check.HEALTH_PATH` probes. Without a health check path Render decides liveness from the port alone, so a process that answers TCP but cannot render is reported healthy.
- **Branch**: `main`, with auto-deploy enabled. A push to `main` starts a deploy; a deploy that fails leaves the previous commit running, which is why the verification workflow compares the deployed commit with `main` instead of trusting the push.
- **Environment variables** (values are never copied into the repository): `OPENFOOTY_APP_READONLY_DATABASE_URL` for the canonical `openfooty.v_prediction_*` views, `OPENFOOTY_PREDICTION_DATABASE_URL` for the Prediction Lab store, and optionally `GITHUB_REPORT_TOKEN` to publish the readiness heartbeat.
- **Platform `DATABASE_URL`**: Render also injects `DATABASE_URL` for an attached database. `database_connection.environment_database_url` deliberately ignores it, because that credential is usually the writable owner and the app advertises read-only access. Only the explicit read-only name is honoured, and the Prediction Lab reads `OPENFOOTY_PREDICTION_DATABASE_URL` first.

### Confirming what production is running

A successful push, a green workflow and even a passing health probe do not prove that the new commit is serving traffic. Render keeps the previous commit running when a deploy fails, so the running commit has to be read from the host:

```bash
curl -s https://openfooty-football-prediction-app.onrender.com/app/static/build.json
```

The application writes that document at startup through `build_info.write_build_identity` and Streamlit serves it from `static/` because `server.enableStaticServing` is on. It holds identity only:

| Field | Meaning |
| --- | --- |
| `commit` | the full 40-character commit from `RENDER_GIT_COMMIT` |
| `built_at_utc` | when the process published the document |
| `python` | the interpreter the deployed process is running |
| `environment` | `render` or `local` |
| `release`, `application`, `schema` | which build document and app this is |

It never carries a credential, a connection string or any environment value. An unexpected field makes the verifier reject the document instead of trusting part of it.

Streamlit runs the application script inside a session, so the document appears on the first page load. On a cold service that nobody has opened, the path answers with the application shell; the verifier reports `identity_missing` and the workflow opens the page once before deciding.

### Release verification

`streamlit-deployment-verification.yml` calls `deployment_smoke_check.verify_release`, which is fail-closed: only `verified` passes.

| State | Meaning |
| --- | --- |
| `verified` | health answered and production serves the expected commit |
| `wrong_origin` | the target is not the canonical HTTPS production origin, or it redirected elsewhere |
| `unhealthy` | the health endpoint did not answer `ok` |
| `identity_missing` | the build document is not published, so the commit cannot be established |
| `identity_invalid` | a document exists but is malformed, carries unexpected fields or a short commit |
| `commit_mismatch` / `timeout` | production serves a different commit and did not catch up within the window |

The origin is defined once, in `deployment_smoke_check.PRODUCTION_ORIGIN`. `OPENFOOTY_DEPLOYMENT_URL` may only repeat it; any other value fails rather than probing somewhere else. Commits are compared as full 40-character identifiers, and a short SHA is not an identity. Redirects are never followed, so a 3xx is a failure that records only the redirect host.

### Least-privilege grants

The production role `openfooty_prediction_app` currently holds `SELECT`, `INSERT`, `UPDATE` and `DELETE` on all five Prediction Lab tables, because the writer scripts share its credential. The application does not need the write grants: no UI module reaches a write entry point (`tests/test_app_write_paths.py` enforces this) and every read path opens a read-only transaction.

The narrower arrangement, to apply only after confirming the writer scripts use a different credential:

- `SELECT` on `prediction_ledger`, `prediction_stages`, the benchmark table, the staging table and the migration table.
- `INSERT`/`UPDATE`/`DELETE` only for a writer role used by `scripts/apply_schema_migrations.py`, `scripts/run_prediction_stage.py` and `scripts/backfill_ledger_duplicates.py`.
- `prediction_ledger` is append-and-supersede, so the writer role needs `UPDATE` for the supersession marker; a `SELECT`-only application role is compatible with every page.

Do not change these grants before checking that no scheduled automation connects with the application credential.

## Python runtime

`.python-version` pins the interpreter the host installs. The **Python runtime checks** CI job installs that same file, so the deployment cannot run an interpreter the suite never tested. The **Python 3.11 checks** job stays as it is because branch protection requires that exact check name; it is the compatibility floor, not a description of production.

The variable `READINESS_MAX_AGE_MINUTES` (default `180`) controls how old the app's readiness heartbeat may be and still count as `running`.

## Release path

1. Changes are proposed through a pull request to `main`.
2. **Python 3.11 checks** and **Python runtime checks** must pass before the PR is considered merge-ready.
3. After the change reaches `main`, Render performs its Git-connected deployment of the production service.
4. The deployment verification workflow checks `/_stcore/health`, reads the readiness artifact and the runtime error log, and records the combined classification, the deployed commit against `main`, and resource metrics in the Actions run summary.
5. A `degraded` or `unreachable` result is visible as a failed GitHub Actions run; it does not modify application data or roll back a deployment. `reachable_unverified` passes with an explicit note, because an idle app with no session cannot prove it rendered.

## Required repository setting

At the time this automation was added, GitHub reported that the `main` branch was **not protected**. Therefore, CI exists but GitHub does not yet enforce it as a merge gate for every possible direct push. In repository Settings → Branches (or Rules → Rulesets), configure a rule for `main` that requires pull requests and the **Python 3.11 checks** status check. This administrative setting is not changed by the code in this PR.

## Safety boundaries

- No football-provider API calls or natural collection are performed by these build/deployment workflows.
- The CI suite uses the repository's existing tests and local smoke check.
- No secrets or provider credentials are copied into workflow files.
- No predictions, prediction-ledger writes, identity approvals, provider-link changes, database migrations, or model-weight changes are part of deployment automation.
- A successful health check confirms the Streamlit service responds; it does not prove provider credentials, database connectivity, fixture coverage, or prediction readiness.

## Recovery steps

| Symptom | What it means | What to do |
| --- | --- | --- |
| Prediction Lab says no database is configured | `OPENFOOTY_PREDICTION_DATABASE_URL` (or the legacy `DATABASE_URL` secret) is unset | Set it on the host to the Prediction Lab database. Do not point it at the canonical read-only database |
| Prediction Lab says the credential was rejected | the role cannot authenticate | Check the role name and password on the host. The page never prints the driver message |
| Prediction Lab says the schema does not match | migrations are behind | Run `python scripts/apply_schema_migrations.py --database-url "$OPENFOOTY_PREDICTION_DATABASE_URL" --apply` |
| `identity_missing` | the build document is not published | Open the app once, then re-run the workflow. If it stays missing, the running build predates static serving, which means the deploy never landed |
| `commit_mismatch` / `timeout` | production serves another commit | Read the Render service Events tab for the failed deploy, fix the build, and redeploy. Do not treat a green workflow as a deployment |
| `wrong_origin` | the verification target is not production | Unset or correct `OPENFOOTY_DEPLOYMENT_URL`; the canonical origin lives in `deployment_smoke_check.py` |
| Deployed `python` differs from `.python-version` | the host ignored the pin | Confirm the Render service uses the repository's Python version setting and that no `runtime.txt` overrides it |
