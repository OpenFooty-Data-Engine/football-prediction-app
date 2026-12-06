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

This consumer does not calculate scores, execute predictions, write a ledger,
or alter the existing prediction action gate. The contract's
`scoring_enabled` value is displayed as evidence metadata, not as permission
to execute a prediction. Existing fixture identity, schedule, freshness,
app-team bridge and prediction hard-stop gates remain independent.

## Rollout dependency

The Engine artifact is introduced by
[OpenFooty-Data-Engine PR #1187](https://github.com/OpenFooty-Data-Engine/OpenFooty-Data-Engine/pull/1187).
Until that Engine change is merged and deployed, older Engine artifacts may not
contain the optional file; the app continues to validate and display the
existing v2 response while reporting component evidence as unavailable.
