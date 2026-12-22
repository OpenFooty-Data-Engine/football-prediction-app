# A3.5d — OpenFooty v2 fixture picker consumer

> **Historical record.** This document predates the OpenFooty-only cutover and
> still refers to retired providers (`openfooty_client`). It is kept for the design
> rationale and audit trail, not as current guidance. Current architecture:
> `docs/OPENFOOTY_ONLY_DATA_ARCHITECTURE.md`; current contract:
> `docs/PREDICTION_LEDGER_CONTRACT.md` and `AGENTS.md`.

**Status:** historical design note. The legacy workflow client and picker described
here have been deleted; the current runtime is the Neon read-only picker.

The app now uses `openfooty_neon_reader` and `openfooty_neon_picker_ui` to read
`openfooty.v_prediction_*` views. It does not use an Engine workflow artifact,
`openfooty_client.py`, `openfooty_v2_catalogue.py` or a legacy provider picker.

The safety boundary is unchanged: the picker is read-only, missing or stale
evidence fails closed, and standard prediction remains disabled until the
approved model-component evidence exists. No model invocation, feature snapshot,
prediction record or ledger write occurs in the picker.
