# Engine readiness bridge refresh — 4 December 2026

## Result

The app's read-only Engine bridge evidence has been refreshed against OpenFooty-Data-Engine main commit `1a1a11452e9ae9e319b1cb19e7aa65ad2ad0a00e`.

The compatibility filename `config/engine_readiness_snapshot_2026-12-01.json` is retained because the existing loader and tests reference it; its internal `snapshot_date` and `generated_at_utc` now identify the 4 December refresh. All 27 source artifacts are pinned by their current Engine Git blob SHAs. The vendored competition-season catalogue now matches the latest Engine catalogue byte-for-byte, and the 2 December prediction-foundation integrity baseline is included and exposed in the generated bridge report.

This is an evidence refresh, **not** a readiness promotion. The full model feature-readiness review remains dated 30 November and is explicitly identified as historical evidence; it has not been recalculated by this refresh.

## Current identity and competition scope

- Canonical teams: 156.
- Evidence-reviewed: 138; pending: 18.
- Approved OpenFootball source links: 138.
- Approved official profile source links: 138.
- Accepted official display aliases: 138.
- Total approved source links: 276 of 294 retained links.
- Confirmed official memberships: 156.
- Provider API crosswalk links approved: **0**.
- Association-scope values populated: 0.
- Official profile URLs discovered: 140; pages extracted: 122; 20 teams still lack a profile reference and one candidate remains unmatched or ambiguous.
- Competition-season rows: 8; prediction-ready rows: **0**.

Official sporting-club identity review is not provider API identity approval. No provider API link, app-team mapping or app-to-Engine competition-season mapping is approved by this refresh.

## 2 December prediction-foundation integrity baseline

- Overall status: **BLOCKED**.
- Cross-source fixture candidates: 380; exact-UTC candidate pairs: 329; kickoff conflicts: 51.
- Canonical fixture IDs assigned: **0**.
- All 380 candidate rows lack source-reported timezone metadata, even though their retained kickoff and retrieval timestamps are offset-aware and their raw record hashes validate.
- Competition-season rows: 8; prediction-ready: 0.
- Historical-form evidence was retrieved 24 November and its latest played match is dated 8 November; it is stale for current production use.
- Ten-match history was present for 540/540 evaluated team sides in that retained sample; same-venue ten-match history was present for 459/540. Incomplete venue history remains missing, not imputed.

The 329 exact-UTC matches are still candidates, not canonical fixture identities. The 51 kickoff conflicts remain blocked. No source is silently preferred.

## Layer evidence

### Layer 6 — standings and competition rules

- The 13 retained standings snapshots still have unresolved upstream publisher identity and official publisher as-of timestamps.
- Canonical rule eligibility remains 0/13.
- Competition-specific rule gaps and provider-equivalence questions remain unresolved.

### Layer 7 — match statistics

- The fail-closed metric comparison gate remains diagnostic only.
- No metric family is approved for model use.
- Eight comparison-record conflicts, thirteen scalar conflicts and 22 ambiguous raw-item links remain preserved.
- No automatic unit conversion, ambiguous-item selection or xG methodology inference is enabled.

### Layer 8 — player availability

- Existing evidence remains limited and does not establish multi-competition coverage or validated player-to-team impact.
- Missing news timestamps, null chance fields and unknown availability remain unknown.
- The 5% player-availability component remains inactive.

### Tactical analysis

- Historical tactical builders remain partial.
- Tactical compatibility remains inconclusive and unapproved for production use.

## Prediction gate and safeguards

The Engine decision remains:

`NOT_PREDICTION_READY; KEEP_WEIGHTED_SCORING_TRAINING_AND_PREDICTION_DISABLED`

The app-to-Engine competition-season crosswalk and app-team identity bridge remain empty. The v2 fixture picker remains read-only, and the standard prediction action stays disabled until the Engine supplies approved evidence for the unchanged seven-component model.

The original weights remain unchanged: recent form 20%, goals scored 10%, goals conceded 10%, home/away 10%, strength of schedule 15%, player availability 5%, and tactical analysis 30% (6%/7%/7%/10% subweights). The ten-match form window remains latest five 60%, preceding five 40%.

No provider request, natural collection, database write, canonical identity approval, fixture identity assignment, prediction, training run, ledger write or model-weight change was performed by this refresh.
