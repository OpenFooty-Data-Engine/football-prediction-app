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
