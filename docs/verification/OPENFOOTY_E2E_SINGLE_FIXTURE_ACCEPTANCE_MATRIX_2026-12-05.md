# OpenFooty E2E Single Fixture Acceptance Matrix (2026-12-05)

## Current Application State
- OpenFooty v2 picker is rendered, and the application halts execution before reaching legacy prediction/ledger paths.
- App identity bridge mappings array is empty.
- Engine model evidence producer emits null scores and `scoring_enabled=false`; active readiness gates block prediction or ledger writes.
- No E2E pass achieved.

## Candidate Fixture Evidence Comparison

### Everton–Fulham (GOAL API)
- Fixture ID: `cmu74jmj3p3u8qu07wiaw9f4i`
- Kickoff: `2026-12-06T14:00:00Z` (UTC)
- Status: `team_source_links/canonical fixture approval` is absent.
- Status: History/stat endpoints were not probed.

### Millwall–Sheffield United (OpenFootball)
- Fixture Key: `openfootball:fixture:071b0b4702a2656a88f0`
- Status: `timezone/source_record_id` are absent.
- Status: History count is 8/6 from artifact `openfooty-csv-47603544671`.

## Verification Summary
- All milestones remain separate; no single milestone indicates E2E pass.
- Implementation Code Citation: `football-prediction-app/app.py:4559` (Standard predictions require all seven agreed top-level components and all four tactical subcomponents for both teams. Missing required evidence blocks the standard prediction; weights are never redistributed and missing data is never imputed.)
- Test Code Citation: `football-prediction-app/test_engine_readiness_bridge.py:308` (Asserts `MISSING_APP_CANONICAL_IDENTITY` when season ID is None, confirming identity gate functionality.)
