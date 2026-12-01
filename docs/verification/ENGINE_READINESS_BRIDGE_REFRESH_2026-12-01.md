# Engine readiness bridge refresh — 1 December 2026

## Result

The app's read-only engine bridge now pins OpenFooty-Data-Engine main commit `0397bedeea87e8aceb25d7237c9069cc5b14d769` and 26 source artifacts. The vendored competition-season catalogue is the engine's `2026-12-01` catalogue, verified by its Git blob SHA in the snapshot.

This is an evidence synchronization, not a prediction-readiness promotion.

## Current identity and competition scope

- Canonical sporting-club identities: 156.
- Evidence-reviewed: 97.
- Pending identity review: 59.
- OpenFootball source links approved: 97.
- Official club profile source links approved: 97.
- Official display aliases accepted: 97.
- Confirmed official competition memberships: 156.
- Provider API crosswalk links approved: **0**.
- Association-scope values populated: 0.
- Legal-entity identities created: 0.
- Competition-season rows in the engine catalogue: 8.
- Prediction-ready competition-season rows: **0**.

The current identity progress report and both 2026/27 club-profile review batches are pinned separately from the last full model-readiness report.

## Layer evidence refresh

### Layer 6 — standings and competition rules

- The 13 retained standings snapshots still have unresolved upstream publisher identity and official publisher as-of timestamps.
- Canonical rule eligibility remains 0/13.
- The separate RFEF Primera 2026/27 rule extract is partial; the two-club head-to-head completion condition and fair-play numeric direction remain unresolved.
- DataSportsAPI position semantics are documented, but provider position/tie-break fields are not treated as official rule proof.
- The current Premier League Handbook was located, but its PDF content was not retrieved; current-season clauses remain unverified.

### Layer 7 — match statistics

- A fail-closed metric comparison gate is pinned. It checks unit, period, competition/group, home/away side, denominator, value type and rounding.
- The gate is diagnostic only: zero metric families have approved semantic equivalence or model eligibility.
- Eight comparison-record conflicts, thirteen scalar conflicts and 22 ambiguous raw-item links remain preserved.
- No automatic unit conversion, ambiguous-item selection or xG methodology inference is enabled.

### Layer 8 — player availability

The existing evidence remains limited to five Premier League availability snapshots. It does not establish multi-competition coverage or validated player-to-team impact.

## Prediction gate

The engine decision remains:

`NOT_PREDICTION_READY; KEEP_WEIGHTED_SCORING_TRAINING_AND_PREDICTION_DISABLED`

The app-to-engine competition-season crosswalk remains empty, and every review-queue candidate remains unapproved. The bridge does not create mappings, enable model features, run predictions or alter model weights.

## Snapshot basis and safeguards

The full feature-readiness review remains the 30 November 2026 report. This 1 December refresh synchronizes current identity progress, the current competition-season catalogue, and supplemental Layer 6/7 evidence; it does not claim a new full model evaluation.

No provider API, fixture or statistics collection was performed. No fixture, prediction, ledger, training or model-weight records were changed. The bridge remains read-only. Snapshot-only bridge refreshes do not trigger the live provider audit; that workflow remains manually dispatchable and auto-runs only for crosswalk or live-audit changes.

## Offline report automation

The separate `.github/workflows/engine-readiness-bridge.yml` workflow runs the local bridge only and archives its JSON/Markdown output to the `diagnostics-reports` branch. It has no provider/database credentials and does not invoke fixture collection or the live provider audit. It can be run manually or when the pinned snapshot, catalogue, app crosswalk/pin, app readiness report or bridge code changes. The live provider audit remains a separate workflow.
