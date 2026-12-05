# Agent Deliverable Quality Gate Audit — 2026-12-05

**Audit scope:** current `main` at `64f8e67028ba539dfb36be026670241c4f6ab67d`, plus the explicitly named open PR heads below. This is an evidence audit, not a production-readiness or E2E certification.

## 1. Executive findings

- **Semantic task acceptance is not enforced.** The Independent Auditor checks changed paths, credential patterns, test-signal integrity, PR eligibility and GitHub check state. It does not compare the original owner command and subsequent corrections with the final diff and a task-specific acceptance contract.
- **Cross-run publisher deduplication is not active on main.** Main's publisher reuses a PR only for the same run-specific `agent/cloud-<run_id>` branch. PR #932 contains the proposed task-level integration, but is still draft/unmerged and protected-path signoff was rejected.
- **Retries are bounded and selective, not universal.** Failure context is collected only on later attempts for configured workflows/jobs/steps. Attempt >3 is rejected. Provider quota/manual-diagnosis failures are deliberately not retried unchanged.
- **Green checks and an evidence packet are necessary, not sufficient.** They prove the recorded test/check and policy predicates, not that every owner requirement was met.
- **No end-to-end football prediction pass is established.** PR #907 remains an unrefreshed draft; its latest refresh attempt failed before a new document commit.

## 2. Source-level audit of controls on main

The following exact source blob SHAs were fetched from `main` at the audit base commit.

### 2.1 Independent Auditor — structural/policy checks, not semantic acceptance

`scripts/agent_roles/pr_review.py`, blob `d358908044c42163f1741100017fdd5fd26e09fa`:

- Lines 17–26: `changed_path_findings` flags protected/sensitive paths; `secret_findings` checks credential-like patterns.
- Lines 51–135: test-path discovery and diff inspection; checks removed test functions/assertion signals, missing patches, test-file removal/renames and large net deletions. These are structural signals, not execution or semantic equivalence proofs.
- Lines 137–154: evaluates GitHub check-run completion/conclusions.
- Lines 195–201: fetches the PR at the exact head SHA, paginates changed files, and retrieves check runs.
- Lines 206–217: checks PR eligibility and prevents the Auditor App from approving its own PR. Lines 235–277: runs the structural findings, re-fetches the snapshot before approval, submits an exact-SHA Auditor approval when eligible, and records repository, PR number, SHA, paths, findings and check labels. The report does not contain the originating owner command, correction history, task-specific acceptance criteria or a semantic comparison result.
- Lines 290–327: Evidence Review republishes the same changed-path, credential, test-integrity and check-state findings in an owner-review packet. It is not an independent task-acceptance evaluator.

The auditor can approve a PR at an exact SHA when its automated findings are empty and eligibility/check predicates pass; it has no merge authority. An approval therefore must not be interpreted as confirmation that the agent satisfied the owner's full task.

### 2.2 Publisher — current main only prevents same-run duplicates

`scripts/cloud_agent/publish_pr.py`, blob `6cf0d64d98dfe178821a12ab13adfaebd6009d45`:

- Lines 72–74 validate the workflow run ID and lines 89–106 create/reuse the run-specific `agent/cloud-<run_id>` branch after checking its diff.
- Lines 136–153 search PRs using that same run branch and reuse only the PR for that branch; a different run ID gets a different branch. There is no task identity/key lookup across runs on main.
- PR #932 proposes passing the owner task, hashing task identity, scanning all open PR pages, reusing a task branch and preserving the PR body marker. Those changes are present only in PR #932 at head `5ccdb67e962ba2d98a440a36c058200b83aba2b5`, not on main.

### 2.3 Access policy and protected owner sign-off

`scripts/cloud_agent/access_policy.py`, blob `2e57857735223b2c2f5e483ac4b93b758d632343`:

- Lines 10–13 identify protected workflow paths, owner-signoff paths and `requires_owner_signoff`.
- Lines 21–40 enforce the project safe-path policy; `.github/workflows/cloud-ai-agent-pr-only.yml` is protected and most `scripts/cloud_agent/` files, including `publish_pr.py`, are outside the project allowlist.

`scripts/cloud_agent/signoff_merge.py`, blob `aaa628ac49f3ae7ad34a9c1e7421b7d7448f7774`:

- Lines 22–32 validate the owner-authored exact-SHA command.
- Lines 41–49 define manual branch eligibility and the exact, hard-coded #739 bootstrap identity/path exception.
- Lines 62–85 require open/non-draft, same-repository `main`, exact SHA, owner PR author, generated/manual branch eligibility, an owner-signoff path, complete allowed file conditions and successful PR workflow runs.
- Lines 86–92 re-fetch and recheck SHA/state/workflows before the merge.

### 2.4 Bounded corrective retries

`scripts/fetch_agent_retry_context.py`, blob `bd7f564a0cf81a11c1351bd47bdd107d79f6f41c`:

- Lines 18–34 define the specific workflow profiles, jobs and retryable step names.
- Lines 35–44 enumerate provider quota/manual-diagnosis markers.
- Lines 195–223 authorize the previous run, reject attempt numbers greater than 3, require an eligible failed step and available logs, and refuse an unchanged retry after provider quota/manual-diagnosis failure.
- Lines 226–245 collect only the previous attempt's configured failed-step logs and construct sanitized failure context; empty context is rejected rather than blindly rerunning.
- `.github/workflows/cloud-ai-agent-pr-only.yml`, blob `bc561e8629aec8c3683232f2791fdc52d12cd937`, lines 154–163 invoke the context collector only when `github.run_attempt > 1`; lines 164 onward then invoke the patch generator. This is a bounded corrective retry mechanism, not an agent that continuously retries every failure until success.

