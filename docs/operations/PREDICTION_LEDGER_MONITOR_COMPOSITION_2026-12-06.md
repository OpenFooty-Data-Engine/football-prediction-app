# Prediction-ledger monitor composition decision — 2026-12-06

## Decision

Do not merge, schedule or dispatch a prediction-ledger monitor until a real, owner-approved prediction-ledger record exists. The project has not yet completed the fixture-to-prediction-to-ledger-to-verified-result-to-learning E2E path. An empty ledger must never be reported as healthy.

PR #975 is already merged. It is a comparison/audit note, not a branch that needs rebasing. This document supersedes its brief recommendation with a file-level decision based on the actual #940 and #941 diffs.

## What each proposal contributes

### PR #940 — scheduled/manual read-only runner

Files:
- `.github/workflows/prediction-ledger-integrity-monitor.yml`
- `prediction_ledger_integrity_monitor.py`
- `test_prediction_ledger_integrity_monitor.py`

Useful behavior:
- `workflow_dispatch` plus a daily schedule; read-only contents permission.
- Fails if `DATABASE_URL` is absent rather than pretending the ledger is empty.
- Uses `SET TRANSACTION READ ONLY` and a SELECT from `prediction_ledger`.
- Checks required identity fields, timestamps, pre-kickoff ordering, 1X2 probabilities, duplicate/mismatched record IDs and partial actual-score pairs.
- Explicitly labels fixture coverage `NOT_ASSESSED_NO_EXPECTED_FIXTURE_BASELINE`; it does not claim to know fixtures with no prediction.

Blocker:
- `audit_prediction_records([])` currently returns `HEALTHY` with zero records and zero errors. This is false-healthy for an empty/uninitialized ledger. It must return a distinct `NOT_READY_NO_LEDGER` (or `UNKNOWN`) state and a non-zero/neutral exit outcome before the scheduled workflow can be enabled.

### PR #941 — feature-snapshot validation

Files:
- `prediction_integrity_monitor.py`
- `test_prediction_integrity_monitor.py`

Useful behavior:
- Validates feature snapshot JSON, supported v1/v2 schema, capture timestamp, home/away team objects and calculated feature object.
- Checks database/payload record identity, fixture identity, timestamp ordering, probabilities, and separately counts verified results and fixtures awaiting a result after kickoff.
- Keeps the audit read-only and does not treat a missing final score for an upcoming fixture as an integrity error.

Blocker:
- `audit_prediction_records([])` currently returns `SUCCESS` with zero records. It must report a distinct empty-ledger/not-ready state.
- The current implementation uses a probability-sum tolerance of 0.11, while #940 uses 0.6. Before combining them, agree on the stored probability precision and test the mathematically justified tolerance; do not silently choose the looser value.
- The #941 proposal has no scheduled/manual workflow of its own; use #940's runner only after the combined audit is corrected and accepted.

## Safe composition after the first approved ledger row

1. Start from current `main`; do not rebase or merge the already-merged PR #975.
2. Carry forward #940's manual/scheduled runner, missing-secret failure, read-only transaction and artifact publication.
3. Carry forward #941's feature-snapshot validation and result lifecycle counts.
4. Implement one shared audit function/schema rather than retaining two similarly named monitor modules.
5. Make empty-ledger status explicit (`NOT_READY_NO_LEDGER` or `UNKNOWN`); the workflow must not publish HEALTHY/SUCCESS when there are no records.
6. Preserve `coverage_assessment=NOT_ASSESSED` until an independently validated expected-fixture baseline exists.
7. Keep partial/missing actual scores separate from corruption: upcoming fixtures may have no score; a past fixture awaiting a verified result is a separate follow-up signal.
8. Keep DB reads read-only, bounded by connection/statement timeout, and do not create tables or write monitoring rows.

## Acceptance tests before any merge/activation

- Missing `DATABASE_URL` fails safely; no empty/healthy report is emitted.
- Empty ledger returns `NOT_READY_NO_LEDGER`/unknown and never HEALTHY/SUCCESS.
- Read-only transaction precedes SELECT; no INSERT/UPDATE/DELETE/DDL/commit path exists.
- Valid non-empty row is healthy only when required identity, timestamp, probabilities and feature snapshot evidence are valid.
- Duplicate database IDs, payload ID mismatch, missing fixture identity, malformed payload and invalid probabilities are reported.
- Missing/invalid/unsupported feature snapshot, invalid capture time, missing home/away structures and missing calculated fields are reported.
- Prediction at/after kickoff is a blocking issue.
- Missing final score for a future fixture is not an error; a post-kickoff unresolved result is separately counted.
- Probability precision/tolerance is justified with boundary tests.
- Coverage remains NOT_ASSESSED without a validated expected-fixture baseline.
- Manual and scheduled runs upload sanitized reports only; no DB writes, prediction, learning, weight or TVD changes.

## Current disposition

Keep PRs #940 and #941 as draft/deferred proposals until the first approved ledger row exists and the empty-ledger semantics are corrected. Do not enable their schedule or run their database audit against production merely to create a zero-row “healthy” baseline. Once a real E2E prediction is explicitly authorized and stored, create one current-main integration PR with the composition above; close the two drafts as superseded only after that replacement passes tests and independent review.
