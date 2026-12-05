# Protected owner-signoff bootstrap design

**Status: NOT IMPLEMENTED — design only; no policy or workflow change is authorized by this document.**

## Executive decision

Do not rename #932, mark it ready, broaden `safe_target`, or weaken the existing sign-off gate. The current gate has two independent barriers: PR identity/eligibility and changed-path eligibility. #932 fails both. The exact-SHA owner command was posted; absence or mismatch of that command is **not** the recorded cause.

Preferred direction: use a platform-enforced, owner-reviewed one-time bootstrap PR for any initial gate implementation, then (only after separate review) consider a dedicated protected-change workflow. Keep the existing exact #739 exception unchanged. No arbitrary new exception should be added to `signoff_merge.py`.

## 1. Current implementation (main at base 64f8e67028ba539dfb36be026670241c4f6ab67d)

Source references below identify the exact main-branch blobs inspected:

- `scripts/cloud_agent/signoff_merge.py`, blob `aaa628ac49f3ae7ad34a9c1e7421b7d7448f7774`:
  - Lines 22–32 authenticate the owner comment and parse the exact 40-character SHA command.
  - Lines 41–49 define manual eligibility as a `agent/` or `monitor/` branch plus the exact owner-signoff marker, and define the one existing bootstrap exception as PR #739 with exact branch, title, body phrase and exact path set.
  - Lines 62–73 require generated-branch identity or manual eligibility, open/non-draft state, base `main`, same-repository head/base, exact head SHA and owner PR author.
  - Lines 74–85 inspect changed files, require an owner-signoff path, allow only the exact #739 bootstrap path set, otherwise require every file to be added/modified and pass `safe_target('project')`; all matching PR workflow runs must succeed.
  - Lines 86–92 recheck SHA/open state and workflow success before the SHA-bound merge.
- `scripts/cloud_agent/access_policy.py`, blob `2e57857735223b2c2f5e483ac4b93b758d632343`:
  - Lines 10–13 define protected workflows, owner-signoff paths and `requires_owner_signoff`.
  - Lines 21–40 define the project path allowlist. The cloud-agent PR workflow is protected; `scripts/cloud_agent/` only admits three named files, not `publish_pr.py`.
- `scripts/cloud_agent/publish_pr.py`, blob `6cf0d64d98dfe178821a12ab13adfaebd6009d45`, lines 136–153, currently reuses a PR only for the same `agent/cloud-<run_id>` branch. This is run-level idempotency, not the proposed cross-run task registry.
- `.github/workflows/cloud-ai-agent-pr-only.yml`, blob `bc561e8629aec8c3683232f2791fdc52d12cd937`, defines the bounded proposal workflow and its fixed test/publish path. It is itself protected by the path policy.

## 2. Exact #932 rejection analysis

At the reviewed head SHA `5ccdb67e962ba2d98a440a36c058200b83aba2b5`, PR #932 is open, **draft**, based on `main`, same-repository, and authored by the repository owner. The owner posted the exact command:

`/cloud-agent signoff merge 5ccdb67e962ba2d98a440a36c058200b83aba2b5`

The sign-off workflow rejected it with: `Target PR identity, owner authorization eligibility, or exact SHA did not match`.

The source explains the identity failure: the branch is `owner/publisher-cross-run-dedup`; it is not `agent/cloud-<run_id>`, and it does not satisfy the manual `agent/` or `monitor/` prefix plus marker. The PR is also draft, which independently fails the non-draft predicate. Separately, its changed files include `scripts/cloud_agent/publish_pr.py` and `.github/workflows/cloud-ai-agent-pr-only.yml`; both fail `safe_target('project')`. The workflow path is an owner-signoff path, so `requires_owner_signoff` is true. Even after correcting draft/branch identity, the path check would still reject #932. A branch rename or ready-for-review transition is therefore insufficient and must not be used as a workaround.

## 3. Threat model and trust boundaries

Assets: protected workflow execution, publisher credentials, owner authorization, repository integrity, and auditability of every protected change.

Threats: an agent or compromised model attempts to expand its own path permissions; a stale/replayed owner command authorizes a different tree; a PR adds or renames a protected file after review; an incomplete file listing hides a changed path; an agent authors and approves its own change; a concurrent update races the approval; a failed or pending workflow is treated as success.

Trust boundaries:
- The model/agent is untrusted for authorization and has no merge authority.
- The owner GitHub account is the authorizing principal, but a comment alone must never authorize a different PR/tree from the one displayed and reviewed.
- GitHub's repository identity, PR metadata, commit/tree objects, changed-file API and completed check runs are independent evidence that the workflow must re-fetch.
- The protected merge workflow is trusted code and must not be modified by the same unreviewed PR it is asked to authorize.

## 4. Two complete design alternatives

### Design A — one-time platform-reviewed bootstrap PR (preferred for the initial bootstrap)

