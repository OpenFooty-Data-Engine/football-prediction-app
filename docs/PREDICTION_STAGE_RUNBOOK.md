# Prediction stage runbook

> **Historical record.** This document predates the OpenFooty-only cutover and
> still refers to retired providers (`sportmonks`). It is kept for the design
> rationale and audit trail, not as current guidance. Current architecture:
> `docs/OPENFOOTY_ONLY_DATA_ARCHITECTURE.md`; current contract:
> `docs/PREDICTION_LEDGER_CONTRACT.md` and `AGENTS.md`.

The app stores two separate records:

- `prediction_stages`: the immutable forecast record, keyed by canonical
  fixture UUID and stage (`early`, `updated`, `final`).
- `prediction_ledger`: the evaluation record, built from the forecast plus a
  verified result.

The contract is in `docs/PREDICTION_LEDGER_CONTRACT.md`. The app does not build
a provider snapshot and does not accept free-text evidence paths.

## Persistent paths

- Stage store (local fallback): `data/prediction-stages.sqlite3` (gitignored).
- Default mapping: `data/probability-mapping-v1.json` (`pm:v1:afe4b3f41f1a`).
- Candidate mappings, not activated: `data/probability-mapping-v2.json`,
  `data/probability-mapping-v2-tactical.json`.
- Optional dynamic state: `data/dynamic-team-strength.json` (inactive).

Keep app-owned artifacts under `data/`. The Prediction Lab rejects any path
outside that directory.

## Save a stage

The engine owns evidence collection and builds the package. The app consumes
that package and writes one immutable stage:

```bash
NOW=$(date -u +%Y-%m-%dT%H:%M:%SZ)
python scripts/run_prediction_stage.py \
  --package <evidence-package.json> \
  --stage <early|updated|final> \
  --predicted-at "$NOW" \
  --database-url "$DATABASE_URL" \
  --mapping data/probability-mapping-v1.json
```

`--database-url` writes to PostgreSQL and is the production path. For offline
work, replace it with:

```bash
--store data/prediction-stages.sqlite3
```

Both stores enforce the same rules: one row per fixture and stage, idempotent
re-saves, lifecycle order, and no rewrites. A blocked stage is reported and not
saved, so the previous forecast remains the latest forecast.

The final stage still requires eleven confirmed starters for both teams. A
blocked final stage is not labelled final.

## Read the Lab

`pages/2_Prediction_Lab.py` reads PostgreSQL whenever `DATABASE_URL` is present
in Streamlit Secrets. Without it, the page says the database is not configured
and uses the local SQLite fallback for forecast history. Ledger evaluation is
unavailable until `DATABASE_URL` is configured.

The sidebar only displays the resolved sources. It has no path inputs.

## Evaluate results

`prediction_evaluation.load_openfooty_ledger_rows` joins app stages to
`openfooty.v_prediction_results` on the canonical fixture UUID. It requires:

- `DATABASE_URL` for `prediction_stages`;
- `OPENFOOTY_APP_READONLY_DATABASE_URL` for the read-only result view.

```python
from prediction_evaluation import evaluate_prediction_ledger, load_openfooty_ledger_rows

rows = load_openfooty_ledger_rows(database_url)
report = evaluate_prediction_ledger(rows)
```

The loader drops rows with missing evidence, missing or non-UTC timestamps, a
kickoff mismatch, incomplete canonical identity, or a forecast made at or after
kickoff. It never converts a missing result into zero.

Historical `sportmonks` and free-fixture verification strings remain accepted so
retained ledger rows still score. They are data-format compatibility, not
clients.

## Post-match

1. Confirm the result is present in `openfooty.v_prediction_results` with an
   evidence ID and UTC `recorded_at`.
2. Run `load_openfooty_ledger_rows` and `evaluate_prediction_ledger`.
3. Check the Prediction Lab Performance and Data health tabs.
4. Do not edit a saved stage. A later forecast is a new stage row.
