# Agent deliverable quality and retry audit — refreshed 2026-12-06

**Decision:** current safeguards reject several structural failures, but they do not yet prove that a PR semantically completes its assigned task. Recent provider failures were not test failures. No successful end-to-end prediction, ledger write, final-result verification or learning pass has been established.

## Source snapshot and scope

Inspected App `main` source blobs:

- `scripts/agent_roles/pr_review.py`: `d358908044c42163f1741100017fdd5fd26e09fa`
- `scripts/cloud_agent/publish_pr.py`: `6cf0d64d98dfe178821a12ab13adfaebd6009d45`
- `scripts/cloud_agent/patch_agent.py`: `664d5d5186ddc5989ba34098f51e42a607bdfb72`
- `scripts/cloud_agent/access_policy.py`: `2e57857735223b2c2f5e483ac4b93b758d632343`
- `scripts/cloud_agent/signoff_merge.py`: `aaa628ac49f3ae7ad34a9c1e7421b7d7448f7774`
- `scripts/fetch_agent_retry_context.py`: `bd7f564a0cf81a11c1351bd47bdd107d79f6f41c`
- `scripts/retry_quota_detection.py`: `00938baaabe73755af53dcf6797b7c70d47a4251`

PR-only source is identified separately and must not be described as merged behavior.

## What current main actually enforces

### Exact target coverage and no-op prevention

- **Evidence — `scripts/cloud_agent/patch_agent.py:570-587` (blob `664d5d5186ddc5989ba34098f51e42a607bdfb72`)**
- **Excerpt —** `_validate_requested_targets` requires the response to contain exactly one well-formed change for every requested path, with no duplicates, extra repository/path or missing content. This is structural target coverage, not semantic completion.
- **Evidence — `scripts/cloud_agent/publish_pr.py:76-87` (blob `6cf0d64d98dfe178821a12ab13adfaebd6009d45`)**
- **Excerpt —** proposed bytes are compared with `main`; if every target is identical, the publisher returns PR number 0 and creates no branch or PR. This prevents a whitespace/comment-only no-op from being published when it leaves the file bytes identical.

### Independent PR review is structural, not task-semantic

- **Evidence — `scripts/agent_roles/pr_review.py:11-26` (blob `d358908044c42163f1741100017fdd5fd26e09fa`)**
- **Excerpt —** the reviewer detects protected/sensitive paths and possible credential patterns; it does not compare the implementation against the full natural-language acceptance criteria.
- **Evidence — `scripts/agent_roles/pr_review.py:137-154` and `195-217` (same blob)**
- **Excerpt —** check state is fail-closed for pending/failed checks, and snapshot validation binds the PR to an exact head SHA and checks PR identity/author eligibility. These are important integrity controls, not proof that the requested behavior works.

### Publication and task-level deduplication

- **Evidence — `scripts/cloud_agent/publish_pr.py:93-106,136-146` (blob `6cf0d64d98dfe178821a12ab13adfaebd6009d45`)**
- **Excerpt —** current main names the branch `agent/cloud-<run_id>` and reuses a PR only for that run branch. It does not yet deduplicate identical tasks across different workflow run IDs.
- **Evidence — `scripts/cloud_agent/publish_pr.py:127-159` (same blob)**
- **Excerpt —** the publisher records exact targets and emits an owner sign-off command for paths requiring owner authorization; workflow/security changes are not automatically merged.
- **Evidence — PR #932 current head `8f8eb131fd68e23c902a8b76fda37ecb3772bed2`, `scripts/task_dedup/publisher_registry.py:32-65` (PR-only, not merged)**
- **Excerpt —** the PR-only registry validates canonical `schema_version: 1`, repository/base scope, complete PR scans, malformed records and ambiguous matches. The schema check was corrected from the retired `version` field and has regression tests in PR-only `test_task_dedup_publisher_registry.py:33-48`.
- **Current #932 decision:** its Python tests and Independent Auditor pass, but the PR is still not eligible for ordinary owner-signoff merge. It changes `scripts/cloud_agent/publish_pr.py` and the protected `.github/workflows/cloud-ai-agent-pr-only.yml`; both fail the ordinary `safe_target('project')` path policy. Its branch is `owner/publisher-cross-run-dedup`, not a generated `agent/cloud-<run_id>` branch or an eligible manual `agent/`/`monitor/` branch with the exact marker. The old SHA command is stale after the registry correction. Do not claim that merely posting a new SHA command would make #932 eligible.

### Owner-signoff and access boundary

