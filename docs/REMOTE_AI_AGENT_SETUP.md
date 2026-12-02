# Remote AI coding agent — setup

## Architecture

The cloud coding agent runs on demand in GitHub Actions and uses Cloudflare
Workers AI model `@cf/zai-org/glm-4.7-flash`. It can read the coordinated
public app and private data-engine repositories, but its model process receives
no GitHub token and has no arbitrary shell or Git write capability.

The agent proposes changes only to explicitly named Python test files (up to
five per run). A separate publisher validates the exact paths, creates a
branch and opens a pull request. A separate merge gate checks the PR's
provenance, exact changed-file list and GitHub Actions workflow runs before it can squash
merge. Any timeout, missing check, failed check, changed head SHA, unexpected
file, or API error leaves the PR unmerged.

## Zero-cost constraints

- Use Cloudflare Workers Free and stay within its published free daily inference
  allocation. Do not enable a paid plan or prepaid credits.
- Use the public repository's standard GitHub-hosted runner for the workflow.
- If the Cloudflare free quota is exhausted, inference should fail closed. Do not
  upgrade automatically or enable paid overage.
- This is an on-demand cloud runner, not an always-on server.

## 1. Cloudflare account and token

1. Sign in to the Cloudflare dashboard and use the Workers AI section.
2. Select **Use REST API**, then **Create a Workers AI API Token**.
3. Copy the API token and the account ID shown by Cloudflare.
4. Keep both values private. Do not paste them into chat, issues, source files,
   workflow logs, or commits.

Cloudflare REST API guide:
https://developers.cloudflare.com/workers-ai/get-started/rest-api/

Selected model documentation:
https://developers.cloudflare.com/workers-ai/models/glm-4.7-flash/

## 2. GitHub fine-grained token

Create a fine-grained personal access token:

1. Set **Resource owner** to `OpenFooty-Data-Engine`.
2. Set repository access to **Only select repositories**.
3. Select exactly:
   - `football-prediction-app`
   - `OpenFooty-Data-Engine`
4. Grant:
   - **Contents: Read and write**
   - **Pull requests: Read and write**
   - **Actions: Read-only** (to verify completed pull-request workflow runs)
5. Leave Metadata at its required read-only default.
6. Do not grant administration, Actions write access, secrets, workflows, deployments, or
   organization permissions.

The token is used by the private-repository checkout, bounded PR publisher and
separate merge gate. It is never passed to the model process. No workflow
dispatch or Actions write permission is needed.

## 3. Add GitHub Actions secrets

In the `football-prediction-app` repository, open **Settings → Secrets and
variables → Actions → New repository secret** and add:

| Secret name | Value |
|---|---|
| `CLOUDFLARE_ACCOUNT_ID` | Cloudflare account ID |
| `CLOUDFLARE_API_TOKEN` | Workers AI API token |
| `GH_AGENT_TOKEN` | Fine-grained GitHub token |

Never commit secret values. Do not send them to ChatGPT.

## 4. Run the connectivity and read-only stages

The **Cloud AI Agent - connectivity check** confirms both repository checkouts
and a successful Cloudflare model response. The **Cloud AI Agent - read-only
audit** reads a fixed allowlist of project instructions/status files and
produces a Markdown report artifact. Neither stage modifies repositories or
starts collection, fixture discovery, predictions or training.

## 5. Run the bounded coding agent

The **Cloud AI Agent - bounded PR proposal** can be started in either of two ways:

- **Actions dispatch:** open Actions, select the workflow, and choose Run workflow.
- **PR comment:** on any pull request in this repository, post one exact command:

```text
/cloud-agent run app test_competition_candidate_engine_reconciliation.py
```

For the private data-engine repository, use:

```text
/cloud-agent run engine tests/test_example.py
```

The comment trigger accepts only the repository owner's GitHub account,
requires a PR conversation, and accepts a fixed command shape. It does not
accept arbitrary shell commands or arbitrary task prose. The command can list
up to five comma-separated Python test paths.

The agent is limited to Python test files in the repository root named
`test_*.py` or under `tests/`. It cannot edit production source, workflows,
credentials, dependencies, provider/collector code, database code, prediction
or scoring logic, TVD, model settings, fixture data, ledgers or reports.

## 6. Automatic merge conditions

Automatic merging is enabled only for PRs created by this bounded workflow.
The merge gate requires all of the following:

1. The fixed offline test profile passes before publication.
2. The PR branch is exactly `agent/cloud-<workflow-run-id>`, targets `main`,
   and its title/body prove which workflow run created it.
3. The changed-file list equals the requested target-file list exactly.
4. Every changed file is an added or modified Python test file; deletes,
   renames, unexpected paths and extra files are rejected.
5. At least one GitHub workflow run exists for the PR head SHA, and every workflow run
   run completes with conclusion `success`.
6. The PR remains open and its head SHA and file list remain unchanged at the
   final pre-merge check.

Only then does the workflow request a squash merge pinned to that exact head
SHA. If workflow runs are missing, pending beyond 20 minutes, failing, cancelled, or
the GitHub API denies access, the PR remains open and the workflow fails.
This does not enable auto-merge for unrelated PRs or grant unrestricted merge
rights to the model.

## Project invariants

- The two repositories have separate responsibilities and must remain coordinated.
- Publicly accessible source data is authorized for project use by the owner;
  technical access controls, credentials, quotas, rate limits and provider
  restrictions must still be respected.
- Do not impose an artificial daily fixture-count cap. The number of fixtures
  may be any number supported by valid source data and system capacity.
- Do not fabricate missing values or infer unverified fixture/team identities.
- Do not silently promote unverified fixtures or provider mappings to
  prediction-ready status.
- Preserve prediction weights, recency weighting, TVD behavior and provenance
  unless the owner explicitly changes those rules.
- Automatic merge is limited to the test-only cloud-agent PR path described
  above. All other project PRs remain review-and-approval work.
- Keep natural collection, fixture discovery, prediction and training disabled
  unless a task explicitly authorizes that operation.
