# Agent Deliverable Quality Gate Audit — source-verified (2026-12-05)

## Executive conclusion

The earlier draft was materially inaccurate. The repository does have distinct GitHub Actions workflows for Engineering, Independent Auditor, Evidence Review, and Lineup QA. They are separate workflow runs with separate triggers and SHA-oriented concurrency groups; it is not accurate to say the auditor and evidence-review workflows are absent or wholly non-operational.

At the same time, these are **workflow roles in one GitHub Actions-based development system**, not independent persistent agent services or autonomous isolated queues. The central cloud-agent workflow resolves one owner request, runs one patch-generation/validation/publishing job, and then hands the resulting PR to separate review workflows. A role contract defines allowed actions; a thin dispatcher normalizes role/action inputs. Neither creates independent workers or queues.

Most importantly, the Independent Auditor is a **static policy and snapshot auditor, not a semantic task-acceptance reviewer**. A green auditor workflow or a passed fixed test profile does not prove that a document or code change satisfies the originating owner command. The agent-quality problem reported by the owner is therefore real: the current pipeline has policy checks and exact-SHA controls, but no reliable task-specific semantic acceptance comparison.

## Workflow-by-workflow trace

All source references below are to the current `main` branch as inspected for this report. Each entry gives the exact Git blob SHA and line range.

### 1. Engineering request and patch pipeline

- `.github/workflows/cloud-ai-agent-pr-only.yml`, blob `bc561e8629aec8c3683232f2791fdc52d12cd937`, lines 2–52: supports `workflow_dispatch`, owner-authored PR `issue_comment`, and a five-minute scheduled poll. The issue-comment job is gated on the owner login and supported command prefixes. The concurrency group uses the comment ID for comment commands, otherwise the run ID; it is not one global shared group.
- Same workflow, lines 112–214: one bounded patch job checks out the app and Engine, optionally collects prior retry context, asks the patch agent for a proposal, applies only approved target paths, runs the fixed offline test profile, retains a patch artifact, publishes a PR, then invokes the bounded auto-merge helper.
- `scripts/cloud_agent/publish_pr.py`, blob `6cf0d64d98dfe178821a12ab13adfaebd6009d45`, lines 95–160: creates branch `agent/cloud-<run_id>`; retries reuse only that run's branch and PR. The publisher does not search for another open PR with the same task key across different run IDs. The PR lookup is filtered to the exact run branch.
- The publisher calls `requires_owner_signoff(targets)`; when a target is a protected path or under `docs/verification/`, it posts a SHA-bound owner-signoff command instead of treating the change as ordinarily auto-merge eligible.

### 2. Independent Auditor

- `.github/workflows/agent-independent-auditor.yml`, blob `e3aea52f99ca42526c31a70048b93f0e098be31e`, lines 1–22: triggers on PR opened/synchronize/reopened/ready-for-review events and after completed Python-test workflow runs. The job runs for PR events or successful Python-test workflow runs whose originating event was a PR. It has a distinct concurrency group keyed by PR/SHA.
- Same workflow, lines 33–55: mints a repository-scoped Auditor App token, runs `scripts/agent_roles/pr_review.py` in auditor mode against the exact PR head SHA, and archives the report.
- `scripts/agent_roles/pr_review.py`, blob `d358908044c42163f1741100017fdd5fd26e09fa`, lines 17–135: checks changed paths, protected/sensitive paths, credential-pattern matches, and test-signal deletion/rename integrity.
- Same file, lines 230–275: fetches the PR snapshot and checks; requires passing checks; re-fetches the snapshot immediately before review; rejects changed file fingerprints, changed SHA, or changed check state; and can submit an approval for the exact SHA if the configured Auditor App identity is eligible.
- **Limit:** this code does not read the original owner command, derive a task-specific acceptance checklist, judge whether claims in a report are factually supported by the implementation, or verify that each requested correction appears in the final diff. It is a narrow automated policy/snapshot review. The resulting approval is not proof of semantic correctness.

### 3. Evidence Review

