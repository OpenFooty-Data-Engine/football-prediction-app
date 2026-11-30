# OpenFooty engine-to-app fixture contract boundary

## Verified producer and consumer contracts

The engine's offline review workflow emits
`openfooty-fixture-candidate-review-packet-v1`. Its purpose is human review of
retained evidence. It contains `items`, source-native fixture/team IDs,
official cross-check references, pending identity review, unreviewed schedule
lifecycle, blockers and offline guardrails.

The app's picker accepts a different contract:
`openfooty-fixture-selection-catalogue-v2`. It requires a correlated
`request_id`, a `fixtures` array, canonical identity namespace, schedule and
kickoff evidence, provenance, freshness, and readiness diagnostics.

These contracts are **not wire-compatible**. The review packet is not a
selection catalogue and must not be passed directly to the app picker. This
change intentionally adds no implicit adapter and does not convert official
historical corroboration into canonical identity approval or current schedule
confirmation.

## Regression witness

`tests/fixtures/openfooty_candidate_review_packet_v1_witness.json` preserves
one exact item from the 30-item engine artifact, together with the packet's
actual version, source artifact SHA-256, run/artifact references, summary and
guardrails. The source was workflow run `46323288484`, artifact
`15335230775`; the packet refers to retained OpenFootball artifact
`15293800014` with SHA-256
`06074761efd9c22bd2f5d5779460e55372bdc41d21966b2983daa51d3a9938f0`.

The offline tests verify that:
- the producer contract version and packet structure remain distinct from the
  app's v2 selection-catalogue envelope;
- the retained candidate still has null canonical IDs, pending identity review,
  unknown/unconfirmed schedule lifecycle, blockers and `selection_ready=false`;
- the app's v2 validator rejects the producer packet when supplied directly;
- the source packet's zero-write, zero-approval, offline-only guardrails and
  30-candidate summary remain intact.

The witness is deliberately one real item, not a replacement for the complete
30-item artifact. The test does not call providers, collect data, infer team
identity, create canonical mappings, approve schedules, modify production
state, predict, write the ledger, impute missing data, or change model weights.

## Integration decision

The current state is a verified **contract boundary**, not a completed
producer-to-consumer adapter. A future adapter requires an explicitly agreed
mapping and policy for request correlation, freshness limits, current schedule
reconfirmation and the lifecycle evidence needed by the app. Until those
requirements are implemented and tested, review candidates remain
unselectable.
