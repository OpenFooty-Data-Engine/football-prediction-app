# Parallel Model V2 — Implementation and Validation Contract

**Status:** candidate design; not production-promoted  
**Created:** 2026-12-07  
**Control:** existing seven-component model (immutable baseline)  
**Candidate:** parallel V2 feature-enhanced model

## Non-negotiable model governance

1. Preserve the existing model implementation, weights, tactical subweights, Poisson output, and 60/40 ten-match recency rule as Model V1. Do not edit V1 behavior to make V2 appear better.
2. Run V1 and V2 against the same fixture, same prediction cutoff, and same verified input snapshot. Store separate model versions, feature schema versions, probabilities, timestamps, readiness decisions, and provenance.
3. Do not overwrite historical predictions or feature snapshots. A missing historical feature is unknown, not zero and not an invitation to fetch a post-match value.
4. V2 remains shadow/offline until chronological out-of-sample tests pass. No automatic production promotion.
5. Predictions must be possible without confirmed lineups. Lineup-dependent evidence is optional and late-arriving; missing lineups must be explicitly represented and must not block a baseline forecast if the approved non-lineup feature path is complete. Do not fabricate player availability scores.

## V2 candidate feature plan

The existing seven top-level weights remain the initial fixed allocation. Improvements are made within component calculations or as non-weighted validation/risk controls. No new arbitrary percentage weights are introduced.

| Existing component | V2 candidate enhancement | Required evidence |
|---|---|---|
| Recent form (20%) | Retain newest-five 60% / previous-five 40%; add performance-vs-results context so recent scorelines are not the only signal | Strictly pre-cutoff match results and, where available, xG/xGA |
| Goals scored (10%) | Blend actual scoring with chance creation and shot quality; distinguish sustained creation from finishing spikes | Match-level xG, shots and shot-quality provenance |
| Goals conceded (10%) | Add xGA, big chances conceded and defensive shot-quality measures | Match-level opponent xG/chance data |
| Home/away (10%) | Estimate venue advantage by team and competition with shrinkage toward competition baseline | Verified venue-specific histories; no invented scores |
| Strength of schedule (15%) | Adjust opponent strength using strength at the time of each historical fixture and performance quality | Chronological opponent-strength snapshots |
| Player availability (5%) | Improve impact-weighted availability and goalkeeper/key-defender status; permit a no-lineup path with explicit unknowns | Timestamped availability evidence and validated player impact |
| Tactical (30%) | Improve pressing/transition exposure, defensive compactness, attacking approach and matchup compatibility | Separate, source-backed tactical subcomponent scores; TVD remains diagnostic until validated |

### Non-weighted safeguards

- **Market movement:** record opening and latest pre-kickoff odds, normalize bookmaker probabilities for margin, and classify agreement / moderate disagreement / major disagreement. Initially this is a warning and reassessment trigger, not an extra model weight or automatic market override.
- **Rest, congestion and travel:** expose days since previous match, matches in rolling windows, and travel distance only when fixture chronology and locations are verified.
- **Goalkeeper context:** record confirmed starter/status and available performance evidence; unknown remains unknown.
- **Late team-sheet reassessment:** append a new timestamped forecast revision when lineups arrive; never mutate the earlier forecast.
- **Uncertainty:** expose calibrated probabilities and a confidence/coverage label. Do not equate a high top-outcome probability with proven reliability.
- **Post-match diagnosis:** classify errors as strength/feature error, information error, or performance variance (e.g. outcome diverging from xG). Red cards, penalties and other in-match events are diagnostic explanations, never pre-match predictors.

## Required data contract

Every V1 and V2 forecast must retain:
- canonical fixture and competition/season identities;
- timezone-aware prediction cutoff and kickoff;
- exact immutable feature snapshot captured no later than the forecast timestamp and strictly before kickoff;
- per-feature source, source record/reference, fetched/captured timestamp, freshness, coverage and validation status;
- explicit null/missing reason for unavailable optional evidence;
- model version, feature schema version, readiness decision, probabilities and output markets;
- optional forecast revision lineage for late team news.

A feature is eligible only if its evidence timestamp is no later than the forecast cutoff. A value collected after kickoff is never eligible for a pre-match forecast. A value collected after the historical prediction cutoff cannot be backfilled into that historical snapshot.

## 30-day comparison protocol

For the requested 30-day window (2026-11-07 through 2026-12-06 inclusive):

1. Export the raw prediction ledger and immutable prediction-time snapshots; verify the export is from the live source or clearly identify it as an archive.
2. Deduplicate by canonical fixture. Require a verified final 90-minute result and a valid V1 forecast. Require V2 feature availability at the same historical cutoff for paired comparison.
3. Build a chronological walk-forward dataset. Fit any calibrator/learner only on earlier training data; score later validation/test fixtures.
4. Run V1 and V2 on exactly the same eligible fixtures. Report the number of eligible, excluded, and paired fixtures and every exclusion reason.
5. Compare 1X2 accuracy, multiclass Brier score, log loss, calibration error, and confidence buckets. Also report per-league results only where sample sizes permit.
6. Define relative improvement as (V1 loss - V2 loss) / V1 loss * 100 for Brier/log loss (positive means V2 is better). For accuracy use V2 accuracy - V1 accuracy in percentage points; do not call this a relative percent improvement.
7. Include uncertainty intervals or a paired bootstrap when sample size permits. A tiny sample is descriptive only.
8. Keep the original weights and V1 forecast records unchanged. Do not promote V2 from a retrospective 30-day sample alone.

## Current evidence gate — 2026-12-07

The latest archived reports/prediction_performance/latest.json currently reports:
- 74 ledger records;
- 66 valid pre-kickoff records;
- 21 unique pre-match fixtures after deduplication;
- only 1 completed fixture with an independently verified score;
- 20 fixtures awaiting a valid score;
- no pre-kickoff team or player snapshots in that report.

The archived report is dated 2026-11-16 and is not a fresh live database export. It cannot establish coverage for the full 2026-11-07 to 2026-12-06 window. The existing learning dataset builder also correctly rejects older forecasts that lack supported immutable feature snapshots.

**Result:** the 30-day paired V1-versus-V2 comparison is currently blocked by missing historical prediction-time evidence and verified outcomes. Do not publish an accuracy or improvement percentage until a fresh, auditable export passes the eligibility checks. Match reports, final scores, closing odds, post-match xG, or current team ratings cannot be used to reconstruct missing pre-kickoff inputs.

## Acceptance criteria

- V1 regression tests prove its outputs remain unchanged on fixed fixtures.
- V2 is a separate module/version and cannot overwrite V1 records.
- Feature availability is independent of confirmed lineups; missing optional evidence is explicit.
- Market movement and xG features are used only when captured by the historical prediction cutoff.
- All features have provenance and freshness checks; no silent imputation.
- Tests cover leakage, missing/stale features, duplicate fixtures, timezone errors, lineup absence, late revisions, and unavailable market/xG data.
- The 30-day runner emits a blocked report with exclusion reasons when evidence is insufficient; it never fabricates a comparison.
- V2 remains shadow-only until a sufficiently large, paired, chronological holdout shows improvement in proper scoring rules and acceptable calibration.
