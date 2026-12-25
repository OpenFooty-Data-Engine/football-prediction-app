# OpenFooty model component evidence v1 consumer

## Scope

The app pins the Engine's `openfooty-model-component-evidence-v1` schema,
reads the optional `model_component_evidence_v1.json` file from the existing
request artifact, and binds it to the same validated v2 fixture response.

The consumer verifies the schema, canonical fixture ID, both canonical team
IDs, competition, season, exact UTC kickoff, all ten component names and the
original fixed weights. Invalid or mismatched artifacts fail closed.

## Display and policy

The read-only fixture panel displays each component's weight, evidence status,
score (only when present under the contract), evidence-reference count and
blockers. Missing artifacts are shown as unavailable/unknown; they are not
treated as zero or inferred from unrelated feature bundles.

This consumer does not calculate scores, execute predictions or write a ledger.
The standard-prediction gate reads the same artefact: when the Engine marks it
`scoring_enabled: true`, lists no blockers and every component is approved with a
score, unit, algorithm version and evidence references, the gate clears its score
block. Anything short of that keeps the action blocked with a specific reason, and
the Engine's own `model_readiness` and `prediction_action_ready` must still pass.
Fixture identity, schedule, freshness, app-team bridge and prediction hard-stop
gates remain independent, and the app never derives a score from raw observations.

## Rollout dependency

The Engine artifact is introduced by
[OpenFooty-Data-Engine PR #1187](https://github.com/OpenFooty-Data-Engine/OpenFooty-Data-Engine/pull/1187).
Until that Engine change is merged and deployed, older Engine artifacts may not
contain the optional file; the app continues to validate and display the
existing v2 response while reporting component evidence as unavailable.
