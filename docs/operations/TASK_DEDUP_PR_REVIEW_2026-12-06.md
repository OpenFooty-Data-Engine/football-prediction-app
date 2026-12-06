# Task Deduplication PR Review — 2026-12-06

## PR #921 — canonical task identity contract

- Head at last review: 9ccc987b6bebd628ac18eedd7a2d9555671b72b7.
- Files: scripts/task_dedup/task_identity.py and test_task_dedup_identity.py (repository root).
- Contract: canonical payload uses schema_version=1; task_key/compute_task_key composes validated repository, base, task text and target paths into deterministic SHA-256.
- Input checks: nonblank repo/base/task; non-empty POSIX path list; rejects NUL, absolute paths, backslashes, empty/dot/dot-dot segments and duplicate paths; preserves valid POSIX characters such as colon and spaces; preserves repo/base strings rather than silently trimming.
- Determinism: sorted paths, normalized line endings, canonical sorted compact JSON, UTF-8 preservation; transient run/retry/timestamp values are excluded.
- Tests: focused contract cases include canonical payload bytes, path-order invariance, path/task case sensitivity, whitespace and line-ending behavior, UTF-8, transient-field exclusion and invalid input rejection.
- Validation at the recorded head: full fixed offline profile passed 1,828 tests; Independent Auditor succeeded; Evidence Review was READY FOR HUMAN REVIEW ONLY. The branch base SHA is 5773f610e3749fae77892a89d685e5b6c7cec3d4, older than current main; GitHub currently reports mergeable=true. PR #977 recreates the same two-file change on current main as a draft so its checks and review are fresh.
- Replacement: PR #977 recreates the same two-file change on current main as a draft. Its own focused/full checks and exact-SHA review must pass before #921 is closed.

## PR #932 — publisher integration

- Latest reviewed head: 5ccdb67e962ba2d98a440a36c058200b83aba2b5.
- Integrates task-key lookup into protected scripts/cloud_agent/publish_pr.py and .github/workflows/cloud-ai-agent-pr-only.yml.
- Adds publisher/pr registry helpers, scans all pages of open PRs, checks exact repository/base/access-mode identity, reuses a matching task marker, and fails closed on incomplete pagination, malformed/conflicting markers or multiple matches. No-op proposals are expected to be rejected rather than published.
- Its latest Python checks and Independent Auditor passed, but Evidence Review was NOT READY because protected publisher/workflow files changed. It requires exact-SHA owner signoff before merge.
- PR #932's publisher/pr registry helper work was originally proposed in closed PR #931; #932 contains the integration branch. PR #921 is a separate canonical identity-contract correction and should be incorporated/revalidated before the publisher integration is considered complete.

## Correct dependency and review sequence

1. Review and validate PR #977 on its current-main head (or otherwise update PR #921 to current main); do not rely on stale SHA evidence.
2. Rebase/update PR #932 against the accepted task identity contract and current main. Re-run publisher no-op, cross-run reuse, pagination, malformed marker, repo/base mismatch and concurrency/race tests.
3. Obtain exact-SHA owner signoff for #932's protected publisher/workflow changes. Do not weaken safe_target, protected-path controls or the three-role review model.
4. Only then consider the publisher integration complete.

## Remaining risks

- Concurrent agents can still race to create the same branch/PR; the publisher must use deterministic task identity and fail closed on ambiguous registry state.
- A scan that stops before the last PR page must not be treated as a complete no-match result.
- Closed/merged PRs must not be silently reused as open task state.
- A repository/base/access-mode mismatch must never reuse a marker.
- A semantically incomplete or no-op proposal must not be accepted merely because its task key matches.

No code, workflow, database, prediction, training or model changes were made by this review.
