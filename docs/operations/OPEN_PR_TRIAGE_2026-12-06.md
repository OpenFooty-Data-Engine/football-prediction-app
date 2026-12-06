# Verified Open PR Inventory and Triage — 2026-12-06

## Assignment verification

The GitHub PR API was checked directly. At the time of this audit, every open PR listed below had an empty `assignees` array and an empty `requested_reviewers` array. Cloud-agent workflow claims are tracked separately by run ID; a PR authored by the cloud-agent is not automatically assigned to an agent in GitHub.

### App repository — open and unassigned

- #805 — provider qualification and diagnostics
- #855 / #857 — gated OpenFooty handoff design and audit
- #921 — task-key identity contract correction
- #932 — cross-run task-level publisher deduplication
- #933 / #934 — owner-signoff bootstrap design and agent deliverable quality audit
- #935 — raise bounded source-read limit to 80,000 characters
- #940 / #941 — read-only prediction-ledger monitor alternatives
- #963 — App identity-bridge evidence audit
- #965 — consolidated Independent Auditor / Evidence Review workflow
- #966 — existing model scoring reuse audit
- #967 — active OpenFooty E2E acceptance matrix
- #970 — 30-minute Streamlit health monitor and P3 operational plan
- #972 — current App–Engine handoff design/audit reconciliation
- #977 — current-main rebased task-key identity contract (draft; checks pending)

### Engine repository — open and unassigned

- #1225 — earlier Evidence Review handoff fix
- #1254 — stale-SHA / malformed check-run response guard
- #1258 — corrected current fixture audit
- #1261 — E2E acceptance matrix
- #1262 — seven-family candidate evidence audit
- #1264 — best native fixture candidate comparison
- #1266 — corrected E2E task hub
- #1267 — GOAL API history/statistics probe status (explicitly not executed)
- #1268 — current + immediately preceding season history policy audit
- #1269 — model-component evidence next-steps audit

## Current group decisions and work assignments

- **Evidence Review: #958/#961 closed; #965 is the consolidated replacement.** The Independent Auditor runs directly on pull_request; Evidence Review waits only for that auditor workflow completion and checks the exact SHA. Python tests no longer trigger Evidence Review directly. Tests and auditor pass on #965; Evidence Review remains NOT READY because protected workflow files changed. Owner signoff is still required.
- **Health monitoring: #936/#937 closed; #970 is the consolidated replacement.** It retains the 30-minute cadence, manual/post-deployment triggers, bounded retries and authentication-safe route classification. Checks and auditor passed; human review remains.
- **Acceptance matrix: #907 closed; #967 is the current replacement.** It reflects the active read-only OpenFooty v2 picker, candidate fixture evidence, empty App identity bridge and missing component scores.
- **Task identity: #921 is stale/non-mergeable; #977 recreates its two-file contract fix on current main.** #921's focused/full offline profile passed 1,828 tests and its exact-SHA auditor passed. #977 is a draft and must rerun checks before review. #932 is a separate protected publisher integration and is not ready to merge.
- **Agent access: #935 remains open and protected.** Its 80k per-file read cap is needed because active app.py is about 68.5 KB and the current 50k limit blocked an agent inspection. The total 200k cap and path restrictions remain. Exact owner signoff is required.
- **Ledger monitor: #940/#941 remain open and unassigned.** Neither is sufficient alone: #940 has the scheduled/manual runner and explicit coverage/season reporting; #941 has feature-snapshot validation. The corrected comparison recommends composition, rebase and tests, not merging either alone.
- **Handoff design: #855/#857 remain open and complementary; #972 is the current reconciliation note.** The active v2 path remains read-only and stops before model invocation.
- **Agent quality/security: #933/#934 remain open.** They are not superseded by #965 or #967: #933 covers owner-signoff bootstrap design; #934 covers semantic acceptance and deliverable quality.
- **Provider smoke test: #815 closed as superseded by merged #974**, which sets a smaller 1,024-token response budget with temperature 0 and schema validation retained.
- **Identity evidence: #963 reports Engine-side candidate IDs and confirmed membership decisions, but the active App bridge is empty and App team IDs remain unknown.**
- **Model scoring: #966 is documentation-only.** An unrelated engine.py edit was reverted; the current audit distinguishes legacy scoring functions from the active OpenFooty v2 path.

## Closed as superseded

- App #958/#961 → #965
- App #936/#937 → #970
- App #907 → #967
- App #914 → #934
- App #815 → merged #974
- Engine #1255/#1257/#1196 → later corrected audit/task-hub work
- Engine #1260/#1263 → #1266
- Engine #1265 → #1267

## E2E readiness status

Fixture existence is evidenced from one provider for both GOAL API Everton–Fulham and OpenFootball Millwall–Sheffield United; a second provider is not required for existence. Neither candidate currently passes all admission/model gates:
- GOAL API has a native fixture ID and UTC kickoff, but GOAL API team links are unapproved and its history/statistics endpoints have not been probed.
- OpenFootball has a collector fixture key but no timezone or separate source_record_id; retained completed history is Millwall 8 / Sheffield United 6 against 10 required each.
- Engine model-component evidence emits null scores and scoring_enabled=false.
- App identity bridge mappings are empty.
- The active App picker is read-only; no prediction, ledger write, final-result verification or learning event has occurred.

## Merge guardrails

Do not merge protected workflow, publisher, access-policy or agent-control-plane changes without exact-head-SHA owner signoff and the required evidence packet. Documentation PRs marked READY are ready for human review only, not automatic approval. No database writes, identity approvals, predictions, training, imputation or model-weight changes were performed by this triage.