- `.github/workflows/agent-evidence-review.yml`, blob `521a7787e63cc622ae1ca0fec2aa754bf6e6c731`, lines 1–30: a separate `workflow_run` workflow triggered by completed Independent Auditor or Python-test runs; its job only proceeds when the originating event is `pull_request`. Its concurrency group is keyed by head SHA.
- Same workflow, lines 38–90 and 70–150: runs `pr_review.py` in evidence mode, produces a SHA-bound packet, verifies a unique PR association for that SHA, checks packet/PR/SHA identity and status, then waits for an Independent Auditor approval on that exact SHA before dispatching the eligible auto-merge workflow.
- `scripts/agent_roles/pr_review.py`, same blob, lines 281–343: evidence mode prepares the packet from the same changed-path, secret-pattern, test-integrity and check-state findings. It does not add semantic review of the owner's task.
- **Limit:** Evidence Review is operational as a packet-preparation and handoff workflow, but its packet is not an independent semantic review. Its `READY FOR HUMAN REVIEW ONLY` status explicitly is not owner approval or merge authorization.

### 4. Lineup QA

- `.github/workflows/agent-lineup-qa.yml`, blob `42d8ce6e5be4de57cf3eacb59f170cebe3546406`, lines 1–25: triggers after completed Python-test workflow runs and proceeds only for runs originating from a PR. It has its own SHA-keyed concurrency group.
- Same workflow, lines 37–67: optionally collects bounded retry context on reruns, invokes `scripts.agent_roles.lineup_qa_runner` with the exact tested SHA/run, and archives a SHA-named report.
- **Limit:** this is a separate model-assisted, read-only QA path, not a general-purpose semantic acceptance gate for every task. Its existence does not establish that it runs or is relevant for arbitrary documentation/code PRs.

### 5. Eligible auto-merge gate

- `.github/workflows/agent-eligible-auto-merge.yml`, blob `ba56766e8a420de4560740a3c29ab18075289b3b`, lines 1–40: it is dispatched with an exact head SHA; it runs the gate self-tests and then `merge_eligible_pr.py`.
- `scripts/agent_roles/merge_eligible_pr.py`, blob `da7002019598b90de1555eaa0aca1f827172626e`, lines 90–150: requires exactly one open same-repository PR for the SHA, checks that the live PR head still equals that SHA, builds a manifest from the live changed-file list, rejects paths requiring owner sign-off, validates exact-SHA evidence/final markers and the packet's file list, checks the manifest against the live head/file snapshot, requires exactly one successful same-SHA Auditor workflow and exact-SHA Auditor approval, and checks required status runs.
- Same file, lines 145–181: requests GitHub auto-merge only after those checks. The self-tests verify exact-SHA approval, check-state behavior, owner-signoff path protection, and role-action boundaries.
- `scripts/cloud_agent/role_contract.py`, blob `9f94c192ad5e439adbe79a580cd53f5ddf73e1fb`, lines 1–49 and 52–95: defines Engineering, Auditor and Evidence Review roles and their allowed actions; the `HandoffManifest` compares the exact head SHA and ordered changed-file list. Its docstring explicitly says it defines policy primitives and does not create credentials, workflows or queues.
- `scripts/agent_roles/role_dispatcher.py`, blob `ac11db643fb2334f60a2d74c1f4abaffcc8a4ec7`, lines 1–23: only normalizes role/action values and delegates to the trusted role contract. It is not a queue manager or agent scheduler.

### 6. Retry and recovery behavior

- `scripts/fetch_agent_retry_context.py`, blob `bd7f564a0cf81a11c1351bd47bdd107d79f6f41c`, lines 17–50: retry profiles are allow-listed for the cloud-agent PR workflow and Lineup QA workflow, with specific retryable step names. Quota markers include Cloudflare, Gemini and NVIDIA quota/configuration failures.
- Same file, lines 102–135 and 174–245: only failed/timed-out steps inside the selected workflow profile are eligible; retry context is sanitized and bounded; attempt numbers above 3 are rejected; missing logs or no eligible failed steps cause a fail-closed error; quota/manual-diagnosis failures during patch generation reject an unchanged retry.
- **Correct statement:** bounded retry-context recovery exists for selected eligible failures. Quota/configuration failures are deliberately not blindly retried. Failures outside configured workflow/step profiles are not automatically recovered by this helper. A failed first attempt is not automatically rerun merely because this script exists; it supplies context when a subsequent run attempt is made.

## Task-level duplicate prevention: actual state

