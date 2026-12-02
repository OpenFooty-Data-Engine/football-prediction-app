# Remote AI coding agent — setup

## Architecture

The first-stage runner is a manually triggered GitHub Actions workflow in this
public repository. It checks out both this repository and the private
`OpenFooty-Data-Engine` repository, then verifies inference through Cloudflare
Workers AI. The intended coding model is
`@cf/zai-org/glm-4.7-flash`.

This initial stage is deliberately a **connectivity check only**. It does not
edit files, create branches, open pull requests, merge code, run data collection,
or trigger predictions. Autonomous coding is a later stage after the credentials,
repository access, tool restrictions, and test policy have been verified.

## Zero-cost constraints

- Use Cloudflare Workers Free and stay within its published free daily inference
  allocation. Do not enable a paid plan or prepaid credits.
- Use the public repository's standard GitHub-hosted runner for the workflow.
  GitHub documents standard runner usage as free for public repositories.
- If the Cloudflare free quota is exhausted, inference should fail closed. Do not
  upgrade automatically or enable paid overage.
- This is an on-demand cloud runner, not an always-on server. A workflow runs
  only when manually dispatched at this stage.

## 1. Cloudflare account and token

1. Sign in to the Cloudflare dashboard and use the Workers AI section.
2. Select **Use REST API**, then **Create a Workers AI API Token**.
3. Copy the API token and the account ID shown by Cloudflare.
4. Keep both values private. Do not paste them into chat, issues, source files,
   workflow logs, or commits.

Cloudflare's REST API guide describes the token creation flow:
https://developers.cloudflare.com/workers-ai/get-started/rest-api/

The selected model's documentation:
https://developers.cloudflare.com/workers-ai/models/glm-4.7-flash/

## 2. GitHub fine-grained token

Create a fine-grained personal access token in GitHub:

1. Set **Resource owner** to `OpenFooty-Data-Engine`.
2. Set repository access to **Only select repositories**.
3. Select exactly:
   - `football-prediction-app`
   - `OpenFooty-Data-Engine`
4. Grant **Contents: Read and write** and **Pull requests: Read and write**.
5. Leave Metadata at its required read-only default.
6. Do not grant administration, Actions, secrets, workflows, deployments, or
   organization permissions. Do not enable automatic expiry exemptions.

The token is used only by the checkout action in this read-only stage. Future
write-capable stages must use a separate, explicitly constrained implementation;
the model process must never receive this token.

## 3. Add GitHub Actions secrets

In the `football-prediction-app` repository, open **Settings → Secrets and
variables → Actions → New repository secret** and add:

| Secret name | Value |
|---|---|
| `CLOUDFLARE_ACCOUNT_ID` | Cloudflare account ID |
| `CLOUDFLARE_API_TOKEN` | Workers AI API token |
| `GH_AGENT_TOKEN` | Fine-grained GitHub token |

Never commit secret values. Do not send them to ChatGPT.

## 4. Run the connectivity check

After the setup pull request is merged:

1. Open the repository's **Actions** tab.
2. Select **Cloud AI Agent - connectivity check**.
3. Select **Run workflow**.
4. Open the run and inspect each step.

A successful run must confirm both repository checkouts and a successful
Cloudflare model response. The workflow does not print credentials.

## Project invariants for the future coding agent

The agent must read and obey both repositories' current project instructions
before proposing changes. In particular:

- The two repositories have separate responsibilities and must remain coordinated.
- Publicly accessible source data is authorized for project use by the owner;
  technical access controls, credentials, quotas, rate limits, and provider
  restrictions must still be respected.
- Do not impose an artificial daily fixture-count cap. The number of fixtures
  may be any number supported by valid source data and system capacity.
- Do not fabricate missing values or infer unverified fixture/team identities.
- Do not silently promote unverified fixtures or provider mappings to
  prediction-ready status.
- Preserve the prediction model weights, recency weighting, TVD behavior, and
  existing data provenance unless the owner explicitly changes those rules.
- Open pull requests for review. Never merge automatically.
- Keep natural collection, fixture discovery, prediction, and training disabled
  unless the task explicitly authorizes that operation.

## Next stage

After the connectivity workflow passes, implement the constrained coding loop:
read/search files, propose bounded patches, run allowlisted tests, create a
separate branch per repository, and open pull requests. No arbitrary shell
execution, secret access, automatic merge, or untrusted pull-request triggers.


## Read-only agent stage

The manual workflow **Cloud AI Agent - read-only audit** is the first agent run.
It accepts one bounded task, checks out both repositories, reads only a fixed
allowlist of instruction/status files, and sends that bounded context to
Cloudflare Workers AI. It produces a Markdown report as a 30-day Actions artifact.

This stage has no patch, shell, git-write, branch-creation, PR-creation, collection,
fixture-discovery, prediction, or training tools. The GitHub token is used only
for the private-repository checkout and is not passed to the Python process.
The model cannot alter the repositories in this stage.

Run it from **Actions → Cloud AI Agent - read-only audit → Run workflow**.
Start with the default audit task. Review the report artifact and workflow logs.

A later write-capable stage must be separately reviewed and tested. It must use
bounded patch application, exact allowlisted test commands, isolated branches,
and PR-only delivery. It must never merge PRs or enable auto-merge. The owner
must explicitly approve each PR before merging.


## Bounded PR-only coding stage (v1)

The manual workflow **Cloud AI Agent - bounded PR proposal** is a separate,
write-capable stage. It accepts one task, one target repository and an exact
list of at most five target paths. In this initial version, targets are limited
to Python test files and Markdown documentation. Production application,
collection, provider, database, prediction, scoring, TVD, model, configuration,
workflow and data files are blocked.

The model process receives only the Cloudflare credentials. It receives no
GitHub token and has no shell or Git write API. It returns complete replacement
contents for the exact target paths; a second validator independently checks
the repository, paths, file count and size before applying them in the isolated
runner checkout.

Only fixed repository CI commands are run:
- App: Python 3.11 compile, unittest discovery and deployment smoke check.
- Engine: Python 3.12 pytest and Ruff checks.

The GitHub token is scoped to the private checkout action and the final,
separate publication step. The publication step revalidates the exact target
set, creates a unique branch and opens a **draft pull request**. It does not
merge, enable auto-merge, alter workflow permissions, or trigger a workflow
dispatch. A failed test prevents publication.

Run it from **Actions → Cloud AI Agent - bounded PR proposal → Run workflow**.
Choose the owning repository and enter the exact test/documentation paths to
change. Do not provide secrets. The initial scope intentionally excludes
production source edits; those require a later separately reviewed expansion
of the path policy. The PR must be reviewed and explicitly approved by the
owner before any merge.

The workflow is manual-dispatch only and does not start natural collection,
fixture discovery, predictions, training, or live provider probes. Engine PR
CI runs offline tests and lint; live source-smoke is configured for pushes to
main, not for these agent-created PRs.
