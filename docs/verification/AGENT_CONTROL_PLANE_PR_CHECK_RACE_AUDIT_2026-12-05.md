# Agent Control Plane PR Check Race Audit (2026-12-05)

## Confirmed Fact (Run 47492343170)

Offline checks passed, PR #861 was created, but the auto-merge step failed because no PR workflow runs were found immediately. This indicates a transient race condition where the merge agent checks for workflow completion before the workflow has fully registered its run state.

## Bounded Pending/Recheck Design (Recommendation)

Implement a bounded, exponential backoff recheck loop (e.g., max 5 attempts, 10s initial delay) within the auto-merge logic. This handles transient workflow registration delays without indefinite blocking.

## Required Tests (Recommendation)

1. **Workflow Unavailability Test:** Simulate the PR existing but the associated workflow run state being temporarily absent/unregistered. Verify the bounded recheck loop executes and eventually succeeds or times out gracefully.
2. **Success Path Test:** Verify the bounded recheck loop correctly identifies a completed workflow run and proceeds to merge.

## Required Policy Change (Recommendation)

Owner sign-off is required to permit the introduction of bounded retry logic into the auto-merge mechanism, as this modifies the failure-closed behavior from immediate failure to bounded waiting. This change must be explicitly documented in the owner-signoff workflow.

## Status

- **Confirmed:** Race condition exists in auto-merge timing.
- **Recommended:** Bounded recheck implementation.
- **Required Action:** Owner sign-off on bounded retry policy modification.