# Standard prediction action gate

> **Historical record.** This document predates the OpenFooty-only cutover and
> still refers to retired providers (`sportmonks`). It is kept for the design
> rationale and audit trail, not as current guidance. Current architecture:
> `docs/OPENFOOTY_ONLY_DATA_ARCHITECTURE.md`; current contract:
> `docs/PREDICTION_LEDGER_CONTRACT.md` and `AGENTS.md`.

**Status:** strict, fail-closed action gate; offline validation only.

## Conditions required before model invocation

1. An explicitly selected fixture ID must be present and match the fixture record retained for prediction.
2. The fixture identity must be verified for the selected home/away orientation and exact season.
3. The fixture must be scheduled and have a future kickoff with an explicit timezone or an unambiguous Unix timestamp.
4. The fixture-detail retrieval timestamp must be explicit, not future-dated, and less than 24 hours old.
5. The selected provider's kickoff must agree with the verified fixture. For non-Sportmonks providers, the existing cross-provider diagnostic must confirm canonical team/season identity and kickoff within five minutes.
6. Both teams' core history must pass input-quality validation and have verified history-collection freshness.
7. All seven model components and all four tactical subcomponents must pass the existing component-readiness gate.
8. The pinned engine snapshot must have a global `PREDICTION_READY` decision, the exact app-to-engine canonical competition-season crosswalk must be approved, and the target engine catalogue row must itself be prediction-ready. Provider-native IDs, names and season labels are never join keys.

The gate is provider-neutral at the action boundary but also enforces the shared engine contract. The current engine snapshot has no global prediction-ready decision, the eight engine catalogue rows are not prediction-ready, and the app crosswalk has zero approved mappings; consequently all standard predictions remain blocked until those independent gates are satisfied. It does not change the current five-match minimum or ten-match preferred history target, the agreed component weights, TVD calculations, recency policy, or any model inputs.

## Fail-closed behaviour

A missing fixture selection, ID mismatch, stale or unknown source timestamp, naive/invalid timestamp, past kickoff, conflicting cross-provider fixture, incomplete history provenance, or missing model component blocks the action. The gate runs before `predict_match` and before any prediction-ledger merge/persistence. A blocked gate reports:

- `model_invoked: false`
- `ledger_write_performed: false`
- `missing_data_imputed: false`
- `weights_redistributed: false`

The gate does not collect data, query a provider, repair evidence, or write to a database. The app records the fixture-detail fetch timestamp only after a successful detail response; a failed/missing detail response leaves freshness unknown and therefore blocks prediction.

## Provider-specific handling

- **Sportmonks:** the selected provider fixture ID must match the exact verified fixture ID.
- **Other providers:** the selected provider fixture must match the explicit selection, while the existing Sportmonks corroboration must confirm the same canonical team/season and kickoff within five minutes. The selected provider's fixture ID remains the ledger identity; the corroborating Sportmonks ID is not substituted.

OpenFooty v2 has its own contract gate. It remains blocked until the Engine supplies a fixture-bound model-component evidence artefact with scoring enabled, no blockers and every fixed component approved, and until the Engine's own model readiness and prediction-action approval are satisfied. This generic action gate does not override that separate blocker. See `docs/AUDIT_2026-12-25_PREDICTION_PIPELINE.md`.
