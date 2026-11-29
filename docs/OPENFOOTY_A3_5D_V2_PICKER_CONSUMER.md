# A3.5d — OpenFooty v2 fixture picker consumer

**Status:** v2 catalogue consumer and read-only picker implemented; standard prediction cutover remains disabled.

## What changed

- The app pins the exact engine `fixture-selection-catalogue.v2.schema.json`.
- `openfooty_v2_catalogue.py` validates schema, request correlation, result counts, response status semantics and each row's readiness evidence.
- `openfooty_client.py` now requires both v1 and v2 catalogue artifacts and both v1 and v2 fixture-response artifacts. V2 is the primary `data_response`; v1 remains available separately as `data_response_v1`.
- The Streamlit OpenFooty picker displays v2 candidate rows and only offers a select control for rows with `selection_ready=true`.
- Selected fixtures are re-requested through the engine v2 response producer. The app then runs the reviewed engine-to-app team identity bridge and the existing v2 prediction hard-stop gate.

## Picker behavior

A candidate that is not selection-ready remains visible with its blockers but cannot be selected. The picker does not convert v1 candidate rows into authoritative selections. It does not substitute a Sportmonks or API-Football fixture if OpenFooty has no ready fixture.

If the selected fixture's app team bridge cannot resolve both sides, the result remains blocked. Even after both app team mappings resolve, standard prediction stays disabled until the approved model-component evidence exists. No model invocation, feature snapshot, prediction record or ledger write occurs in this panel.

## Current evidence state

The engine v2 catalogue is expected to report candidates with zero selectable fixtures while reviewed fixture identity and schedule registries remain absent. The app's app-team bridge registry is also intentionally empty. Thus the current production outcome is a visible blocked state, not a guessed or provider-backed fallback.

## Boundary

A dedicated **Use OpenFooty v2 as the main fixture source for this session** switch now activates this picker as the app's main fixture-selection mode. When enabled, the app stops before the legacy provider-specific picker, all provider collection, model execution and ledger handling. This prevents implicit fallback. The mode is a read-only picker, not a prediction cutover: standard prediction remains disabled. A later prediction cutover requires actual reviewed engine fixture/schedule evidence, reviewed app team mappings, canonical team history profiles, and independently supplied approved model-component evidence.
