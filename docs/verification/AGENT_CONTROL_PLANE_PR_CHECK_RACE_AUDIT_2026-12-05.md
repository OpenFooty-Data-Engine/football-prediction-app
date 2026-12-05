# Agent Control Plane PR Check Race Audit (2026-12-05)

## Confirmed Fact from Run 47492343170

Offline checks passed, PR #861 was created, but the auto-merge step failed because no PR workflow runs were found immediately. This indicates a race condition where the merge check executes before the associated PR workflow has fully registered or completed its initial state.

## Bounded Pending/Recheck Design (Recommendation)

Instead of immediate failure, the agent must implement a bounded waiting/recheck loop (e.g., poll for workflow status for T seconds, with interval I). This prevents transient timing failures from blocking valid merges.

## Required Tests (Recommendation)

1. **Workflow Latency Test:** A synthetic test that creates a PR and verifies the agent correctly waits for the associated workflow run to transition to a terminal state (success/failure) before attempting merge.
2. **Bounded Timeout Test:** A test confirming the agent fails gracefully after the defined maximum wait time T, rather than indefinitely blocking.

## Smallest Owner Signoff/Access Policy Change (Recommendation)

Update the access policy to permit the agent to perform a bounded, time-limited polling/recheck operation on workflow status endpoints, rather than requiring immediate, synchronous workflow existence upon PR creation. This is a read-only, time-bound operation, not a write operation.

**Note:** This document is a report; no code changes are implemented. The PR must remain open for review.