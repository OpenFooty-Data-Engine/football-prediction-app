# Cross-Run Cloud-Agent Task Deduplication — Implementation Design

**Date:** 2026-12-05
**Status:** Design Document
**Target Repository:** football-prediction-app
**Access Mode:** Project

## 1. Executive Summary

This document outlines a source-grounded implementation design for cross-run cloud-agent task deduplication. The design addresses the need to prevent duplicate task execution in the cloud-agent system while strictly adhering to the existing fail-closed access policy and the three-role agent system architecture. It explains why a previous request to edit `scripts/cloud_agent/parse_trigger.py` and `publish_pr.py` was rejected and proposes a safe, staged approach that identifies protected files requiring owner-side changes and exact-SHA review.

## 2. Context and Problem Statement

The repository has a cloud-agent engineering execution/publishing workflow and separate read-only auditor and evidence-review workflows. `scripts/cloud_agent/role_contract.py` defines Engineering, Auditor, and Evidence Review policy roles, but its module docstring explicitly says it defines policy primitives and does not claim that all roles are deployed end-to-end (`role_contract.py:1-4,14-47`). The engineering workflow is `.github/workflows/cloud-ai-agent-pr-only.yml`; separate auditor and evidence-review workflows also exist. Deduplication should first cover engineering publication; cross-role deduplication is a separate future decision, not an existing capability.

A previous implementation request targeted `scripts/cloud_agent/parse_trigger.py` and `publish_pr.py`. This request was rejected by the fail-closed access policy. `scripts/agent_roles/pr_review.py:13-23` contains the auditor's changed-path findings list; it flags `scripts/cloud_agent/` changes and a set of named protected files. Separately, `scripts/cloud_agent/access_policy.py:9-18,20-37` defines protected workflow targets, owner-sign-off paths, and safe-path restrictions. These are distinct controls. `parse_trigger.py` and `publish_pr.py` are not in the auditor's named `PROTECTED` set, but the shared path policy restricts `scripts/cloud_agent/` targets (`access_policy.py:30`). The failed command was rejected by the command's access-policy validation; do not attribute that rejection to the auditor's `PROTECTED` list. The auditor's list includes:
- `.github/workflows/cloud-ai-agent-pr-only.yml`
- `.github/workflows/cloud-agent-owner-signoff.yml`
- `.github/workflows/agent-independent-auditor.yml`
- `.github/workflows/agent-evidence-review.yml`
- `.github/workflows/agent-eligible-auto-merge.yml`
- `scripts/cloud_agent/access_policy.py`
- `scripts/cloud_agent/signoff_merge.py`
- `scripts/cloud_agent/role_contract.py`
- `scripts/agent_roles/pr_review.py`
- `scripts/agent_roles/merge_eligible_pr.py`

The request to edit `parse_trigger.py` and `publish_pr.py` was rejected by the shared target-path policy. Any future owner-side changes to protected control-plane files must follow the repository's explicit review/sign-off rules. This design does not weaken those rules.

## 3. Deterministic Task-Key Canonicalization and Hashing

To enable deduplication, we need a deterministic way to generate a unique key for a task. The key must be based on the task's content and context, but must not include run-specific identifiers like run IDs or retry attempts, as these would prevent the reuse of a task key across different runs.

### 3.1 Task-Key Components

The task key is composed of the following components:

1.  **Project:** The name of the project (e.g., `football-prediction-app`).
2.  **Exact Target Paths:** A list of the exact, case-sensitive file paths that the task intends to modify. Paths are not lowercased or stripped.
3.  **Task Text:** Preserve case and meaningful whitespace. Normalize only line endings (`CRLF`/`CR` to `LF`) and remove leading/trailing whitespace; do not lowercase instructions or collapse internal whitespace.
4.  **Base Branch:** The name of the base branch for the PR (e.g., `main`).

### 3.2 Hashing Format

The task key is generated from one versioned canonical JSON object (schema version 1), with sorted keys, compact separators, UTF-8 encoding, and SHA-256. Target paths are a sorted set of exact, case-sensitive repository paths; reject duplicates and invalid paths before hashing. Include repository/project, exact target paths, conservatively normalized task text, and base branch. Exclude run IDs, attempt numbers, timestamps, and other transient values.

