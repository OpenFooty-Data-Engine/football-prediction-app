# Agent deliverable quality and retry audit — refreshed 2026-12-06

**Decision:** current safeguards reject several structural failures, but they do not yet prove that a PR semantically completes its assigned task. Recent provider failures were not Python test failures. No successful end-to-end prediction, ledger write, final-result verification or learning pass has been established.

## Source snapshot

Inspected App `main` blobs:

- `scripts/agent_roles/pr_review.py`: `d358908044c42163f1741100017fdd5fd26e09fa`
- `scripts/cloud_agent/publish_pr.py`: `6cf0d64d98dfe178821a12ab13adfaebd6009d45`
- `scripts/cloud_agent/patch_agent.py`: `664d5d5186ddc5989ba34098f51e42a607bdfb72`
- `scripts/cloud_agent/access_policy.py`: `2e57857735223b2c2f5e483ac4b93b758d632343`
- `scripts/cloud_agent/signoff_merge.py`: `aaa628ac49f3ae7ad34a9c1e7421b7d7448f7774`
- `scripts/fetch_agent_retry_context.py`: `bd7f564a0cf81a11c1351bd47bdd107d79f6f41c`
- `scripts/retry_quota_detection.py`: `00938baaabe73755af53dcf6797b7c70d47a4251`

PR-only code is identified separately; it is not described as merged behavior.

## Structural safeguards already present on main

### Exact target coverage

- Evidence: `scripts/cloud_agent/patch_agent.py:570-587`
- Excerpt: `if not isinstance(changes, list) or len(changes) != len(targets): raise InvalidModelResponse("Model response did not cover every requested target exactly once")`; the function also checks each entry's repository, requested path, uniqueness and content, then requires `seen == set(targets)`.

This catches incomplete/duplicate/out-of-scope patch entries. It does not establish that the code implements the task's intended behavior.

### No-op prevention

- Evidence: `scripts/cloud_agent/publish_pr.py:76-87`
- Excerpt: `if not changed: write_output(0); print("No effective changes: every proposed file is identical to main. No branch or PR was created."); return`.

This prevents a byte-identical proposal from creating a PR. It does not detect a semantically empty change that only alters comments, formatting or irrelevant code.

### Independent PR review

- Evidence: `scripts/agent_roles/pr_review.py:13-23`
- Excerpt: `if path in PROTECTED or path.startswith('scripts/cloud_agent/'): out.append('Protected agent control-plane path changed: '+path)`; sensitive paths and credential patterns are separately classified.

- Evidence: `scripts/agent_roles/pr_review.py:137-154`
- Excerpt: `if failed: return 'failed',labels`; `if pending: return 'pending',labels`; `if not labels: return 'unknown',labels`; otherwise the state is `'passed'`.

- Evidence: `scripts/agent_roles/pr_review.py:195-217`
- Excerpt: `if pr.get('head',{}).get('sha')!=sha: raise RuntimeError('PR head SHA changed; refusing stale review')`; the auditor also rejects fork/cross-repository PRs and self-approval.

These are path, secret, check-state, SHA and PR-identity safeguards. They do not compare the resulting implementation against every natural-language acceptance criterion.

## Publisher behavior and PR #932

### Current main

- Evidence: `scripts/cloud_agent/publish_pr.py:93-106`
- Excerpt: `branch=f"agent/cloud-{run_id}"`; existing branches are reused only for that run ID and only if their diff stays within the exact target set.

- Evidence: `scripts/cloud_agent/publish_pr.py:151-159`
- Excerpt: `if requires_owner_signoff(targets):` then a full-SHA owner command is posted; a new commit invalidates that command.

Current main therefore provides per-run idempotency, not cross-run task-level deduplication.

### PR-only task registry

- Evidence: PR #932 head `8f8eb131fd68e23c902a8b76fda37ecb3772bed2`, `scripts/task_dedup/publisher_registry.py:32-65` (PR-only, not merged)
- Excerpt: `if set(identity) != {"schema_version", "repo", "base", "task", "paths"} or identity.get("schema_version") != 1:` followed by canonical identity, repository/base and complete-scan validation.

- Evidence: PR #932 head `8f8eb131fd68e23c902a8b76fda37ecb3772bed2`, `test_task_dedup_publisher_registry.py:33-48` (PR-only, not merged)
- Excerpt: `test_schema_version_v1_identity_matches_current_task_identity_contract` accepts `schema_version: 1`; `test_legacy_version_field_is_rejected` rejects the retired `version` field.

PR #932's schema mismatch is fixed and its Python checks/Independent Auditor pass. It is still not eligible for ordinary owner-signoff merge: its changed paths include `scripts/cloud_agent/publish_pr.py` and protected `.github/workflows/cloud-ai-agent-pr-only.yml`, and its branch is `owner/publisher-cross-run-dedup`, not a generated `agent/cloud-<run_id>` branch or a marked manual `agent/`/`monitor/` branch. The old SHA command is stale after the registry correction. A new SHA command would not make those paths/branch eligible.

