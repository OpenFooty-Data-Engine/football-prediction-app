# Automated build and Streamlit release

## What is automated

The app already has a GitHub Actions workflow named **Python tests**. It runs on pull requests targeting `main` and on pushes to `main`. It installs the pinned dependency ranges plus `requirements-dev.txt`, compiles the Python files, runs the full pytest suite, and executes `deployment_smoke_check.py`. CI uses pytest rather than `unittest discover`, because `unittest` does not collect module-level `test_...` functions.

The **Streamlit deployment verification** workflow decides whether the release is live. It runs after a successful **Python tests** workflow on a push to `main`, every 30 minutes on a schedule, and on demand.

It answers one question: is the expected commit serving production traffic? A health probe alone cannot answer that, and neither can a green workflow, so the workflow calls `deployment_smoke_check.verify_release` and fails unless the release verifies. There is no partial pass: a reachable host running an older commit is a failed release.

The step summary records the release state, the expected and deployed commits, the deployed interpreter, the health result and the observations the verifier collected while it waited.

## Deployment mechanism

Production runs on the Render service **`openfooty-football-prediction-app`** at:

`https://openfooty-football-prediction-app.onrender.com`

Render builds this repository's `main` branch and exposes the deployed commit to the process as `RENDER_GIT_COMMIT`. `build_info.py` turns that into the build tag shown in the app caption, the build identity document described below and the optional readiness heartbeat, so none of them carries a hand-written date. GitHub Actions does not trigger the Render deployment; the workflow verifies the resulting deployment.

The canonical origin is defined once, as `deployment_smoke_check.PRODUCTION_ORIGIN`. The repository variable `OPENFOOTY_DEPLOYMENT_URL` may repeat it and nothing else: another host, an `http://` origin or a retired host is refused instead of probed, because a check of a different host establishes nothing about production.

`deployment_smoke_check.py` still performs its code checks by default and reports `deployment_verified: false` unless a host was probed. A passing import check is never evidence that a deployment is healthy; only `release_verified: true` is.

### Deploying a merge

The service reports `autoDeploy: yes` with `autoDeployTrigger: commit` on `main`, but auto-deploy has never produced a deployment here. Every entry in the deploy history carries `trigger: api` (or `manual` / `service_updated`), and a push to `main` records no Render event at all, so Render's GitHub connection is not delivering push events for this repository. Until an owner reconnects the integration in Render's dashboard, deploy the merged commit explicitly and pin it:

```bash
curl --fail-with-body \
  --request POST \
  "https://api.render.com/v1/services/srv-dcl6cjl9fdbs73c5dji0/deploys" \
  --header "Authorization: Bearer ${RENDER_API_KEY}" \
  --header "Content-Type: application/json" \
  --data '{"commitId":"<full 40-character sha>","clearCache":"do_not_clear"}'
```

Check the created deploy's `commit.id` against the expected SHA and its `trigger` field: `api` confirms the manual path, and a commit trigger would mean the integration had recovered. A deploy that finishes `live` still proves nothing about the commit until `/app/static/build.json` names it and `deployment_smoke_check.py --expected-commit` reports `verified`.

## Render service settings

These are dashboard settings, not files in this repository. They are recorded here so the deployed configuration can be checked against the code.

- **Start command**: `python start_server.py`. It publishes the build identity and then `exec`s `streamlit run app.py --server.address 0.0.0.0 --server.port $PORT`. Running `streamlit run app.py` directly still serves the app, but publishes no identity, and the release verifier then fails closed.
- **Health check path**: `/_stcore/health`, which is the path Streamlit serves and the path `deployment_smoke_check.HEALTH_PATH` probes. Without a health check path Render decides liveness from the port alone, so a process that answers TCP but cannot render is reported healthy.
- **Branch**: `main`, with auto-deploy enabled in the dashboard. It is not delivering: pushes to `main` record no Render deploy event, so a merge is deployed through the API (see Deploying a merge). A deploy that fails leaves the previous commit running, which is why the verification workflow compares the deployed commit with `main` instead of trusting the push.
- **Environment variables** (values are never copied into the repository): `OPENFOOTY_APP_READONLY_DATABASE_URL` for the canonical `openfooty.v_prediction_*` views, `OPENFOOTY_PREDICTION_DATABASE_URL` for the Prediction Lab store, and optionally `GITHUB_REPORT_TOKEN` for the readiness heartbeat. Release verification does not need that token: the build identity document is public.
- **Platform `DATABASE_URL`**: Render also injects `DATABASE_URL` for an attached database. `database_connection.environment_database_url` deliberately ignores it, because that credential is usually the writable owner and the app advertises read-only access. Only the explicit read-only name is honoured, and the Prediction Lab reads `OPENFOOTY_PREDICTION_DATABASE_URL` first.

### Confirming what production is running

A successful push, a green workflow and even a passing health probe do not prove that the new commit is serving traffic. Render keeps the previous commit running when a deploy fails, so the running commit has to be read from the host:

```bash
curl -s https://openfooty-football-prediction-app.onrender.com/app/static/build.json
```

`start_server.py` writes that document before it starts Streamlit, through `build_info.publish_build_identity`, and Streamlit serves it from `static/` because `server.enableStaticServing` is on. The write happens once, at process start, so the document is already there when the first health or identity probe arrives — no visitor, page load or browser session is involved. It holds identity only:

