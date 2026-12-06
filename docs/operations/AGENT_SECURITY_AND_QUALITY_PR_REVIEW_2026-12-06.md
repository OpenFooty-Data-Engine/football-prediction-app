# Agent Security and Deliverable Quality PR Review — 2026-12-06

## Decision

PR #933 and PR #934 are **not superseded** by PR #965 or PR #967. Keep both open for human review; do not close them on the basis of the previous inaccurate summary.

## PR #933 — owner-signoff bootstrap design

PR #933 documents a compliant bootstrap path for owner signoff and protected control-plane changes. PR #965 changes the workflow trigger relationship (direct pull_request auditor, then Evidence Review after auditor completion), but it does not implement or replace the owner-signoff bootstrap design. The exact-SHA owner-signoff boundary remains in force. The design remains relevant until the bootstrap path is implemented or explicitly rejected by the owner.

## PR #934 — agent deliverable quality audit

PR #934 documents the semantic acceptance and deliverable-quality problem: agents can produce a PR that passes syntax/tests while failing the actual task (e.g., whitespace-only/no-op changes, placeholder tests, incomplete target coverage or unsupported claims). PR #967 is an E2E acceptance matrix; it does not replace the agent quality audit. The audit remains relevant and should be refreshed against current main after the publisher/dedup work is resolved.

## Current agent failure evidence

- Single-source fixture gate tasks aimed at standard_prediction_gate.py were obsolete because app.py's active configuration renders the OpenFooty v2 picker and stops before the legacy path.
- The attempted app.py caller task was blocked by the agent's 50,000-character per-file source-read ceiling; active app.py is about 68.5 KB. PR #935 proposes 80,000 per-file characters while preserving the 200,000 total cap and path restrictions.
- Several code-generation retries failed before patch generation because configured Cloudflare quotas were exhausted, NVIDIA returned malformed structured output, and Gemini returned HTTP 429.
- Other attempts produced no-op or invalid deliverables: whitespace-only workflow changes, placeholder tests, and provider-probe reports with assumed HTTP/count values rather than response evidence. These were rejected or corrected; none were treated as successful implementation.
- The task-level dedup publisher still requires the PR #921 identity contract and protected PR #932 integration to be completed in order.

## Current safeguards and remaining actions

1. Preserve the Independent Auditor and Evidence Review as separate roles. PR #965 now has the correct trigger design on its branch, but Evidence Review is NOT READY because protected workflow files changed; exact-SHA owner signoff remains required.
2. Keep PR #935 as a separate protected access-policy decision. The 80k file cap is needed for the current app.py size; the total cap and restricted-path checks remain unchanged. Do not merge without exact-head-SHA owner signoff.
3. Keep PR #933 open for owner-signoff bootstrap review.
4. Keep PR #934 open for quality-gate review and refresh it after current agent reliability work.
5. Require semantic acceptance evidence: exact target files changed, focused and full tests passed, no placeholder assertions, no no-op diff, and source-backed evidence for any claimed live probe.
6. Assign small, bounded tasks and retry failed tasks only after identifying whether the failure was quota/provider, source-read access, invalid target coverage or actual code/test failure.

## Conclusion

PR #933 and #934 remain distinct and useful. PR #965 improves the Evidence Review trigger architecture; PR #967 improves E2E acceptance visibility. Neither replaces owner-signoff bootstrap design or semantic deliverable-quality controls. No protected workflow, access policy, publisher code, database, prediction or model setting was changed by this review.
