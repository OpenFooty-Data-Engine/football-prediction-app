# Owner sign-off bootstrap and protected-change design

**Status:** design and current-control audit only. This document does not authorize a merge or change the access policy.

## Source snapshot

The implementation references below were inspected on App `main`:

- `scripts/cloud_agent/signoff_merge.py` — blob `aaa628ac49f3ae7ad34a9c1e7421b7d7448f7774`
- `scripts/cloud_agent/access_policy.py` — blob `2e57857735223b2c2f5e483ac4b93b758d632343`
- `scripts/cloud_agent/publish_pr.py` — blob `6cf0d64d98dfe178821a12ab13adfaebd6009d45`

## Current owner-signoff gate

This is an authenticated, exact-SHA merge operation, not a general PR approval.

1. The command must be posted as a PR conversation comment in the public App control repository by the configured owner account.
2. The command contains a full 40-character SHA. For an App PR, its number is taken from the conversation containing the command.
3. The target PR must be open, non-draft, based on `main`, have same-repository head and base, and be authored by the owner.
4. Its head SHA must still equal the signed SHA. The gate fetches the complete changed-file list, rejects an empty or over-15-file list, requires owner-signoff paths, and checks every changed file is added/modified and safe for project mode (except the exact bootstrap exception).
5. All PR-event workflow runs for that PR and SHA must be completed successfully. The gate fetches the PR and checks the SHA again, then repeats the workflow check immediately before merge.

- **Evidence — `scripts/cloud_agent/signoff_merge.py:22-32` (blob `aaa628ac49f3ae7ad34a9c1e7421b7d7448f7774`)**
- **Excerpt —** `is_owner_comment` compares the comment author's login to `OWNER`; `parse_command` accepts only exact full-SHA command forms.
- **Evidence — `scripts/cloud_agent/signoff_merge.py:34-42` (same blob)**
- **Excerpt —** `get_runs` filters PR-event runs by exact SHA and PR number, rejects failed/cancelled runs, and requires every relevant run to be completed successfully. Manual eligibility requires an `agent/` or `monitor/` branch plus the literal marker `Owner sign-off eligibility: exact-SHA owner command.`
- **Evidence — `scripts/cloud_agent/signoff_merge.py:52-92` (same blob)**
- **Excerpt —** the handler verifies owner comment, PR conversation, state/base/head/author/branch identity and exact SHA; checks changed files and path policy; repeats SHA/check validation; and merges with GitHub's expected-SHA parameter.

## Path policy and bootstrap exception

The policy distinguishes a path that *requires owner sign-off* from a path that is *eligible for the ordinary owner-sign-off merge path*.

- **Evidence — `scripts/cloud_agent/access_policy.py:4-18` (blob `2e57857735223b2c2f5e483ac4b93b758d632343`)**
- **Excerpt —** `requires_owner_signoff` returns true for every workflow YAML, explicit `OWNER_SIGNOFF_PATHS`, and every `docs/verification/` path.
- **Evidence — `scripts/cloud_agent/access_policy.py:21-43` (same blob)**
- **Excerpt —** `safe_relative` rejects the two protected workflow files, rejects all `scripts/cloud_agent/` paths except `patch_agent.py`, `role_contract.py`, and `auto_merge_pr.py`, and applies secret/dependency/data restrictions. `safe_target('project')` delegates to this policy.
- **Evidence — `scripts/cloud_agent/signoff_merge.py:11-13,44-49,79-84` (blob `aaa628ac49f3ae7ad34a9c1e7421b7d7448f7774`)**
- **Excerpt —** the one-time bootstrap exception is bound to PR #739, one exact branch, title, body phrase and ten-path set; other PRs must pass `safe_target('project')` for every file.

Consequences:
- An ordinary workflow such as `.github/workflows/streamlit-deployment-verification.yml` or `.github/workflows/openfooty-app-identity-bridge-probe.yml` requires owner sign-off but can be eligible if all other checks pass.
- `.github/workflows/cloud-ai-agent-pr-only.yml`, `.github/workflows/cloud-agent-owner-signoff.yml`, `scripts/cloud_agent/access_policy.py`, and `scripts/cloud_agent/publish_pr.py` are not eligible for ordinary project sign-off. Do not bypass this by renaming a branch or adding a marker.