| Field | Meaning |
| --- | --- |
| `commit` | the full 40-character commit from `RENDER_GIT_COMMIT` |
| `built_at_utc` | when the running process published the document |
| `python` | the interpreter the deployed process is running |
| `environment` | `render` or `local` |
| `release`, `application`, `schema` | which build document and app this is |

It never carries a credential, a connection string or any environment value. An unexpected field makes the verifier reject the document instead of trusting part of it.

The document names the commit Render reports as deployed, never the current head of `main`, so it cannot be satisfied by a push that never deployed. Publication is idempotent on one filesystem: a process that finds a document naming its own commit leaves it untouched, so two workers sharing a disk cannot race another writer. Render starts each container with an empty filesystem, so a restart republishes the same commit with a new `built_at_utc` — the commit is what identifies the build, and it does not change across a restart. When the host reports no commit, or the destination cannot be written, the process exits instead of serving a release nobody can identify.

Streamlit runs the application script inside a session, so the page no longer publishes anything: an identity that depended on a session left a freshly deployed instance unverifiable until somebody opened it. `tests/test_build_identity_startup.py` pins the new contract — publication before the server starts, idempotence across restarts, atomic replacement, and an explicit failure when publication is impossible.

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

The production role `openfooty_prediction_app` currently holds `SELECT`, `INSERT`, `UPDATE` and `DELETE` on every Prediction Lab table, because the writer scripts share its credential. The application does not need the write grants: no UI-surface module reaches a write entry point (`tests/test_app_write_paths.py` enforces this against the real functions) and every read path opens a read-only transaction.

The tables are `prediction_ledger`, `prediction_stages`, `schema_migrations`, `tipmaster_benchmark_records` and `upcoming_fixture_staging` (**Historical record.** the fourth name survives from the retired provider; it is listed only because a grant exists on it). The first three are created by this repository's migrations or read by the application. The last two are referenced by no module, script, workflow or SQL file, so the current grants on them serve nothing in this repository.

The narrower arrangement, to apply only after confirming that every writer script uses a different credential, is a proposal in `docs/PREDICTION_LAB_DATABASE_ACCESS.md`. That document inventories each statement, the code path behind it and the rollback for every removal. No grant has been changed.

Do not change grants before checking that no scheduled automation connects with the application credential.

## Python runtime

`.python-version` pins the interpreter the host installs. The **Python runtime checks** CI job installs that same file, so the deployment cannot run an interpreter the suite never tested. The **Python 3.11 checks** job stays as it is because branch protection requires that exact check name; it is the compatibility floor, not a description of production.

## Resource metrics

Every run publishes a resource-metrics block in the Actions summary, from the heartbeat the application commits to `reports/deployment_readiness/latest.json`. The block lists what the deployed process reported:

| Field | Meaning |
| --- | --- |
| `rss_mb` | resident set size at the time of the heartbeat |
| `max_rss_mb` | peak resident set size of that process |
| `uptime_seconds` | how long the process had been running |
| `cpu_user_seconds`, `cpu_system_seconds` | CPU time consumed so far |
| `python_version` | interpreter of the deployed process |
| `streamlit_version` | Streamlit version serving the app |
| `platform` | host platform string |
| `pid` | process identifier |

This is secondary telemetry. It never changes the release decision: the metrics step runs with `if: always()` and `continue-on-error: true`, so it publishes after a failed release too, and it cannot fail the job. It needs no token, because the heartbeat is a repository file, not an API response.

When no heartbeat exists the block says so — `Unavailable: no readiness heartbeat has been published (not_published)` — instead of showing an empty table. A stale heartbeat is published with its age and marked stale. An absent, malformed or oversized heartbeat is reported as unavailable and never as a successful deployment.

`READINESS_MAX_AGE_MINUTES` (default `180`) is the age window used only to label the metrics block fresh or stale. The release decision does not read it: the build identity document has no expiry.

## Release path

1. Changes are proposed through a pull request to `main`.
2. **Python 3.11 checks** and **Python runtime checks** must pass before the PR is considered merge-ready.
3. After the change reaches `main`, verify whether Render has created a deployment for the exact merge commit. This service has not been receiving Git-connected deploy events; until that integration is repaired and verified, an operator must trigger a Render API deployment pinned to the full 40-character merge SHA. Do not assume a merge alone deploys production.
4. The deployment verification workflow compares the commit published at `/app/static/build.json` with the commit being verified, and records the release state, both commits, the deployed interpreter and the health result in the Actions run summary.
5. Any state other than `verified` fails the run. The workflow does not modify application data or roll back a deployment.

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
| `identity_missing` | the build document is not published | The running build predates `start_server.py`, which means the deploy never landed. Redeploy the merged commit and re-run the workflow |
| `commit_mismatch` / `timeout` | production serves another commit | Read the Render service Events tab for the failed deploy, fix the build, and redeploy. Do not treat a green workflow as a deployment |
| `wrong_origin` | the verification target is not production | Unset or correct `OPENFOOTY_DEPLOYMENT_URL`; the canonical origin lives in `deployment_smoke_check.py` |
| Deployed `python` differs from `.python-version` | the host ignored the pin | Confirm the Render service uses the repository's Python version setting and that no `runtime.txt` overrides it |