## 3. Merge controls are distinct from semantic verification

`scripts/agent_roles/merge_eligible_pr.py`, blob `ec6739997499a93dfa9bdae6b3673cd081572862`, lines 117–150, requires an open non-draft same-repository PR at the exact SHA, a complete changed-file list, no owner-signoff paths, exact-SHA auditor evidence and successful required checks before requesting auto-merge. This is a strong mechanical merge gate. It consumes the Auditor's findings and packet; it does not independently evaluate whether the owner task or correction comments were fulfilled.

The auditor, evidence reviewer, and merge gate therefore form a chain of SHA-bound structural controls. They do not close the semantic acceptance gap.

## 4. PR state reconciliation (not all changes are on main)

| PR | Current status | What is actually established |
|---|---|---|
| #930 | Merged; merge commit `64f8e67028ba539dfb36be026670241c4f6ab67d` | Exact-SHA auditor run selection fix is on main |
| #922 | Merged; merge commit `b10f4e230f0810419cb23a7fa26171753d199a58` | Owner-command poller pagination fix is on main |
| #924 | Merged; merge commit `781a3314b26884e1fb9b19db494dd7e603550ead` | Poller protected-path registration is on main |
| #925/#928/#929 | Merged | Preparatory pure task identity/PR registry helpers are on main; they do not integrate the publisher |
| #921 | Open, draft, unmerged | Preparatory task-key contract helper only; not integrated into publisher |
| #932 | Open, draft, unmerged; head `5ccdb67e962ba2d98a440a36c058200b83aba2b5` | Publisher/workflow cross-run integration is PR-only. Evidence packet reports Python checks passed and Auditor workflow success, but protected-path finding remains and owner signoff was rejected |
| #933 | Open, draft, unmerged; latest correction commit `56965e3d5b3eb46a3b14f21500f0b641162e5968` | Corrected documentation-only bootstrap design proposal; NOT IMPLEMENTED |
| #934 | Open, draft, unmerged | This source audit document; documentation only |
| #907 | Open, draft, unmerged; old base `9950d866b6f42a901af3a09ed4874c38cbb9d345` | Existing E2E matrix still states NO END-TO-END PASS; attempted refresh did not produce a new commit |

### #932 owner-signoff failure — precise cause

The owner posted `/cloud-agent signoff merge 5ccdb67e962ba2d98a440a36c058200b83aba2b5` on #932. Workflow run `47541606583` failed safely with `Target PR identity, owner authorization eligibility, or exact SHA did not match`. The PR is draft and its branch is `owner/publisher-cross-run-dedup`: it is neither the generated `agent/cloud-<run_id>` form nor a manual `agent/` or `monitor/` branch with the required marker. Independently, `scripts/cloud_agent/publish_pr.py` and `.github/workflows/cloud-ai-agent-pr-only.yml` fail `safe_target('project')`. The exact owner command and SHA were present; do not misstate their absence or mismatch as the cause. No bypass or direct merge was performed.

### #907 refresh failure

Workflow run `47542271673`, job `145743069781`, attempted the refresh. The log records Cloudflare primary and secondary quota exhaustion, NVIDIA invalid structured output (no valid JSON object), and Gemini HTTP 429 quota exhaustion. The agent paused safely after bounded provider attempts. There is no refresh commit to #907; the previous acceptance matrix must not be represented as freshly revalidated.

## 5. Semantic acceptance gap — required future control

Before an agent task can be called VERIFIED, the workflow needs a durable task contract that includes:
1. Exact owner command ID, repository, base SHA, target paths and original task text.
2. Every owner correction/comment included as a versioned requirement, with explicit supersession rules.
3. A task-specific acceptance checklist with required artifacts, tests, citations and prohibited side effects.
4. Exact final PR head SHA and complete changed-file/tree snapshot.
5. A requirement-to-evidence matrix: each requirement points to changed lines, test names/results, source citations or a clearly recorded blocker.
6. Independent reviewer disposition for every requirement, including explicit NEEDS_CORRECTION/BLOCKED outcomes.
7. Revalidation after every new commit; previous acceptance expires when the head SHA or file inventory changes.

A language model summary or self-review may assist but cannot be the only gate. The owner command and correction history must be preserved as immutable inputs; the final diff and evidence must be checked against them. Missing or ambiguous evidence must fail closed. The implementation must be a separate, reviewed control-plane proposal; this audit does not authorize it.

## 6. Required acceptance status vocabulary

- `BLOCKED`: required provider, quota, source, permission or infrastructure dependency unavailable.
- `NEEDS_CORRECTION`: evidence or implementation contradicts an owner requirement.
- `READY_FOR_REVIEW`: exact-SHA artifact and evidence are complete, awaiting owner review.
- `VERIFIED`: independent requirement-by-requirement review passes for the exact current SHA.

PR creation, a successful workflow, passing tests, an auditor approval, or a green Evidence Review packet alone must never set a task to VERIFIED.

## 7. Conclusion

The agent system has useful bounded execution, path restrictions, test-integrity checks, exact-SHA evidence and merge controls. It still lacks enforced semantic owner-task/correction acceptance and main-branch cross-run publisher deduplication. Retry behavior is intentionally bounded and quota-aware. No E2E football prediction pass is verified.

**No production football pipeline, provider collection, database/ledger, prediction, training, identity approval, model weights or TVD settings were changed by this audit.**
