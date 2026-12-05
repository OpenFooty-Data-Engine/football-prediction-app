# Autonomous Development Pipeline Audit (2026-12-05)

## Executive Summary

The previous report materially misrepresented the pipeline state, incorrectly claiming a lack of isolated roles when specific role workflows exist. The current implementation is a **single engineering pipeline** (see docs/THREE_AGENT_SYSTEM_OPERATING_MODEL.md:52). The auditor and evidence-review roles are **not operational** as distinct, isolated execution paths. The system relies on sequential execution within a shared workflow, not on independent, role-gated queues.

## Actual Workflow Tracing

- **Command Parser/Retry:** Handled via `docs/REMOTE_AI_AGENT_SETUP.md:146-149`. Claims are claimed via `github-actions[bot]` reaction; failure after claim is **not** automatically replayed (fail-closed). Bounded retry is absent; failure requires manual inspection/correction.
- **Proposal Generation/Validation:** Handled by the Engineering role via `scripts/agent_roles/pr_review.py` (e.g., `football-prediction-app/scripts/agent_roles/pr_review.py:268-272`). Validation relies on fixed offline tests (e.g., `test_cloud_agent_patch_agent.py:37-41`).
- **PR Creation/Evidence Review:** PR creation is handled by the publisher, not the model. Evidence gathering is source-backed, citing specific paths (e.g., `OpenFooty-Data-Engine/docs/PROGRESS_TRACKER.md`).
- **Role Existence:** `agent-evidence-review.yml`, `agent-independent-auditor.yml`, and `agent-lineup-qa.yml` exist, but the current workflow (`docs/THREE_AGENT_SYSTEM_OPERATING_MODEL.md:52`) shows they are **not yet operational** as isolated, distinct execution paths.

## Existing Controls (Verified by Code/Docs)

1. **Read-Only Boundaries:** Roles are constrained (e.g., `scripts/agent_roles/pr_review.py:190` specifies `permissions':'read-only audit plus pull-request approval only; no contents, settings, or merge permissions`). `LINEUP_QA_REVIEW_CHECKLIST.md:5-9` confirms read-only nature.
2. **Stale SHA Rejection:** Enforced via immutable handoff identifiers (see `docs/REMOTE_AI_AGENT_SETUP.md:148`). `scripts/agent_roles/merge_eligible_pr.py:126` checks manifest against SHA.
3. **Bounded Execution:** Free-tier usage is bounded (e.g., `docs/REMOTE_AI_AGENT_SETUP.md:146-150`), and quota exhaustion results in terminal failure, not silent retry (e.g., `test_cloud_agent_patch_agent.py:73-77`).
4. **Owner Signoff Gate:** Explicitly required for final merge (e.g., `docs/verification/AGENT_SYSTEM_SMOKE_TEST_2026-12-05.md:55-59`).

## Missing Controls (Root Cause of Inaccuracy)

1. **Isolated Role Queues:** The system currently uses a **single shared concurrency group** (`docs/THREE_AGENT_SYSTEM_OPERATING_MODEL.md:52`), not distinct, isolated queues for Engineering, Auditor, and Evidence Review.
2. **Operational Role Isolation:** The auditor and evidence-review roles are **not operational** as independent execution paths; they are design baselines, not deployed controls (`docs/REMOTE_AI_AGENT_SETUP.md:150`).
3. **Semantic Review:** No code implements semantic review; review is based strictly on artifact presence and SHA matching. An Actions run can be green while PR content is stale if the workflow checks pass against the *claimed* SHA, not against semantic content validation.
4. **Duplicate Detection:** Duplicate detection exists in the *data engine* (`OpenFooty-Data-Engine/PROJECT_GUIDELINES.md:10`), but not explicitly as a required control within the *agent pipeline* validation manifest.

## Recommendations

1. Implement role-aware request schema and separate workflow entry points with distinct concurrency groups (as per `docs/REMOTE_AI_AGENT_SETUP.md:150` requirement 1).
2. Operationalize the auditor and evidence-review roles with dedicated, isolated execution paths.

- Evidence: `football-prediction-app/docs/THREE_AGENT_SYSTEM_OPERATING_MODEL.md:52-54`
- Excerpt: `The current workflow is a single engineering pipeline. Its .github/workflows/cloud-ai-agent-pr-only.yml has one shared non-scheduled concurrency group, one request resolver, one patch generator, one publisher, and one conditional merge stage. The model is Cloudflare-backed and receives no GitHub token; the publisher and owner-signoff scripts perform GitHub writes outside the model process.`
- Evidence: `football-prediction-app/scripts/agent_roles/pr_review.py:268-272`
- Excerpt: `labels=fresh_labels
    result='needs-attention' if findings else ('approved' if approval_status in {'approved','already-approved'} else 'approval-not-confirmed')
    report={'role':'auditor','repository':REPO,'pull_request':number,'head_sha':sha,'result':result,'approval_status':approval_status,'checks_state':state,'changed_files':paths,'findings':findings,'checks':labels,'permissions':'read-only audit plus pull-request approval only; no contents, settings, or merge permissions','approval_or_merge':approval_status in {'approved','already-approved'},'merge_authority':False}
    Path('role-review-report.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    summary=os.environ.get('GITHUB_STEP_SUMMARY')`
- Evidence: `football-prediction-app/LINEUP_QA_REVIEW_CHECKLIST.md:5-9`
- Excerpt: `5: The Lineup QA Helper is a read-only reviewer. It may inspect PR diffs, source evidence, immutable forecast records, test results and reports, then publish a review. It must not edit source/tests, alter workflows or permissions, approve as owner, merge, or write production data.
6: 
7: This protocol is executed by .github/workflows/agent-lineup-qa.yml after the exact-SHA Python test workflow completes. The helper is model-assisted and read-only: its report is advisory, cannot approve or merge, and cannot override the independent auditor or owner gates. It skips PRs without a lineup-related diff and discards stale SHAs.
8: 
9: Before reviewing, record repository, PR number, exact 40-character head SHA, base SHA, UTC review time, helper run ID, test run IDs and changed-file manifest.`