# OpenFooty v1 model evidence adapter

## Purpose

`openfooty_feature_adapter.py` maps a validated `openfooty-prediction-data-v1`
response into the existing model profile *shape*. It is a data-shape adapter,
not a feature scorer or prediction adapter.

## Mapping

- Fixture identity, competition/season IDs, UTC kickoff, lifecycle and fixture
  provenance are copied into `fixture_context`.
- Team IDs/names, recent-match order, UTC kickoff, venue, opponent identity,
  goals for/against, opponent strength, statistics and source provenance are
  copied into each model-shaped profile.
- Availability evidence is preserved separately as `availability_evidence`.
- The model's score fields remain explicitly null: home/away rating, player
  availability impact, playing style, defensive structure, attacking approach
  and tactical compatibility.

## Safety properties

- The response is validated with the existing app contract validator and exact
  expected request ID before mapping.
- Non-`DATA_AVAILABLE` responses produce no model profiles.
- Null opponent strength, missing statistics, unknown availability and absent
  model scores remain missing.
- Recent-match chronology and provenance arrays are preserved; no values are
  synthesized, reordered, normalized or scored.
- The adapter does not call the model, write a ledger, access a database, call a
  provider, or mutate the input response.
- `DATA_AVAILABLE` means the engine returned a response, not that the model is
  ready. The existing strict readiness gate remains mandatory.

## Activation status

This is the first deterministic mapping step for workplan item A1. It does not
enable the OpenFooty response in the standard prediction action. No model
weights, feature formulas, TVD, 10-match history requirement or latest-five
60% / previous-five 40% policy are changed. A later integration step must
demonstrate that all approved component scores can be supplied and that the
standard prediction action blocks every incomplete or stale response before
scoring or ledger writes.
