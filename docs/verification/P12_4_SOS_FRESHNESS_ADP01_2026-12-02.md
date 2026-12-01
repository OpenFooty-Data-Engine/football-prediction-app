# P12.4 — SoS freshness gate (ADP-01)

## Policy source
The app's existing `OPENFOOTY_ENGINE_APP_ADAPTER_POLICY.md` defines ADP-01: every source fixture and schedule-evidence observation relied on for readiness has a maximum age of **24 hours**. Missing/future timestamps and ages above 24 hours block readiness. No source-specific exception is approved.

## Implementation
`openfooty_sos_freshness.py` recomputes age at the app snapshot's captured/evaluation time from retained UTC retrieval timestamps. It checks:
- selected fixture source provenance;
- selected fixture schedule-evidence retrieval time;
- SoS target fixture source retrieval time;
- every home and away historical provenance record;
- every nested opponent-strength provenance record.

Precomputed freshness flags are not trusted in place of the actual timestamps. Missing/invalid timestamps yield `unknown`; future timestamps yield `future_timestamp`; any observation older than 24 hours yields `stale`. The validator never imputes timestamps or changes the 24-hour policy.

## Current evidence impact
The retained 11footy snapshot was retrieved 24 November 2026. As of 2 December it is older than the ADP-01 24-hour limit. It therefore remains ineligible for current SoS readiness even where the identity relationship is later approved. No collection is initiated to refresh it.

## Safety
The freshness validator is read-only and never activates a feature. Even a fresh and approved identity binding remains `feature_eligible=false` until the other scope, ten-match completeness, bundle and model readiness gates pass. No model weights, TVD or recency policy are changed.
