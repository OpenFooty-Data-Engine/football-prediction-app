# Automated build and Streamlit release

## What is automated

The app already has a GitHub Actions workflow named **Python tests**. It runs on pull requests targeting `main` and on pushes to `main`. It installs the pinned dependency ranges, compiles the Python files, runs the full unittest suite, and executes `deployment_smoke_check.py`.

The **Streamlit deployment verification** workflow added alongside this document runs after a successful `Python tests` workflow on a push to `main`. It waits for Streamlit Community Cloud to finish updating the app and polls the Streamlit health endpoint for up to six minutes. It can also be started manually from the Actions tab.

## Deployment mechanism

This repository uses Streamlit Community Cloud, not a container deployment platform. When the Streamlit app is connected to this GitHub repository with production branch `main`, Streamlit Community Cloud automatically rebuilds/restarts the app when a new commit reaches that branch. GitHub Actions does not have a supported Streamlit Cloud deployment API in this repository; the new workflow verifies the resulting deployment rather than pretending to trigger a deployment.

The health check defaults to the currently documented app URL:

`https://football-prediction-app-evzek8cthsuavun8hanejj.streamlit.app`

If the app URL changes, set the GitHub Actions repository variable `STREAMLIT_APP_URL` to the new HTTPS origin (no path). The workflow uses that variable in preference to the default.

## Release path

1. Changes are proposed through a pull request to `main`.
2. **Python 3.11 checks** must pass before the PR is considered merge-ready.
3. After the change reaches `main`, Streamlit Community Cloud performs its Git-connected deployment, provided the app is configured to track this repository's `main` branch.
4. The deployment verification workflow checks `/_stcore/health` and records the result in the Actions run summary.
5. A failed health check is visible as a failed GitHub Actions run; it does not modify application data or roll back a deployment.

## Required repository setting

At the time this automation was added, GitHub reported that the `main` branch was **not protected**. Therefore, CI exists but GitHub does not yet enforce it as a merge gate for every possible direct push. In repository Settings → Branches (or Rules → Rulesets), configure a rule for `main` that requires pull requests and the **Python 3.11 checks** status check. This administrative setting is not changed by the code in this PR.

## Safety boundaries

- No football-provider API calls or natural collection are performed by these build/deployment workflows.
- The CI suite uses the repository's existing tests and local smoke check.
- No secrets or provider credentials are copied into workflow files.
- No predictions, prediction-ledger writes, identity approvals, provider-link changes, database migrations, or model-weight changes are part of deployment automation.
- A successful health check confirms the Streamlit service responds; it does not prove provider credentials, database connectivity, fixture coverage, or prediction readiness.
