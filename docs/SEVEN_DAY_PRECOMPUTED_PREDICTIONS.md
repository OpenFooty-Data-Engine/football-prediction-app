# Seven-day precomputed prediction batch

**Status:** batch contract and fail-closed orchestration core implemented; scheduled production execution and app display are separate integration steps.

## Approved competition scope

The fixed scope is Premier League, La Liga, Serie A, Bundesliga, Ligue 1, Championship, Eredivisie and MLS. Runtime configuration must supply one distinct canonical competition ID for each exact name. The code does not infer IDs from names, provider ordering, country, or season labels.

## Selection

The batch reads stored canonical fixtures only. A candidate must:
- belong to one of the eight explicitly mapped canonical competitions;
- have an approved canonical fixture identity;
- have confirmed schedule evidence and scheduled lifecycle;
- have distinct canonical home/away team IDs;
- have a timezone-aware kickoff strictly after batch time and no later than seven days after it;
- have a non-future source retrieval timestamp no older than 24 hours.

The selection helper never calls a provider or mutates fixture storage. Invalid or incomplete candidates are excluded with a reason.

## Prediction contract

The caller supplies a prediction callback. It must use the app's existing prediction engine and readiness gates, not a second model implementation. The callback must return:
- a readiness report explicitly allowing prediction and verifying the exact fixture;
- valid home/draw/away probabilities summing to 100%;
- a non-empty auditable feature snapshot.

The batch rejects any candidate that fails those checks. It does not impute missing features or adjust model weights.

## Cache boundary

Successful outputs use the separate `openfooty-precomputed-prediction-v1` cache contract and deterministic fixture/model cache key. They are marked:
- `cache_only=true`;
- `prediction_ledger_write=false`;
- `training_eligible=false`.

They must not be merged into the prediction ledger or learning/evaluation dataset until the fixture has been played and the existing result-verification workflow establishes the outcome. The cache must be stored separately from the prediction ledger.

## Remaining integration work

1. Resolve and verify the eight canonical competition IDs from the central repository.
2. Implement a read-only worker that loads stored fixtures and histories, constructs the same feature snapshot as the app, and calls the existing model/readiness path without provider calls.
3. Persist cache records in a dedicated table with idempotent upsert semantics and a batch audit report.
4. Schedule refreshes and display valid cache records on app open, with stale/missing cache states clearly labelled.
5. Add end-to-end tests proving the worker sends zero provider requests and never writes to the prediction ledger.

This first change intentionally does not activate a cron job or write production predictions before the existing model's complete data path has been safely reused.