## Why publisher PR #932 is not eligible

At current head `8f8eb131fd68e23c902a8b76fda37ecb3772bed2`, PR #932 changes `scripts/cloud_agent/publish_pr.py`, `scripts/task_dedup/publisher_registry.py`, `.github/workflows/cloud-ai-agent-pr-only.yml`, and task-dedup tests. The first and third paths fail ordinary `safe_target('project')`: all other `scripts/cloud_agent/` files are excluded, and `cloud-ai-agent-pr-only.yml` is explicitly protected. Its head ref is `owner/publisher-cross-run-dedup`, neither the generated `agent/cloud-<run_id>` form nor a manual `agent/`/`monitor/` branch with the exact marker. An earlier SHA command was posted for an earlier head; it is stale after the registry correction changed the head. Even a new SHA command cannot make the branch/path set eligible. PR #932 needs the separately authorized control-plane bootstrap route.

The registry validator on #932 has been corrected to `schema_version: 1`, matching merged main. Its tests and Independent Auditor pass, but technical readiness does not remove the path/branch authorization boundary.

## Two bounded bootstrap designs

### A. Existing exact-manifest bootstrap exception

**Use case:** one explicitly scoped control-plane bootstrap that changes only the exact files already enumerated by the gate.

- **Trust boundary:** owner-authored command in the public App control repo; PR #739 identity/title/body/path manifest; same-repository head/base; exact changed-file status; all exact-SHA checks green.
- **Threats addressed:** extra paths, fork use, branch/author substitution, stale SHA, unrelated PRs claiming bootstrap privileges.
- **Failure modes:** any manifest mismatch, extra/deleted/renamed file, stale SHA, failed/pending check, missing owner command, or incomplete file list rejects merge.
- **Tests:** exact PR number/branch/title/body/path set; missing/extra path; delete/rename; wrong author/repo/base; stale SHA; failed/pending run; incomplete list; merge only with exact owner event.
- **Rollout/rollback:** owner reviews the one-time diff and posts the SHA-bound command. Roll back with a separately reviewed revert PR; never reuse this exception for routine changes.

This is the narrowest current route for the protected files encoded in `BOOTSTRAP_PATHS`. It must not be widened to arbitrary workflows or all of `scripts/cloud_agent/`.

### B. Separate protected-change authorization workflow

**Use case:** future repeatable protected changes that do not fit the one-time manifest.

- **Trust boundary:** separate owner-only workflow and command parser. No model or engineering job may issue authorization. The workflow receives only the owner command, exact PR number/SHA, and fixed allowlisted paths.
- **Threats addressed:** prompt-injected repository content, compromised model output, path traversal, PR author spoofing, stale-SHA races, pagination truncation, self-approval, and passing tests being mistaken for authorization.
- **Required checks:** same-repo/base/owner identity; exact SHA before and after check retrieval; complete changed-file list; exact per-change allowlist; no deletes/renames; all required checks and Independent Auditor success; explicit owner command; audit comment with merge commit.
- **Failure modes:** missing owner identity, path outside manifest, duplicate path, missing/failed check, stale SHA, malformed API response, or concurrent PR update fails closed.
- **Tests:** exact-manifest positive case; every identity mismatch; denied paths; pagination/malformed response; pending/failed checks; SHA mutation between reads; repeated command; merge conflict; audit-comment failure handling.
- **Rollout/rollback:** separate security review and tests, disabled until a human-reviewed pilot passes; rollback by disabling the dedicated workflow and reverting its code, never by broadening permissions.

Design B is **not implemented** here. It would add control-plane code and needs separate security review and owner authorization.

## Current decision

1. Keep the existing exact-SHA owner gate fail-closed.
2. Use ordinary sign-off only for paths passing `safe_target('project')`; workflow paths still require owner action.
3. Use the exact-manifest bootstrap exception only for the exact PR #739 manifest.
4. Do not merge #932 or #935 through ordinary sign-off; their protected paths are intentionally denied.
5. Do not treat passing checks or an auditor packet as owner approval.
6. No access policy, workflow, publisher, credential, database, prediction, ledger, training, model-weight or TVD changes are made by this design.