- **Evidence — `scripts/cloud_agent/access_policy.py:4-18,21-43` (blob `2e57857735223b2c2f5e483ac4b93b758d632343`)**
- **Excerpt —** all workflow YAML and `docs/verification/` paths require owner sign-off; `safe_target('project')` separately rejects protected workflows and most `scripts/cloud_agent/` files.
- **Evidence — `scripts/cloud_agent/signoff_merge.py:22-42,52-84` (blob `aaa628ac49f3ae7ad34a9c1e7421b7d7448f7774`)**
- **Excerpt —** only the configured owner can issue a full-SHA command; the target PR must be open/non-draft, same-repo, based on main, owner-authored, branch-eligible, path-safe and check-complete. The SHA and checks are revalidated before merge.

## Provider failures observed in recent runs

Recent bounded tasks were attempted in runs `47608748824`, `47608882781`, `47609121518` and `47609230369`. Their generation failures were:

- Cloudflare primary account quota exhausted.
- Cloudflare secondary account quota exhausted.
- NVIDIA model qualification passed, but the selected model returned incomplete/invalid structured patch output (including missing requested target entries).
- Gemini returned HTTP 429 quota exhaustion.

These are provider availability/output failures, not Python test failures. The successful documentation jobs in runs `47612302007` and `47612306690` show the agent pipeline can complete when a provider returns a usable patch; those jobs created PRs #980 and #981 respectively. PR #981 passed its gates and was automatically merged; PR #980 awaits exact-SHA owner review.

- **Evidence — `scripts/cloud_agent/patch_agent.py:1038-1095` and `1283-1320` (blob `664d5d5186ddc5989ba34098f51e42a607bdfb72`)**
- **Excerpt —** NVIDIA qualification selects and caches one recommended model. Inference falls back from Cloudflare primary/secondary to NVIDIA then Gemini; an invalid structured NVIDIA response is recorded and that provider is skipped rather than trying a second NVIDIA model candidate. Gemini 429 is classified as quota exhaustion.
- **Evidence — `scripts/fetch_agent_retry_context.py:17-49` (blob `bd7f564a0cf81a11c1351bd47bdd107d79f6f41c`)**
- **Excerpt —** retry context is bounded to known workflow/job/step profiles and contains explicit quota markers for Cloudflare, NVIDIA and Gemini.
- **Evidence — `scripts/retry_quota_detection.py:85-98` (blob `00938baaabe73755af53dcf6797b7c70d47a4251`)**
- **Excerpt —** quota exhaustion suppresses a retry only when patch generation itself failed due to quota; an exhausted primary provider does not suppress a retry if a later fallback succeeded and a different step subsequently failed.

## Semantic acceptance gaps and required checks

The structural gates above do not prove the final diff satisfies the requested behavior. Every agent PR should therefore be manually or independently checked against this acceptance list before it is treated as complete:

1. **Exact task coverage:** every requested file changed where required; no unrelated files; all required paths represented exactly once.
2. **Behavioral delta:** identify the executable behavior changed and the call path that uses it. A doc/comment/whitespace-only diff is not accepted for a code task.
3. **Tests:** tests must exercise the production function, include positive and negative cases, fail against the pre-change behavior, and preserve all prior assertions. Placeholder imports, tautological assertions and tests that only inspect their own fixture are rejected.
4. **Existing gates:** prove that unrelated readiness, identity, freshness, provenance, missing-data and security gates remain enforced.
5. **Source claims:** audits cite exact implementation and test lines with adjacent verbatim excerpts. A report cannot use another Markdown report as implementation evidence or claim a live probe from assumed counts.
6. **Exact-SHA checks:** all required CI and independent reviewer workflows must finish successfully on the same current head SHA.
7. **Human boundary:** protected paths, identity approvals, production DB writes, predictions, training, weights and TVD remain subject to their existing authorization rules.

## Immediate reliability improvements to implement separately

- Add a bounded candidate rotation for NVIDIA: only try models that independently pass live schema qualification; after one candidate returns invalid patch JSON, move to the next qualified candidate rather than treating the provider as exhausted. Preserve quota classification and do not retry a model after explicit quota exhaustion.
- Keep Cloudflare quota detection as a circuit breaker; do not burn retries against an account known to be out of quota.
- Continue assigning one-file or small two-file tasks. Do not send large multi-file tasks to a provider already returning incomplete target sets.
- Add a semantic acceptance/review stage that compares the final diff to the task's explicit acceptance criteria. The current Independent Auditor is a PR integrity reviewer, not a substitute for this task-specific check.

No source code, workflow, access policy, database, identity, prediction, ledger, training, model weight or TVD change is made by this audit.