- `scripts/cloud_agent/publish_pr.py`, blob `6cf0d64d98dfe178821a12ab13adfaebd6009d45`, lines 95–160, confirms deduplication is limited to the same run's branch/PR. A different run ID creates a different branch; no stable task fingerprint is checked across runs.
- The pure task-key marker/PR-registry module was merged in PR #925 (merge commit `1abb3ef7b3867bd1fd209dbcf584e114b0690f65`). It is a preparatory helper only. The publisher source above does not import or call it, so **cross-run task-level deduplication is not integrated or operational yet**. A separate integration change and acceptance test are still required.
- PR #921 remains a draft, open and unmerged task-key identity helper. It is not part of the publisher path.
- **Observed duplicate submissions in this audit:** owner commands explicitly requested in-place corrections to existing PRs #914 and #907 and said not to create duplicates. The workflow nevertheless published new PRs #926 and #927 on separate `agent/cloud-<run_id>` branches. Both were inspected and closed unmerged as duplicates. This is direct evidence that the publisher does not enforce task-level in-place reuse across runs.
- **Observed semantic gap:** PR #925's pure registry module passed the Python suite and auditor but was found after merge to mishandle conflicting task-key markers within a single PR body. PR #928 added that missing behavior and regression coverage; the full 1,828-test suite and auditor passed. PR #929 then enforced the exact lowercase marker grammar and single-space syntax, with near-miss regression tests; the full 1,829-test suite and auditor passed, and it was merged at `9feb0bb3f5c606b652e85a9076cf68d4b2daf8e6`. This illustrates why broad green checks and static policy approval cannot substitute for checking the exact owner acceptance criteria.
- **Observed merge-gate defect:** PR #929's eligible auto-merge run `47533541392` passed its eight gate self-tests but failed with `Expected exactly one successful same-SHA Auditor pull_request run`. The exact same PR SHA had two successful Auditor runs because the workflow listens to both PR and successful Python-test workflow events. PR #930 proposes selecting the newest successful same-SHA, same-repository PR-event run while keeping the exact-SHA artifact, approval, check and owner-signoff gates. Its current exact head SHA is `005ee63cc53ce34d02e87f0ccaca536643429843`; the Python suite passed 1,831 tests. It changes a protected control-plane file and remains open/unmerged pending explicit owner approval of that exact SHA.

## Prior auto-merge self-test failure and correction

Agent Eligible Auto-Merge runs `47515469649`, `47515474984` and `47515491059` failed because a test expected `requires_owner_signoff([\"scripts/agent_roles/merge_eligible_pr.py\"])` to be false while the actual protected-path policy correctly returned true. PR #915 corrected the stale test expectation and was merged at `a9e7628ba05bade8fdcb130da56a922a685e1487`. The protected owner-signoff policy was retained. The current self-test at `scripts/agent_roles/merge_eligible_pr.py`, blob `da7002019598b90de1555eaa0aca1f827172626e`, lines 177–181, asserts that workflow/control-plane paths require owner sign-off. PR #924 also added the owner-command poller to `OWNER_SIGNOFF_PATHS`; it did not weaken the safe-target restrictions.

## Root cause and required next controls

The main gap is not that the role workflows do not exist. It is that the automated auditor does not compare the final diff against the original owner command and a task-specific acceptance contract. Green tests and a clean policy scan can therefore coexist with an inaccurate deliverable. The publisher also lacks cross-run stable task deduplication.

Required controls before claiming the agent-quality problem is solved:

1. Persist an immutable task identity and owner acceptance contract with every request.
2. Require a task-specific semantic review that checks each requested fact/correction against the exact final diff and source evidence; keep the existing static auditor as a separate policy gate.
3. Integrate the pure task-key registry into publisher lookup so a new run finds an existing open PR for the same canonical task; fail closed on conflicting markers and test two separate runs with the same task plus a distinct task.
4. Keep protected workflow/security/control-plane changes behind exact-SHA owner sign-off. Do not weaken `OWNER_SIGNOFF_PATHS`.
5. Do not call a task `VERIFIED` merely because a patch was generated, a PR opened, or workflows passed. Require the owner acceptance contract to pass; otherwise use `NEEDS_CORRECTION` or `BLOCKED`.

No workflow/security/control-plane files were changed in this audit.
