# Lineup QA Helper — deployment and operating contract

## Purpose

The Lineup QA Helper is a separate, read-only review role that checks implementation PRs against LINEUP_QA_REVIEW_CHECKLIST.md. It is independent of the engineering agent, generic Independent Auditor and Evidence Review role. It does not edit the implementation or tests.

## Trigger and evidence

- Workflow: .github/workflows/agent-lineup-qa.yml
- Trigger: completion of the Python tests workflow for a pull request.
- The workflow binds the review to the exact tested 40-character PR head SHA.
- It skips closed PRs, stale heads and PRs whose diff contains no lineup-specific implementation or test changes.
- It reads the checklist from the trusted main checkout, the test workflow from the exact tested SHA, and the PR's changed-file patches through the GitHub read API.
- The report records the PR/base/head SHAs, helper run ID, Python test run ID/URL/conclusion, exact test commands and changed-file manifest.
- The report is archived as the lineup-qa-report.json artifact and posted as an idempotent exact-SHA PR comment.

## Review scope

The helper evaluates the two-stage forecast contract, immutability of the early forecast, confirmed-XI eligibility for the later update, fixture/team/player identity, source provenance, timestamps/freshness, missingness, model-input integrity, leakage and deterministic offline test evidence. It must use BLOCKED when required evidence is unavailable and must never invent a PASS.

## Inference and privacy boundary

The helper uses the configured Cloudflare Workers AI primary account and the separately configured secondary account only when the primary account's daily free quota is explicitly exhausted. It tries the configured free models with bounded transient retries. It makes no paid-model request and does not receive a GitHub token in the model payload. The GitHub token is used only by the local workflow process to read PR/test metadata and publish the report comment.

## Permissions and prohibitions

The workflow has contents: read, pull-requests: read, actions: read and issues: write solely for the report comment. It has no contents: write, pull-requests: write, actions: write, approval or merge permission. The helper does not execute PR code, call football-data providers, collect data, write databases/ledgers/predictions, train, change features/weights, edit files, approve or merge.

## Decision semantics

- PASS: every mandatory checklist gate is supported by exact evidence.
- PASS WITH FINDINGS: all mandatory gates pass and only minor/informational findings remain.
- FAIL: a blocker/major finding or required test failure exists.
- BLOCKED: evidence, model response, exact-SHA association or test command is unavailable or ambiguous.

A helper PASS is advisory evidence only. The generic Independent Auditor, Evidence Review, owner sign-off, branch protection and repository acceptance gates remain authoritative. The helper never grants permission to merge or promote lineup data into prediction inputs.

## Runtime

The helper has a 240-minute workflow timeout, uses bounded model retries and primary/secondary Cloudflare quota failover. Infrastructure failures are eligible for the repository's automatic failed-job retry workflow, capped at three attempts; explicit daily-quota exhaustion suppresses futile retries. Normal reviews should complete much sooner; the timeout is a ceiling, not a target runtime.
