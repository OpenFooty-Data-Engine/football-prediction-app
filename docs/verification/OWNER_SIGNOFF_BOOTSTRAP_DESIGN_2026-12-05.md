# Owner Signoff Bootstrap Design Proposal (NOT IMPLEMENTED)

**Status:** NOT IMPLEMENTED - Requires Owner Review

## 1. Current Gate Predicates Analysis

The existing gate predicates are: PR must be open and non-draft; same-repo/main; exact SHA; owner PR author; generated/manual eligibility; requires_owner_signoff; bootstrap PR #739 exact identity/path exception; non-bootstrap files must all pass `safe_target('project')`; all PR workflow runs successful.

**PR #932 Failure Analysis:** PR #932 fails because it is in a **draft state** (violating 'non-draft'); it likely fails **owner/agent branch eligibility** if it wasn't on the designated owner branch; the **protected publisher/workflow path** it touches is not explicitly listed in `safe_target('project')` (as per `scripts/cloud_agent/access_policy.py:9-18,20-37` context); and **branch rename/readiness alone is insufficient** as it does not satisfy the exact SHA binding or the owner-authored command requirement.

## 2. Proposed Minimal, Auditable Bootstrap Process

To preserve fail-closed behavior, exact-SHA binding, authenticated owner action, branch/repo/base checks, complete changed-file inventory, and avoid arbitrary allowlist expansion, the bootstrap must be a **single, explicitly authorized, one-time PR**.

**Process Steps:**
1. Owner initiates via authenticated command (e.g., PR comment on a specific control repo/path, validated by `docs/REMOTE_AI_AGENT_SETUP.md:144-146`).
2. Agent generates a PR targeting `main` from the owner's authorized branch, containing only the necessary bootstrap changes.
3. The PR *must* reference the exact SHA of the required bootstrap PR (#739) if applicable, or be explicitly tagged as the bootstrap event.
4. All changes must pass `safe_target('project')` *except* for the explicitly exempted bootstrap paths (e.g., those related to PR #739).
5. The final merge requires explicit owner signoff via `scripts/cloud_agent/signoff_merge.py:26-98`, which validates the exact head SHA and PR workflow success.

## 3. Threat Model & Trust Boundaries

*   **Threat:** Unauthorized modification of protected paths or bypass of owner signoff.
*   **Boundary:** The boundary is the authenticated owner action triggering the process, validated by the `signoff_merge.py` logic, not by the AI agent's execution capability.
*   **Failure Modes:** Draft state, missing exact SHA, failed workflow runs, unauthorized path modification.

## 4. Design Comparison

| Feature | Design A: Dedicated One-Time Bootstrap PR (Proposed) | Design B: Separate Owner-Authorized Protected-Change Workflow | 
| :--- | :--- | :--- |
| **Bootstrap Mechanism** | Single, auditable PR tied to specific event/SHA.
| **Authorization** | Authenticated owner action triggers PR generation/approval.
| **Fail-Closed** | High; relies on exact SHA and explicit signoff.
| **Complexity** | Low; minimal deviation from existing PR flow.
| **Risk** | Low, provided the initial trigger is strictly controlled.

**Conclusion:** Design A is minimal, auditable, and preserves fail-closed behavior better than Design B, which risks creating a new, complex, and potentially bypassable workflow layer.

## 5. Test Matrix & Rollout

*   **Test Matrix:** Must verify `scripts/cloud_agent/signoff_merge.py:26-98` correctly validates exact SHA and owner state. Must verify `test_cloud_agent_patch_agent.py:158-162` constraints are met.
*   **Rollout:** Staged, starting with internal audit verification against historical successful runs (e.g., PR #870, #876, #878 cited in `docs/verification/AGENT_SYSTEM_SMOKE_TEST_2026-12-05.md:60`).
*   **Rollback:** Revert the specific bootstrap PR, relying on the existing main branch state prior to the bootstrap event.
