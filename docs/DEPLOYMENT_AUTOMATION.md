# Automated build and Streamlit release

## What is automated

The app already has a GitHub Actions workflow named **Python tests**. It runs on pull requests targeting `main` and on pushes to `main`. It installs the pinned dependency ranges plus `requirements-dev.txt`, compiles the Python files, runs the full pytest suite, and executes `deployment_smoke_check.py`. CI uses pytest rather than `unittest discover`, because `unittest` does not collect module-level `test_...` functions.

The **Streamlit deployment verification** workflow added alongside this document runs after a successful `Python tests` workflow on a push to `main`. It waits for Streamlit Community Cloud to finish updating the app and polls the Streamlit health endpoint for up to six minutes. It can also be started manually from the Actions tab, and it runs every 30 minutes on a schedule.

Because the health endpoint sits behind the Streamlit auth wall, the workflow also reads the readiness artifact the app commits to `reports/deployment_readiness/latest.json` and the runtime error log at `reports/streamlit_runtime_logs/latest.json`. It classifies the deployment as `running`, `degraded`, `reachable_unverified` or `unreachable`, publishes the app's resource metrics in the step summary, and fails only when the app is demonstrably broken. See `docs/operations/P3_PRODUCTION_RELIABILITY.md`.

## Deployment mechanism

This repository uses Streamlit Community Cloud, not a container deployment platform. When the Streamlit app is connected to this GitHub repository with production branch `main`, Streamlit Community Cloud automatically rebuilds/restarts the app when a new commit reaches that branch. GitHub Actions does not have a supported Streamlit Cloud deployment API in this repository; the new workflow verifies the resulting deployment rather than pretending to trigger a deployment.

The health check defaults to the currently documented app URL:

`https://football-prediction-app-keeycyggjqcdavewtugibm.streamlit.app`

If the app URL changes, set the GitHub Actions repository variable `STREAMLIT_APP_URL` to the new HTTPS origin (no path). The workflow uses that variable in preference to the default.

The variable `READINESS_MAX_AGE_MINUTES` (default `180`) controls how old the app's readiness heartbeat may be and still count as `running`.

## Release path

1. Changes are proposed through a pull request to `main`.
2. **Python 3.11 checks** must pass before the PR is considered merge-ready.
3. After the change reaches `main`, Streamlit Community Cloud performs its Git-connected deployment, provided the app is configured to track this repository's `main` branch.
4. The deployment verification workflow checks `/_stcore/health`, reads the readiness artifact and the runtime error log, and records the combined classification plus resource metrics in the Actions run summary.
5. A `degraded` or `unreachable` result is visible as a failed GitHub Actions run; it does not modify application data or roll back a deployment. `reachable_unverified` passes with an explicit note, because an idle app with no session cannot prove it rendered.

## Required repository setting

At the time this automation was added, GitHub reported that the `main` branch was **not protected**. Therefore, CI exists but GitHub does not yet enforce it as a merge gate for every possible direct push. In repository Settings → Branches (or Rules → Rulesets), configure a rule for `main` that requires pull requests and the **Python 3.11 checks** status check. This administrative setting is not changed by the code in this PR.

## Safety boundaries

- No football-provider API calls or natural collection are performed by these build/deployment workflows.
- The CI suite uses the repository's existing tests and local smoke check.
- No secrets or provider credentials are copied into workflow files.
- No predictions, prediction-ledger writes, identity approvals, provider-link changes, database migrations, or model-weight changes are part of deployment automation.
- A successful health check confirms the Streamlit service responds; it does not prove provider credentials, database connectivity, fixture coverage, or prediction readiness.
