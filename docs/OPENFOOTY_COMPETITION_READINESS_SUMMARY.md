# OpenFooty competition readiness summary — app-side v1

## Purpose

The app derives a read-only competition/season summary from the validated OpenFooty fixture-selection catalogue v2. It groups exact `competition_id` + `season_id` pairs and reports candidate, selectable and blocked fixture counts, identity review, schedule confirmation, exact kickoff, provenance/freshness and blocker counts.

## Status semantics

- `not_ready`: the competition-season has candidates, but none is selection-ready.
- `partially_ready`: at least one fixture is selectable, but the v2 catalogue does not supply the app's approved seven-component score vector.
- `prediction_ready`: never emitted by this summary. The v2 fixture catalogue is not a model-feature response and cannot establish prediction readiness.

The report deliberately displays canonical competition IDs rather than guessing competition names from provider labels or ordering. A future mapping must come from an explicit, season-scoped canonical competition registry.

## Safety

- The input is validated against the pinned v2 catalogue schema and request correlation.
- This summary is read-only and does not call providers, modify engine/app databases, create canonical identities, approve fixture schedules, invoke the model or write the prediction ledger.
- A selectable fixture remains blocked from standard prediction until the approved model-component evidence is supplied and the existing strict readiness gate passes.
- No fallback to app-side providers is introduced by this summary.