1. Prepare one narrowly scoped PR from an owner-controlled branch, targeting the canonical same repository's `main`. Do not create a new general exception in `safe_target`.
2. Before merge, the owner independently inspects the full diff and exact head SHA in GitHub. Require all repository branch-protection checks and any configured human review. The owner merges through GitHub's normal UI/platform controls; the agent does not invoke the merge API.
3. The bootstrap PR may add only the explicitly listed bootstrap files. Record the exact repo, PR number, base SHA, head SHA, tree SHA, complete path/status inventory and rationale in the PR description. Reject any rename, deletion, unexpected file, fork, changed base or changed head.
4. This is a human/platform bootstrap, not an automated exception. No token, command parser, workflow, or agent may self-authorize the initial protected policy.
5. After merge, verify the deployed policy and run the negative/positive tests below. Remove temporary operational permissions if any were granted. The #739 exception remains exact and unchanged.

Trust/risk: relies on the repository owner's independent review and GitHub branch protection. It has the smallest new attack surface and avoids creating a second privileged automation before one exists. It is slower and requires the owner to perform the initial merge manually.

### Design B — separate owner-authorized protected-change workflow (possible later, not bootstrap-safe by itself)

1. Add a dedicated workflow only after Design A or an equivalent GitHub-admin-controlled bootstrap. Its code and permissions must be separately reviewed and protected.
2. Accept only an owner-authored command in the control repository. Bind authorization to a one-time manifest containing repository ID/full name, PR number, base ref and SHA, head ref and SHA, tree SHA, exact sorted changed-file paths and statuses, and a cryptographically computed manifest digest.
3. The workflow independently fetches the PR and **all** changed-file pages, rejects pagination truncation, and recomputes the manifest. It checks same-repo head/base, owner PR author, non-draft/open state, base `main`, exact head/tree SHA, allowed file count, allowed statuses, and that every changed path is explicitly in the manifest. It rejects unlisted, renamed, deleted or additional files.
4. The owner command must bind to the manifest digest and expire quickly. Persist a unique nonce/authorization record and atomically consume it before merge; a repeated command, changed SHA/tree, changed path inventory or changed checks must fail. Re-fetch immediately before merge to close races.
5. Only a dedicated, least-privilege GitHub App/workflow may merge. It cannot approve its own PR, change its own permissions, modify the manifest, or broaden its own path allowlist. Require independent human review of the protected workflow and exact-SHA auditor evidence.
6. Roll back by disabling the dedicated workflow and revoking its App permissions; do not fall back to weakening the ordinary project allowlist.

Trust/risk: stronger automation and better repeatability after bootstrap, but materially larger attack surface: manifest storage/consumption, nonce races, workflow permissions, App identity and replay handling. It cannot safely bootstrap itself; the initial workflow must be installed through Design A or equivalent platform-owner action.

| Dimension | Design A: platform-reviewed one-time PR | Design B: separate protected-change workflow |
|---|---|---|
| Initial bootstrap | Owner merges through GitHub after full independent review | Requires Design A or equivalent to install trusted workflow |
| Authorization | Owner's normal GitHub merge action | Owner command bound to one-time manifest digest |
| File integrity | Human verifies exact complete diff and SHA | Workflow re-fetches and recomputes full inventory/tree |
| Replay/race controls | GitHub PR/head checks and branch protection | Expiring nonce, atomic consume, immediate re-fetch |
| Agent authority | No merge token or merge action | Dedicated least-privilege App; no self-approval or policy edits |
| Main risk | Human review error | Workflow/manifest/nonce/permission implementation error |
| Rollback | Revert bootstrap commit; restore branch protection | Disable workflow, revoke App permissions, revert protected code |

## 5. Required test matrix before any automated protected route

| Case | Expected result |
|---|---|
| Exact intended repo, base, owner author, branch, head/tree SHA, manifest and successful checks | Allow only the reviewed exact change |
| Wrong repository, fork, base branch, PR author or branch identity | Reject |
| Draft/closed PR or stale head/tree SHA | Reject |
| Added, renamed, deleted, unlisted or newly protected file | Reject |
| Incomplete or truncated changed-file pagination | Reject |
| Any pending, failed, cancelled or missing required workflow run | Reject |
| Duplicate open PR or ambiguous PR identity | Reject |
| Expired, replayed, already-consumed or altered manifest/nonce | Reject |
| Owner command for one SHA followed by a new commit | Reject |
| Agent/App attempts to approve itself or alter allowlist/workflow permissions | Reject |
| Exact one-time bootstrap file inventory with owner platform review | Permit only the normal GitHub owner merge |

## 6. Rollout and rollback

No implementation is authorized by this proposal. First obtain owner review of the design and threat model. If Design A is selected, prepare a separate minimal bootstrap PR and use normal platform review/branch protection; do not modify #932 or broaden the current allowlist. If Design B is later selected, submit its workflow, manifest schema, storage/nonce mechanism and tests as a separate protected change with exact-SHA review.

Rollback must restore the previous protected workflow/policy state, disable any newly introduced privileged workflow, revoke its App permissions, and preserve the audit record. Never respond to a failed gate by renaming branches, changing draft state, adding broad path exceptions, or merging manually through an agent token.

**Decision requested:** owner review of Design A versus Design B. Until then, #932 remains draft/unmerged and this design remains NOT IMPLEMENTED.