## Owner-signoff boundary

- Evidence: `scripts/cloud_agent/access_policy.py:13-18`
- Excerpt: `is_workflow_target(path) or path in OWNER_SIGNOFF_PATHS or path.startswith("docs/verification/")` makes these paths require owner sign-off.

- Evidence: `scripts/cloud_agent/access_policy.py:21-43`
- Excerpt: `if path.lower() in PROTECTED_WORKFLOWS ... return False`; `scripts/cloud_agent/` is allowed only for `patch_agent.py`, `role_contract.py` and `auto_merge_pr.py`; project mode delegates to `safe_relative`.

- Evidence: `scripts/cloud_agent/signoff_merge.py:22-42`
- Excerpt: `return event.get("comment", {}).get("user", {}).get("login") == OWNER`; manual eligibility requires a branch beginning `agent/` or `monitor/` and the exact owner-signoff marker.

- Evidence: `scripts/cloud_agent/signoff_merge.py:68-84`
- Excerpt: the target must be open, non-draft, based on `main`, same-repository, owner-authored and exact-SHA matched; every changed file must be added/modified and pass `safe_target('project')`.

## Provider failures observed in recent runs

Recent bounded task runs `47608748824`, `47608882781`, `47609121518` and `47609230369` failed during proposal generation:

- Cloudflare primary quota exhausted.
- Cloudflare secondary quota exhausted.
- NVIDIA passed live model qualification but returned incomplete/invalid structured patch output (including missing requested target entries).
- Gemini returned HTTP 429 quota exhaustion.

These were provider availability/output failures, not test failures. Separate documentation tasks subsequently completed: #981 passed its checks and was automatically merged; #980 and #982 passed tests and Independent Auditor but require exact-SHA owner review because their targets are under `docs/verification/`.

- Evidence: `scripts/cloud_agent/patch_agent.py:1038-1076`
- Excerpt: `_qualified_runtime_model` returns and caches one `recommended_model`; it does not retain a list of qualified alternatives for task-time rotation.

- Evidence: `scripts/cloud_agent/patch_agent.py:1283-1320`
- Excerpt: the external-provider list tries NVIDIA then Gemini; on `InvalidModelResponse` it appends the failure, logs that it will not repeat the identical request, and `break`s out of that provider's attempts. Thus an invalid NVIDIA patch skips to Gemini rather than trying another NVIDIA candidate.

- Evidence: `scripts/fetch_agent_retry_context.py:40-49`
- Excerpt: `QUOTA_MARKERS` explicitly includes Cloudflare, NVIDIA and Gemini quota markers.

- Evidence: `scripts/retry_quota_detection.py:85-98`
- Excerpt: quota suppresses a retry only when `"Generate bounded patch proposal"` itself failed and the log contains a quota marker; a successful fallback followed by a later test/dependency failure remains retryable.

## Semantic acceptance gaps

The structural safeguards do not prove the final diff satisfies the task. Before any PR is treated as complete, require:

1. **Behavioral delta:** identify the executable behavior changed and the real call path that uses it. A comment/formatting-only diff is not an implementation.
2. **Production-linked tests:** positive and negative cases must call the production function, fail against the pre-change behavior, and preserve all prior assertions. Reject placeholder imports, tautological assertions and tests that only inspect their own fixture.
3. **Existing gates:** prove unrelated readiness, identity, freshness, provenance, missing-data and security gates remain enforced.
4. **Source claims:** audits use exact implementation and test line ranges with adjacent verbatim excerpts. Do not cite another Markdown report as implementation evidence or claim a live probe from assumed counts.
5. **Exact-SHA checks:** all required CI and independent-review workflows finish successfully on the same current head SHA.
6. **Human boundary:** protected paths, identity approvals, production DB writes, predictions, training, weights and TVD retain their existing authorization rules.

## Immediate reliability improvements

- Add bounded NVIDIA candidate rotation: only try models that independently pass live schema qualification; after invalid patch JSON, move to the next qualified candidate. Preserve quota classification and do not retry after explicit quota exhaustion.
- Keep Cloudflare quota detection as a circuit breaker; do not spend retries against an account known to be out of quota.
- Continue assigning one-file or small two-file tasks. Do not send multi-file tasks to a provider already returning incomplete target sets.
- Add a semantic acceptance stage comparing the final diff with explicit task acceptance criteria. The Independent Auditor is a PR-integrity reviewer, not a substitute for task-specific verification.

No source code, workflow, access policy, publisher, database, identity, prediction, ledger, training, model-weight or TVD change is made by this audit.
