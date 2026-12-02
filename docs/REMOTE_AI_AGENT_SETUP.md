# Remote AI coding agent — setup

## Architecture and access modes

The on-demand cloud coding agent runs in GitHub Actions using Cloudflare Workers
AI model `@cf/zai-org/glm-4.7-flash`. It checks out both coordinated
repositories. The model process receives no GitHub token, has no arbitrary
shell access, and cannot write directly to GitHub. A separate publisher creates
a branch and pull request from an exact validated list of requested files.

Two owner-triggered modes are available:

- **Test-only mode:** up to five Python test files. The existing exact-file
  validation and automatic-merge gate remain unchanged and apply only here.
- **Project mode:** up to 15 explicitly named production source, test,
  documentation, and ordinary project configuration files. Project-mode PRs
  are never automatically merged; they require human review and explicit merge.

Project mode can edit application code, providers/adapters, database access
code, prediction/scoring code, tests and project documentation/configuration.
It cannot edit GitHub workflows, cloud-agent security scripts, secrets or
credentials, dependency manifests/lockfiles, deployment permissions,
migrations, generated datasets/reports/diagnostics, or live database state.
The model never receives the GitHub token. Test execution uses fixed offline
profiles only; no arbitrary shell or model-selected commands are run.

## Zero-cost constraints

- Use Cloudflare Workers Free; do not enable paid overage, prepaid credits or upgrades.
- Use the public repository's standard GitHub-hosted runner.
- If free inference quota is exhausted, inference fails closed.
- This is on-demand, not an always-on server.

## 1. Cloudflare account and token

1. Sign in to Cloudflare dashboard and open Workers AI.
2. Select **Use REST API**, then **Create a Workers AI API Token**.
3. Copy the API token and account ID.
4. Keep both private. Never paste them into chat, issues, source files or logs.

Docs: https://developers.cloudflare.com/workers-ai/get-started/rest-api/
Model: https://developers.cloudflare.com/workers-ai/models/glm-4.7-flash/

## 2. GitHub fine-grained token

Create a fine-grained PAT with resource owner `OpenFooty-Data-Engine`, repository
access limited to exactly `football-prediction-app` and `OpenFooty-Data-Engine`,
and permissions:
- Contents: read/write
- Pull requests: read/write
- Actions: read-only
- Metadata: required read-only default

Do not grant administration, Actions write, secrets, deployments or organization
permissions. The token is used only by private checkout, PR publication and the
test-only merge gate. It is never passed to the model.

## 3. GitHub Actions secrets

In `football-prediction-app` → Settings → Secrets and variables → Actions add:
- `CLOUDFLARE_ACCOUNT_ID`
- `CLOUDFLARE_API_TOKEN`
- `GH_AGENT_TOKEN`

Never commit or share secret values.

## 4. Trigger the agent

The workflow is **Cloud AI Agent - bounded PR proposal**. Start it manually
from Actions or post a command on a pull request as the repository owner.

Test-only commands (existing behavior):
```text
/cloud-agent run app test_competition_candidate_engine_reconciliation.py
/cloud-agent run engine tests/test_example.py
```

Project-mode command syntax:
```text
/cloud-agent project app app.py,src/providers/example.py,tests/test_example.py,docs/architecture.md :: Implement the requested engineering change while preserving existing project invariants
/cloud-agent project engine src/collector/source_catalogue.py,tests/test_source_catalogue.py,docs/architecture.md :: Add deterministic source catalogue validation
```

Use exact comma-separated paths. Project mode accepts up to 15 unique files.
The task is limited to 1,800 characters. The comment trigger accepts only the
exact repository owner account and only from a pull-request conversation.

Manual workflow dispatch exposes an access-mode choice, task, repository and
exact target-file list. The comment trigger is also owner-only.

## 5. Safety and project invariants

- The two repositories retain separate responsibilities and coordinated contracts.
- Owner authorization covers publicly accessible source data for project use;
  technical access controls, credentials, quotas, rate limits and provider
  restrictions remain respected.
- There is no artificial daily fixture-count cap: any count supported by valid
  source data and system capacity is allowed.
- Never fabricate or impute missing values or infer unverified fixture/team
  identities; do not silently promote unverified records to prediction-ready.
- Preserve TVD, prediction weights, recency weighting and provenance unless
  the owner explicitly changes those rules.
- Natural collection, fixture discovery, prediction and training are not run
  by this agent workflow. A task must not turn these on implicitly.
- Project-mode PRs always require human review and explicit merge.
- Only exact test-only PRs can pass the existing automatic-merge gate.
