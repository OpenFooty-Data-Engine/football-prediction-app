# OpenFooty standard prediction action gate

## Scope

The standard prediction action now checks the selected fixture provider before
calling `predict_match`. For fixtures explicitly identified as
`source_provider=openfooty`, the action requires a correlated OpenFooty stored
data response and an exact selected-fixture ID match.

## Required checks

- A stored-data response and preflight request ID must exist.
- Preflight status must be recognized; it must report no data returned, no
  prediction readiness assertion, and zero provider requests.
- The matching GitHub Actions workflow run must have succeeded.
- The response must pass the v1 contract and strict fixture/history/availability
  freshness and provenance assessment.
- The response fixture ID must exactly match the selected prediction fixture ID.

## Current block

Even when the response envelope and observation-readiness checks pass, the
standard action remains blocked because OpenFooty v1 supplies observations,
not the seven approved model component scores and four tactical subcomponent
scores used by the existing model. No score derivation, imputation, weight
redistribution or fallback to another provider is permitted by this gate.

The block occurs before `predict_match`, feature snapshot creation and ledger
writes. The existing strict app-side component gate remains in force for all
other fixture providers. This is not a production cutover or a change to model
weights, formulas, TVD, or the latest-five 60% / previous-five 40% policy.
