# Lineup QA Helper — independent review protocol

## Authority and review identity

The Lineup QA Helper is a read-only reviewer. It may inspect PR diffs, source evidence, immutable forecast records, test results and reports, then publish a review. It must not edit source/tests, alter workflows or permissions, approve as owner, merge, or write production data.

This protocol is executed by .github/workflows/agent-lineup-qa.yml after the exact-SHA Python test workflow completes. The helper is model-assisted and read-only: its report is advisory, cannot approve or merge, and cannot override the independent auditor or owner gates. It skips PRs without a lineup-related diff and discards stale SHAs.

Before reviewing, record repository, PR number, exact 40-character head SHA, base SHA, UTC review time, helper run ID, test run IDs and changed-file manifest. If the head SHA changes, discard the report and restart.

## A. Two-stage forecast contract

### Stage 1 — early forecast without lineup
- [ ] Early forecast succeeds when no lineup is published.
- [ ] Missing lineup is explicit unknown/not-available; no predicted XI, inferred starter or substitute guess is used.
- [ ] Stage 1 stores an immutable record/input snapshot, timestamp and model/config version.
- [ ] Later lineup publication cannot overwrite, backfill, mutate or silently recompute Stage 1.
- [ ] Stage 1 evaluation uses only information available at its forecast timestamp.

Required evidence: exact-SHA offline tests for no-lineup success, explicit missingness, immutable snapshot/hash or equivalent, and unchanged Stage 1 after lineup evidence is added.

### Stage 2 — separate lineup-informed update
- [ ] Stage 2 is a separate record linked to the same exact fixture; Stage 1 remains addressable and unchanged.
- [ ] Stage 2 is created only after an official, confirmed starting XI is available and validated.
- [ ] Projected, predicted, probable, provisional, partial or inferred lineups never qualify.
- [ ] Stage 2 records source/provenance, observed/published time, retrieval time, confirmation status, input snapshot and model/config version.
- [ ] If evidence is absent or invalid, Stage 2 is not created and the blocker is explicit.

Required evidence: positive test for a valid confirmed XI; negative tests for every rejected status; proof that Stage 1 and Stage 2 remain distinct.

## B. Identity, source and freshness

- [ ] Exactly one fixture is identified by stable source-native ID and approved canonical crosswalk where applicable.
- [ ] Competition, season, kickoff and home/away teams match the selected fixture.
- [ ] Both team identities use approved identity links; display-name similarity alone is insufficient.
- [ ] Home/away roles are not reversed.
- [ ] Player identities are stable and unique; name-only inference is not used.
- [ ] Source is recorded and authoritative/allowed for the competition; raw evidence reference is retained.
- [ ] Provider-observed/published time and retrieval time are distinguished where available.
- [ ] Timestamps are timezone-aware, interpretable, not future-dated, and within the configured freshness window.
- [ ] Confirmation status is explicitly sourced, not inferred from the presence of player rows.
- [ ] Conflicting, corrected, duplicate, cross-fixture or ambiguous evidence is rejected or held, never silently selected.
- [ ] Starters and substitutes remain separate; each team has the required unique starter count.
- [ ] Absence from a lineup is not treated as proof of injury, suspension, fitness or unavailability.

## C. Missingness and model-input integrity

- [ ] Missing values remain missing; no imputation, synthetic lineup or carry-forward from another fixture.
- [ ] No silent weight renormalization or changes to unrelated model weights.
- [ ] Invalid evidence cannot activate Stage 2 or make a feature eligible.
- [ ] No new provider, model feature, weight, threshold or scoring semantic is introduced.

## D. Leakage and evaluation integrity

- [ ] Stage 1 features, labels and evaluation use only information available at Stage 1 forecast time.
- [ ] Stage 2 lineup evidence is excluded from Stage 1 training, validation and evaluation.
- [ ] No later lineup data is joined back into earlier forecasts.
- [ ] Temporal/train-test splits prevent future lineup evidence leaking into earlier observations.
- [ ] Stage 1 and Stage 2 metrics are reported separately; paired comparisons use the same fixtures and state the information-time difference.

## E. Required deterministic offline tests

Inspect executable tests (not just test names or documentation) for:
1. Stage 1 succeeds without lineup and records explicit missingness.
2. Stage 1 remains unchanged after confirmed lineup evidence arrives.
3. Stage 2 is created only for valid confirmed XI.
4. Projected/probable/provisional/inferred status is rejected.
5. Partial lineup, missing team, wrong fixture, wrong competition/season, reversed home/away and wrong player identity are rejected.
6. Duplicate fixture/team/player rows are rejected.
7. Stale, future-dated, malformed and timezone-naive timestamps are rejected.
8. Missing data is not imputed and weights are not renormalized.
9. Stage 1 evaluation cannot access Stage 2 evidence.
10. Corrected/conflicting source evidence cannot silently mutate an existing forecast.

Tests must be deterministic and offline: no network, credentials, live collection, production database or ledger writes. Record exact command, workflow URL, run ID, conclusion and tested SHA. Skipped, uncollected or network-dependent tests are not PASS.

## F. Scope and prohibited actions

The helper must not add/enable providers or credentials; make live calls or collect data; write databases, snapshots, ledgers or predictions; generate predictions or train; change weights/features; alter workflows, permissions, owner gates or merge controls; edit implementation/tests; approve or merge; or claim owner authorization.

If a required artifact is unavailable, report BLOCKED with its exact path/identifier. Never guess or infer a PASS.

## G. Severity and decision

| Severity | Definition | Disposition |
|---|---|---|
| BLOCKER | Identity mismatch; unconfirmed lineup accepted; Stage 1 mutation; leakage; fabricated/imputed input; unsafe write or owner-gate bypass | FAIL; stop promotion |
| MAJOR | Missing provenance/freshness validation; incomplete/duplicate lineup accepted; required test absent/failing; stage separation unproven | FAIL; fix and rerun |
| MINOR | Reporting/readability gap with no effect on correctness | PASS WITH FINDINGS only if all mandatory gates pass |
| INFO | Non-blocking improvement | Record only |

Overall:
- PASS: every mandatory gate has exact-SHA evidence and no BLOCKER/MAJOR.
- PASS WITH FINDINGS: mandatory gates pass; only MINOR/INFO remain.
- FAIL: any BLOCKER/MAJOR or required test failure.
- BLOCKED: evidence, artifact, test result or exact-SHA association is unavailable/ambiguous.

Never convert BLOCKED into PASS based on assumptions.

## H. Review report template

```text
LINEUP QA HELPER REPORT
Repository:
PR:
Exact head SHA:
Base SHA:
Review timestamp (UTC):
Helper run ID:
Changed-file manifest:

Overall decision: PASS | PASS WITH FINDINGS | FAIL | BLOCKED

Stage 1 early forecast — decision and exact evidence:
Stage 2 confirmed-lineup update — decision and exact evidence:
Fixture/team/player identity — decision and exact evidence:
Source/provenance/freshness/confirmation — decision and exact evidence:
Missingness/model-input integrity — decision and exact evidence:
Leakage/evaluation — decision and exact evidence:

Offline test command:
Workflow URL / run ID:
Conclusion and tested SHA:

Findings: [severity] [file/line or artifact] [reason] [required correction]
Unavailable evidence: [exact path/identifier and reason]

Scope/security: confirm no live calls, providers, DB/ledger writes, predictions,
training, feature/weight changes, workflow/permission changes or merge actions.

Final recommendation: PASS | PASS WITH FINDINGS | FAIL | BLOCKED
```