**Pseudocode:**
python
import hashlib
import json

def generate_task_key(project, target_paths, task_text, base_branch):
    """Generates a deterministic task key for deduplication."""
    # Normalize line endings only; preserve case and internal whitespace.
    normalized_text = task_text.replace("\\r\\n", "\\n").replace("\\r", "\\n").strip()
    components = {
        "schema_version": 1,
        "project": project,
        "target_paths": sorted(target_paths),  # Exact, case-sensitive paths
        "task_text": normalized_text,
        "base_branch": base_branch,
    }
    canonical = json.dumps(
        components, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


## 4. Safe Open-PR Discovery and Reuse Rules

The system must discover existing open PRs for the same task. This design initially scopes deduplication to engineering PRs in the same repository and base branch. Auditor/evidence-review outputs are read-only review artifacts and should not be treated as engineering task PRs.

### 4.1 Metadata Format

Each PR that is a candidate for reuse must have a specific metadata format. Proposed metadata may be stored in a clearly delimited PR-body block with a source-command reference. Treat all PR metadata as untrusted input. Before reuse, verify the source command comment by fetching it from the same repository, confirming the authenticated owner author, exact comment ID, and canonical command contents; recompute the key. Also verify the PR head repository is the expected repository, branch has the expected `agent/cloud-` prefix, base repository/branch match, and PR is open. A body field or comment alone cannot establish trust. Suggested fields:

- `task_key`: The SHA-256 hash of the task key, as defined in Section 3.
- `role`: The role that created the PR (e.g., `engineering`, `auditor`, `evidence_review`).
- `status`: The current status of the PR (e.g., `open`, `merged`, `closed`).
- `created_at`: The timestamp when the PR was created (ISO 8601 format).

### 4.2 Exact-Match Requirements

A PR is considered a duplicate of the current task if:
1.  The `task_key` in the PR's metadata matches the `task_key` generated for the current task.
2.  The `role` in the PR's metadata is the same as the role that is attempting to create the new PR.
3.  The `status` of the PR is `open`.

### 4.3 Cloud-Agent Branch Ownership

The current publisher creates `agent/cloud-<GITHUB_RUN_ID>` (`scripts/cloud_agent/publish_pr.py:72-74,89-99`). This is a run-scoped branch name, not a task key and not evidence of role-specific branch isolation. For cross-run reuse, retain the existing PR's validated branch name; do not create a new run branch for a task already represented by one verified open PR. When there is no match, normal creation may use the existing run-scoped naming convention.

### 4.4 Base Ancestry Validation

The base branch for a PR must be a direct ancestor of the current branch. This is validated by checking the Git history of the base branch. If the base branch is not an ancestor, the PR creation is rejected.

### 4.5 Target-Scope Validation

The target paths in the task must be within the scope of the role. For example, an engineering role can only modify source code, tests, and documentation. An auditor role can only read code and generate reports. The target-scope validation is performed by the `access_policy.py` module.

### 4.6 Verified Match Reuse and Fail-Closed Behavior

If exactly one open PR matches the task key and passes every trust, repository, branch, base-ancestry, metadata, and changed-file-scope check, safely reuse and update that PR in place on its existing branch. Do not create a second PR. If multiple matches exist, or any candidate fails a required validation, stop fail-closed with an actionable diagnostic; do not guess, rewrite unrelated branches, or silently fall back to creating another PR. A metadata match alone is never sufficient.

### 4.7 Zero-Match Behavior

If no matching open PR is found, the system proceeds to create a new PR. The new PR is created with the `agent/cloud-<run_id>` branch name and the `task_key` metadata is added to the PR description or a dedicated comment.

### 4.8 Legacy PR Handling

Legacy PRs that do not have the `task_key` metadata are not considered for deduplication. They are treated as normal PRs. The system will not attempt to add metadata to legacy PRs, as this could be a security risk.

## 5. API Permissions

The following API permissions are required for the deduplication system:

- **Read-only access to PRs:** To discover existing open PRs and check their metadata.
- **Read-only access to Git history:** To validate base ancestry.
- **Write access to PRs:** To create new PRs (only for the engineering role).
- **Write access to PR comments:** To add or update the `task_key` metadata.

`access_policy.py` is a repository-side path/target authorization policy, not a GitHub API token-scope grant (`access_policy.py:1-18,20-37`). Actual API access comes from workflow `permissions` for `GITHUB_TOKEN` and the separately configured GitHub App/PAT token permissions. Proposed least privilege: contents read for source/base inspection; pull-requests read for listing/getting PRs; issues read for verifying source owner comments; contents write only where branch commits or atomic claim refs are required; pull-requests write for creating/updating PRs; avoid issue-comment write unless metadata is deliberately stored in comments. Confirm actual fine-grained token permissions in the workflow and app configuration before implementation.

## 6. Race and Concurrency Risks

There are several race and concurrency risks associated with the deduplication system:

1.  **Race Condition on PR Creation:** Two different instances of the cloud-agent could attempt to create a PR for the same task at the same time. This could lead to two PRs being created, which would violate the fail-closed behavior.
2.  **Race Condition on Metadata Update:** Two different instances of the cloud-agent could attempt to update the metadata of an existing PR at the same time. This could lead to inconsistent metadata.
3.  **Race Condition on Branch Creation:** Two different instances of the cloud-agent could attempt to create a branch at the same time. This could lead to a conflict.

To mitigate these risks, the system uses a coordination mechanism based on the workflow's grouping and polling. The `cloud-ai-agent-pr-only.yml` workflow groups jobs by `comment_id` and `run_id` (lines 40-45). This ensures that for a given run, only one instance of the deduplication logic can execute. The `lineup_qa_runner.py` script (lines 6-15) reads retry context from a runner-local `RUNNER_TEMP` file, which is not a distributed lock but provides per-runner state. The existing workflow-level concurrency key is based on the comment ID or run ID (or a shared scheduled-poll key), not a computed task key (`.github/workflows/cloud-ai-agent-pr-only.yml:40-45`). It does not serialize identical commands submitted in different runs. `lineup_qa_runner.py:6-15` only reads bounded retry context from runner-local `RUNNER_TEMP`; it is not a lock. Proposed mitigation: compute the task key during command resolution and apply a downstream job-level concurrency group keyed by repository plus task key, with `cancel-in-progress: false`; re-scan open PRs after acquiring the slot and immediately before publication. GitHub Actions concurrency permits one running and one pending job per group, and a newer pending run can replace an older pending run, so this is coalescing rather than a durable queue. For stronger atomicity, use a durable task-claim record with conditional create/compare-and-swap and lease expiry; document crash recovery and stale-lease handling. Never claim that current workflow grouping or RUNNER_TEMP already provides cross-run locking.

## 7. Migration and Backward Compatibility Plan

The migration to the deduplication system is a phased approach that ensures backward compatibility.

### 7.1 Phase 1: Design and Testing

-   Design the deduplication system, as outlined in this document.
-   Write unit tests and integration tests for the deduplication system.
-   Test the system in a staging environment.

### 7.2 Phase 2: Engineering Role Implementation

-   Implement the deduplication logic in the engineering role's code.
-   Update the `access_policy.py` module to include the new permissions.
-   Update the `role_contract.py` module to include the handoff manifest fields.
-   **Protected Files Requiring Owner-Side Changes:**
    -   `scripts/cloud_agent/access_policy.py`
    -   `scripts/cloud_agent/role_contract.py`
    -   `scripts/agent_roles/merge_eligible_pr.py`

### 7.3 Phase 3: Auditor and Evidence-Review Role Implementation

-   Implement the deduplication logic in the auditor and evidence-review roles' code.
-   Update the workflow files to include the new permissions.
-   **Protected Files Requiring Owner-Side Changes:**
    -   `.github/workflows/agent-independent-auditor.yml`
    -   `.github/workflows/agent-evidence-review.yml`

### 7.4 Phase 4: Deployment and Monitoring

-   Deploy the changes to the production environment.
-   Monitor the system for any issues.
-   Gather feedback from users.

## 8. Focused Test Matrix

The test matrix for the deduplication system is as follows:

| Test Case | Description | Expected Result |
|-----------|-------------|-----------------|
| `test_generate_task_key` | Test the `generate_task_key` function with various inputs. | The function should return a consistent SHA-256 hash for the same inputs. |
| `test_duplicate_pr_discovery` | Test discovery of one fully verified matching PR. | Reuse/update that PR in place; do not create another PR. |
| `test_non_duplicate_pr_discovery` | Test the discovery of a non-duplicate PR. | The system should not find a duplicate PR. |
| `test_base_ancestry_validation` | Test the base ancestry validation. | The system should reject a PR if the base branch is not an ancestor. |
| `test_target_scope_validation` | Test the target scope validation. | The system should reject a PR if the target paths are out of scope. |
| `test_race_condition_handling` | Test identical submissions racing across different run IDs. | At most one task claim/PR is created; a second execution re-scans and reuses the verified PR. Document the pending-job coalescing limitation. |
| `test_legacy_pr_handling` | Test the handling of legacy PRs. | The system should not consider legacy PRs for deduplication. |
| `test_zero_match_behavior` | Test the behavior when no matching open PR is found. | Create one new PR on the existing run-scoped branch convention and attach verified task metadata. |

## 9. Staged Implementation Plan

The implementation is staged to ensure that each stage is thoroughly tested and reviewed before moving on to the next stage.

### 9.1 Stage 1: Design and Testing

-   **Owner-Side Changes Required:** None. This stage is purely design and testing.
-   **Exact-SHA Review Required:** None.

### 9.2 Stage 2: Engineering Role Implementation

-   **Owner-Side Changes Required:** Yes. The following protected files must be changed by the owner:
    -   `scripts/cloud_agent/access_policy.py`
    -   `scripts/cloud_agent/role_contract.py`
    -   `scripts/agent_roles/merge_eligible_pr.py`
-   **Exact-SHA Review Required:** Yes. The owner must review and approve the exact-SHA of the changes to these files.

### 9.3 Stage 3: Auditor and Evidence-Review Role Implementation

-   **Owner-Side Changes Required:** Yes. The following protected files must be changed by the owner:
    -   `.github/workflows/agent-independent-auditor.yml`
    -   `.github/workflows/agent-evidence-review.yml`
-   **Exact-SHA Review Required:** Yes. The owner must review and approve the exact-SHA of the changes to these files.

### 9.4 Stage 4: Deployment and Monitoring

-   **Owner-Side Changes Required:** None. This stage is deployment and monitoring.
-   **Exact-SHA Review Required:** None.

## 10. Source Evidence and Conclusion

Current implementation references reviewed for this design:

- `scripts/cloud_agent/publish_pr.py:72-74` — reads and validates `GITHUB_RUN_ID`.
- `scripts/cloud_agent/publish_pr.py:89-106` — resolves `main`, names the branch `agent/cloud-<run_id>`, reuses only that run's branch, and checks its diff scope.
- `scripts/cloud_agent/publish_pr.py:136-149` — looks up a PR by the same run branch and creates one if none exists.
- `scripts/cloud_agent/role_contract.py:1-4,14-47` — defines role/action policy primitives and disclaims deployment claims.
- `.github/workflows/cloud-ai-agent-pr-only.yml:40-45` — current concurrency grouping uses comment ID/run ID or scheduled polling.
- `scripts/agent_roles/lineup_qa_runner.py:6-15` — reads retry context from runner-local `RUNNER_TEMP`; no lock is implemented there.
- `scripts/agent_roles/pr_review.py:13-23` — auditor protected-path findings.
- `scripts/cloud_agent/access_policy.py:9-18,20-37` — shared workflow/path restrictions and owner-signoff policy.

Proposals in this document are design recommendations, not implemented behavior. This design is ready for a separate protected implementation proposal and exact-SHA review.

This design document provides a source-grounded implementation plan for cross-run cloud-agent task deduplication. It respects the fail-closed access policy and the three-role agent system architecture. The design specifies a deterministic task-key canonicalization and hashing format, safe open-PR discovery and reuse rules, and a staged implementation plan that explicitly identifies which protected files need owner-side changes and exact-SHA review. The design is ready for review and implementation.