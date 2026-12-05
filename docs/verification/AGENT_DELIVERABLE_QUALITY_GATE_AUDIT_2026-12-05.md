# Agent Deliverable Quality Gate Audit (2026-12-05)

This document outlines the required quality gates to prevent the cloud-agent pipeline from reporting successful runs or publishing PRs that ignore explicit correction instructions or retain stale facts, based on existing constraints.

## Existing Controls (Cited from Source)

*   **Prohibited Actions:** The helper must not add/enable providers or credentials; make live calls or collect data; write databases, snapshots, ledgers or predictions; generate predictions or train; change weights/features; alter workflows, permissions, owner gates or merge controls; edit implementation/tests; approve or merge; or claim owner authorization. (Citation: `football-prediction-app/LINEUP_QA_REVIEW_CHECKLIST.md:77-81`)
*   **Stale/Provenance Rejection:** Reject missing, contradictory, stale or malformed provenance. (Citation: `football-prediction-app/docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md:10`)
*   **Read-Only Boundary:** Read-only boundary: no source edits, approvals, merges, provider calls, data writes, predictions or training. (Citation: `football-prediction-app/scripts/agent_roles/lineup_qa_runner.py:187-189`)
*   **Workflow Structure:** The current workflow is a single engineering pipeline, lacking isolated roles (Auditor/Evidence-Review). (Citation: `football-prediction-app/docs/THREE_AGENT_SYSTEM_OPERATING_MODEL.md:52`)
*   **Command Parsing:** Owner commands are validated by the same request parser as manual dispatch, using a `github-actions[bot]` `rocket` reaction for claiming. (Citation: `football-prediction-app/docs/REMOTE_AI_AGENT_SETUP.md:146`)

## Proposed Enforceable Quality Gates (New Controls)

1.  **Source-Backed Claim Validation:** All claims must cite exact repository/path and line ranges from read-only source-context records. (Required Citation Format: `- Evidence: <repo/path:START-END>` followed by `- Excerpt: <verbatim text>`).
2.  **Stale-Base/Stale-Artifact Rejection:** Downstream roles must reject stale or changed head SHAs using immutable handoff manifests. (Citation: `football-prediction-app/scripts/agent_roles/merge_eligible_pr.py:126`)
3.  **Explicit Acceptance-Criteria Checklist:** A mandatory checklist must confirm adherence to all constraints (e.g., no imputation, no weight changes, no silent fallbacks). (Reference: `football-prediction-app/docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md:13-15`)
4.  **Final Diff Review:** The PR content must be explicitly reviewed against the owner command/request, not just against internal checks. (Requires owner command validation beyond simple comment parsing).
5.  **Duplicate Detection:** Check for existing active tasks/PRs using immutable run/PR/commit identifiers before starting work. (Required by: `football-prediction-app/docs/REMOTE_AI_AGENT_SETUP.md:146`)
6.  **Bounded Retry & Hard Stop:** Implement bounded retries with failure context. **Crucially, any check failure must result in a terminal state labeled BLOCKED, not COMPLETE.** (Required by: `football-prediction-app/docs/agents/PREDICTION_READINESS_AGENT.md:57` and `football-prediction-app/LINEUP_QA_REVIEW_CHECKLIST.md:81`).

## Implementation Citation Example

- Evidence: `football-prediction-app/scripts/agent_roles/lineup_qa_runner.py:71-73`
- Excerpt: `if item.get("path") not in paths and item.get("path") not in {".github/workflows/tests.yml","LINEUP_QA_REVIEW_CHECKLIST.md"}:
72:             raise core.ReviewError("Finding cites an unsupplied path")
73:         if not all(isinstance(item.get(k),str) for k in ("evidence","reason","required_correction")):`