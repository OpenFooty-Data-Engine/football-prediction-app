# Task Deduplication PR Review (PR-DEDUP-1 & PR-DEDUP-2)

## Review Scope
This review assesses PR-DEDUP-1 (task identity tightening) and PR-DEDUP-2 (publisher integration, PR registry lookup, pagination, cross-run task-key markers) for potential regressions, dependency issues, and logical consistency regarding identical tasks across different run IDs, task keys, incomplete pagination, merged/closed PRs, repo/base mismatches, and access mode handling.

## Dependency Analysis
*   **PR-DEDUP-1 $\rightarrow$ PR-DEDUP-2:** PR-DEDUP-1 tightens `task_identity.py` path validation and deterministic identity helpers. PR-DEDUP-2 relies on a stable, deterministic task key for cross-run tracking. Therefore, **PR-DEDUP-1 must be reviewed and merged before PR-DEDUP-2** to ensure the identity mechanism PR-DEDUP-2 consumes is finalized.
*   **Mutual Dependency:** No direct mutual dependency is identified; PR-DEDUP-2 builds upon the identity stabilization provided by PR-DEDUP-1.

## Behavior Check Summary
*   **Identical Tasks (Different Run IDs/Task Keys):** PR-DEDUP-1 aims to enforce canonical identity regardless of run ID. PR-DEDUP-2 uses task-key markers to track this across runs. The system must correctly map these to a single logical task state.
*   **Incomplete Pagination/Merged/Closed PRs:** PR-DEDUP-2 must handle pagination gracefully (e.g., not failing on incomplete sets) and must correctly resolve PR status (merged/closed) when determining task history.
*   **Repo/Base Mismatches & Access Mode:** Validation must strictly enforce the configured access mode (e.g., 'project') and reject proposals where the source/base repository context is mismatched or where access mode assumptions are violated.
*   **No-Op Proposals:** The system must correctly identify and ignore no-op proposals based on the finalized identity.

## Gaps and Next Steps
1.  **Missing Evidence:** Specific implementation code from `task_identity.py` (PR-DEDUP-1) and the publisher integration logic (PR-DEDUP-2) is not provided in the context for line-by-line validation.
2.  **Test Coverage:** Exact test paths covering the failure modes (e.g., repo/base mismatch, incomplete pagination) need citation.

## Evidence Citations
*   Evidence: `football-prediction-app/docs/AGENT_TASK_DEDUP_IMPLEMENTATION_DESIGN_2026-12-05.md:135-139`
    *   Excerpt: `3.  **Race Condition on Branch Creation:** Two different instances of the cloud-agent could attempt to create a branch at the same time. This could lead to a conflict.`
*   Evidence: `football-prediction-app/test_cloud_agent_polling.py:78-82`
    *   Excerpt: `self.assertIsNone(poller.choose_command([({"number": 10}, comments)], NOW, lambda c: False))

## Conclusion
Recommend merge order: **PR-DEDUP-1 $\rightarrow$ PR-DEDUP-2**. No code changes are required for this documentation task. Further review requires the actual code from the targeted PRs to verify that validation is not weakened and that race conditions are properly mitigated via deterministic keying.