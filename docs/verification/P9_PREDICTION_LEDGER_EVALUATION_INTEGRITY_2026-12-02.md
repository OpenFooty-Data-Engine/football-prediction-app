# P9 prediction ledger, result reconciliation and evaluation integrity — 2 December 2026

## Decision

**P9 technical integrity controls: COMPLETE. Calibration and accuracy evaluation: BLOCKED by the repository-visible ledger evidence.**

The prediction ledger, result reconciliation and evaluation pipeline already existed. The work below hardened its time/numeric eligibility rules and completed the readiness-decision audit trail. It does not authorize model activation or weight changes.

## Existing implementation reused

- `prediction_evaluation.py` already builds immutable prediction records, validates 1X2 probabilities, stores model version and weights, stores feature snapshots, verifies actual results, and calculates accuracy, Brier score, log loss, calibration bins and model-vs-Opta comparisons.
- `prediction_results.py` already groups result-sync candidates and requires exact fixture/provider/competition/season/participant evidence before accepting a final score.
- `free_fixture_result_sync.py` already verifies provider fixture IDs, participant orientation, competition/season, completed state and explicit final-score fields.
- `prediction_storage.py` persists the complete prediction record as JSONB and merges duplicate record IDs through immutable-field rules.

No replacement ledger, duplicate result-sync pipeline or second evaluation implementation was created.

## Technical corrections merged

### PR #692 — strict timestamps and numeric evidence

- Evaluation timestamps now require explicit timezone information. Naive prediction, kickoff, feature-snapshot, availability-snapshot and result-verification timestamps are not silently interpreted as UTC.
- Result-sync candidate grouping excludes timezone-naive kickoff values.
- Boolean values are rejected where probabilities or scores are expected. This includes 1X2 probabilities, binary-market probabilities, actual score outcomes, provider score pairs and free-source final scores.
- Internal result-check scheduler compatibility for naive previous-check timestamps remains unchanged; this is not source match evidence.

### PR #693 — immutable readiness-decision persistence

- New prediction records store `prediction_action_enabled`.
- The complete standard prediction-action decision is persisted in `prediction_readiness_decision_json`.
- The component-level readiness evidence is persisted in `prediction_component_readiness_json`.
- These fields join the immutable prediction-record merge set, so result reconciliation cannot rewrite the original readiness decision.
- The app passes its already-computed standard gate and component-readiness report into `build_prediction_record`.
- The JSONB storage path persists the complete record object; no database schema rewrite is required.

## Repository-visible ledger audit

The tracked `football_prediction_ledger.csv` currently contains nine rows.

| Check | Result |
|---|---:|
| Ledger rows | 9 |
| Non-empty kickoff timestamps | 4 |
| Timezone-naive kickoff timestamps | 4 |
| Missing kickoff timestamps | 5 |
| Timezone-aware kickoff timestamps | 0 |
| Legacy `prediction_before_kickoff=True` flags | 3 |
| Rows with verified-result evidence | 2 |
| Rows with an actual score pair | 2 |
| Feature-snapshot columns in the tracked CSV | 0 |

The three legacy pre-kickoff flags are not trusted as substitutes for source timestamps. Under the new strict rule, all nine repository-visible rows are ineligible for pre-match evaluation because each kickoff value is either missing or timezone-naive.

The tracked CSV does not show feature-snapshot/readiness columns. The active database JSONB record contents were not queried in this repository-only review; the code path now persists those fields, but live database contents cannot be inferred from the CSV.

No retained evaluation/calibration report was found in the repository tree. Therefore no accuracy, Brier-score, log-loss or calibration conclusion is reported.

## Acceptance and safety

- A naive source timestamp cannot qualify a prediction as pre-kickoff.
- Boolean values cannot masquerade as numeric probabilities or scores.
- Result reconciliation remains bound to exact provider fixture identity and verified final-score evidence.
- A prediction record stores the model version, weights, feature snapshot, readiness decision and component-readiness evidence.
- Readiness and feature snapshot fields are immutable across duplicate-record merges.
- Evaluation remains restricted to verified results and strictly pre-kickoff predictions.
- No evaluation was performed on the nine ineligible CSV rows.
- No model weights, feature formulas, TVD, ten-match window or 60/40 recency policy changed.
- No prediction, training, source collection or ledger data write was performed by this review.

## Validation

- PR #692 strict timestamp/numeric validation: Python tests and app import smoke passed.
- PR #693 readiness-decision persistence: Python tests and app import smoke passed.
- Main-branch validation is tracked separately after merge.

## Remaining release blockers

1. Replace missing/timezone-naive kickoff values only with source-backed timezone-aware UTC evidence; do not infer a timezone.
2. Ensure the tracked CSV/export is regenerated from the active ledger if it is intended to be an auditable export.
3. Confirm live JSONB records contain feature snapshots and readiness decisions using an authorized database read.
4. Accumulate enough eligible, verified pre-match predictions and results before reporting calibration or considering any model-weight change.

## Next priority

P10 — cross-repository evidence-bundle delivery and release acceptance: publish the engine's existing validated standings, strength-of-schedule and ranking contracts through a versioned bundle, deliver it to the app selected-fixture path, and close the missing contract/timestamp evidence blockers without changing model weights or collecting artificial fixture volumes.
