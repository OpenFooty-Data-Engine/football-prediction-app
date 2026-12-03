# Three-Role System — Operating Model

## Overview
This document describes the operating model for the three-role agent system, which is currently in a staged implementation phase. The system is designed to provide a structured, auditable workflow for engineering changes, independent review, and evidence-based decision-making.

## Trusted Role Permissions

### Engineering Role
- **Scope:** Proposes implementation patches, runs fixed offline test profiles, and publishes bounded PRs through the existing publisher.
- **Constraints:** Cannot change its own control plane, secrets, credentials, protected permission gates, or owner-signoff verifier.
- **Authority:** Project mode grants broad engineering authority across application and engine source, providers/adapters, tests, documentation, ordinary configuration, and ordinary CI/workflow files.

### Independent Auditor Role
- **Scope:** Receives an immutable engineering PR snapshot (repository, PR number, head SHA, changed-file manifest, test evidence). Has read-only repository and workflow-log access.
- **Responsibilities:** Independently checks scope, provenance, tests, regressions, security boundaries, and cross-repository contract compatibility.
- **Constraints:** Cannot push commits, edit files, approve or merge PRs, or alter engineering's patch.

### Evidence and Owner-Review Role
- **Scope:** Gathers source-backed evidence, reconciles data-quality findings, and prepares a concise decision packet with SUPPORTED, REJECTED, or HOLD findings, evidence references, uncertainty, and requested owner decision.
- **Constraints:** Cannot change project code, sign as the owner, or merge. Pauses until the owner makes a specific decision.

## Engineering-to-Auditor-to-Evidence Handoff

### Orchestration Contract
- Each role has a distinct validated command/entry point, role identity, queue, concurrency group, permission policy, and terminal notification. Role selection is validated in code; a prompt or label alone is not an authorization boundary.
- The engineering, auditor, and evidence-review queues are isolated. Work is handed off using immutable run/PR/commit identifiers and versioned evidence manifests; downstream roles must reject stale or changed head SHAs.
- The normal sequence is engineering proposal → independent audit → evidence/owner-review packet → explicit owner decision. Independent, read-only evidence gathering may run alongside engineering when it does not depend on the unreviewed patch. Audit must not be represented as complete before it has inspected the exact PR head SHA.
- Auditor findings are returned to engineering as a review report, not as direct edits. A failed or HOLD audit blocks promotion to owner review until resolved or explicitly dispositioned by the owner.
- The evidence-review role pauses at the owner-decision boundary. Only a separately authenticated owner action can authorize a specific approval or merge. The agent cannot manufacture, replay, or infer that authorization.
- Free-tier usage is bounded: cap simultaneous model calls (initial target: two), enforce request/time budgets, and fail closed when quota is exhausted. Do not enable paid overage or automatic billing. Queue items remain pending or terminally failed with a reason; no silent unbounded retry loop.
- Every role emits a terminal result (success, rejected, blocked, or failed) with run ID, repository, commit/PR identity where applicable, evidence locations, and a user-visible notification. Handoffs are idempotent.

## Exact-SHA Evidence
- All handoffs rely on immutable identifiers: repository, PR number, and exact Git commit SHA (head SHA).
- Evidence manifests must include the exact SHA of the source snapshot, the artifact ID/name/digest, and the UTC timestamp of the snapshot selection.
- Stale-SHA rejection is enforced; downstream roles must reject any handoff that does not match the expected immutable head SHA.

## Protected GitHub Auto-Merge and Owner-Only Signoff

### Protected Auto-Merge
- Eligible documentation PRs may use a protected auto-merge gate. This gate requires exact-file, provenance, and CI checks to pass before merging.
- The gate is not a bypass for branch protection; it operates within the defined permission policies.

### Owner-Only Signoff Boundaries
- The evidence-review role pauses at the owner-decision boundary.
- Only a separately authenticated owner action can authorize a specific approval or merge.
- The agent cannot manufacture, replay, or infer that authorization.

## Current Workflow Entry Points

### Current Implementation Status
The current workflow is a single engineering pipeline. Its `.github/workflows/cloud-ai-agent-pr-only.yml` has one shared non-scheduled concurrency group, one request resolver, one patch generator, one publisher, and one conditional merge stage. The model is Cloudflare-backed and receives no GitHub token; the publisher and owner-signoff scripts perform GitHub writes outside the model process.

### Minimum Protected Implementation Work Still Required
1. Add a role-aware request schema and parser with a closed allowlist of role names, task types, repository scope, and immutable handoff identifiers.
2. Add separate engineering, auditor, and evidence-review workflow entry points with distinct concurrency groups and queue/state keys. Preserve a shared global free-tier inference semaphore so isolated queues cannot exceed the total model-call budget.
3. Enforce permissions in workflow/job tokens and publisher code: auditor gets read-only contents/actions access and no write-capable token; evidence review gets only the minimum read/report capability; only engineering's validated publisher can create bounded implementation PRs.
4. Add immutable handoff manifests, stale-SHA rejection, idempotency keys, bounded retries, terminal state records, and role-specific notifications.
5. Add an evidence-review state machine that records the exact pending owner decision and resumes only on a separately authenticated owner action.
6. Add integration tests proving the three-role isolation.

## Known Limitations

### Runtime Orchestration
- **Explicit Statement:** Runtime orchestration is not yet proven end-to-end. The auditor and evidence-review roles are not operational yet. There are no separately enforced role queues, no auditor-only read-only execution path, and no evidence-review owner-pause/resume state machine in the current workflow.

### Scope and Exclusions
- The current system does not support natural collection, fixture discovery, predictions, or training unless separately authorized.
- The system does not support model-weight or TVD changes.
- The system does not support imputation, missing-weight renormalization, partial standard prediction, or silent direct-provider fallback.
- Production cutover is not permitted until the complete end-to-end acceptance criteria pass.

### Data and Model Constraints
- The system enforces a two-season scope (current and immediately preceding) for active collection and model inputs.
- The system preserves a 10-match form window with a 60/40 weighting (latest five vs. preceding five).
- The system does not impute missing data or silently extend beyond the two-season scope.

## References
- [Remote AI Agent Setup](./REMOTE_AI_AGENT_SETUP.md) — Design baseline for the three-role system.
- [Non-Collection Engineering Priorities 2026-11-29](./NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md) — Workplan for implementation and validation that can proceed using the current engine contract and offline CI.