# Prediction stage and ledger contract

> **Historical record.** This document predates the OpenFooty-only cutover and
> still refers to retired providers (`sportmonks`). It is kept for the design
> rationale and audit trail, not as current guidance. Current architecture:
> `docs/OPENFOOTY_ONLY_DATA_ARCHITECTURE.md`; current contract:
> `docs/PREDICTION_LEDGER_CONTRACT.md` and `AGENTS.md`.

**Status:** Required contract for the app's forecast and evaluation records.

## Source of truth

- `prediction_stages` is the immutable forecast record. A row is unique by
  `(fixture_id, stage)`, where `fixture_id` is the canonical OpenFooty fixture
  UUID and `stage` is `early`, `updated` or `final`. New rows also carry
  competition, season and both team identities for display; ledger identity is
  still taken from the Neon fixture view.
- `prediction_ledger` is the evaluation record. It stores the forecast fields,
  the verified result fields and the stable `record_id` used by the ledger.
- The two records are not merged. `resolve_stage_to_ledger` joins them by the
  canonical fixture UUID plus the stage name.

A stage is never rewritten. A later forecast is a new stage row. A ledger row
is never used to replace a stage row. Every stage record also carries
`mapping_id`, `mapping_sha256`, `feature_schema_version` and a non-empty
`evidence_ids` array. A chain with mixed `mapping_id` values is refused unless
the comparison is explicitly labelled as cross-mapping.

## OpenFooty ledger rows

`prediction_evaluation.load_openfooty_ledger_rows` builds ledger rows from:

- `prediction_stages` in the app database (`DATABASE_URL`);
- `openfooty.v_prediction_results` and `openfooty.v_prediction_fixtures` in the
  read-only OpenFooty database (`OPENFOOTY_APP_READONLY_DATABASE_URL`).

The join is performed in Python on the canonical fixture UUID. The app does not
attempt a cross-database SQL join.

Each row carries:

| Field | Requirement |
| --- | --- |
| `fixture_provider` | `openfooty` |
| `fixture_id` | canonical fixture UUID |
| `stage` | `early`, `updated` or `final` |
| `predicted_at` | stage prediction timestamp, before kickoff |
| `model_home_win` / `model_draw` / `model_away_win` | stage probabilities as percentages |
| `actual_result_provider` | `openfooty` |
| `actual_result_fixture_id` | same canonical UUID |
| `actual_result_verification` | `exact_openfooty_fixture_team_competition_season_and_90_minute_score` |
| `actual_result_verified_at` | result `recorded_at`, aware UTC |
| `actual_result_recorded_at` | result `recorded_at`, aware UTC |
| `actual_result_evidence_id` | non-empty result evidence ID |
| `actual_result_competition_id` | matches `league_id` |
| `actual_result_season_id` | matches `season_id` |
| `actual_result_home_team_id` | matches `home_team_id` |
| `actual_result_away_team_id` | matches `away_team_id` |

The loader drops a row when the stage and fixture kickoff disagree, the result
evidence or timestamps are missing, the result is not UTC, the fixture identity
is incomplete, or the stage was predicted at or after kickoff. It never turns a
missing value into zero.

## Ledger uniqueness

One active ledger forecast is allowed per `(fixture_id, stage)`. A replacement
must set `supersedes_record_id` to the current record and use a later
`predicted_at`. A write at or after kickoff is rejected unless an approved
`post_kickoff_exception` is recorded. `scripts/backfill_ledger_duplicates.py`
plans the supersession markers; `--apply` writes them without deleting rows.
Evaluation deduplicates by `(fixture_id, stage)` and then by fixture, so three
stage records cannot inflate the sample.

## Verification

`prediction_evaluation._verified_actual_score` accepts an OpenFooty score only
when the exact verification string, canonical UUID, evidence ID, UTC
verification timestamp, UTC result timestamp and all four canonical identity
matches are present. A missing or mismatched field fails closed.

Historical `sportmonks` and free-fixture verification strings remain accepted so
retained ledger rows still score. Those strings are data-format compatibility,
not provider clients.

## Calibration and error attribution

The evaluation report never presents accuracy, Brier or log loss as a model
claim while the verified sample is below 30 fixtures. Per-competition metrics
carry `sample_status` and null metrics below the same threshold. Error
attribution is post-hoc and cites the saved flag or blocker behind each
category; it is not a causality claim.

## Prediction Lab

`pages/2_Prediction_Lab.py` resolves all sources server-side:

- mapping: `data/probability-mapping-v1.json`;
- SQLite fallback: `data/prediction-stages.sqlite3`;
- optional dynamic state: `data/dynamic-team-strength.json`.

`prediction_lab_data.resolve_data_path` rejects any path outside `data/`. The
Performance tab reads `ledger_evaluation(DATABASE_URL)`; the Data health tab
reports stage counts, ledger counts, verified fixture counts, mapping version
and hash, latest stage and chain status. Without `DATABASE_URL`, the page says
that the database is not configured and does not read a provider snapshot.

The Neon browser uses `openfooty_neon_cache` with a 60-second per-session TTL.
Cache keys contain a SHA-256 database fingerprint, not the connection string.
`openfooty_contract_drift` checks the expected `openfooty.v_prediction_*`
columns and types; the Data page and deployment smoke check surface its
`pass`/`warn`/`fail` status.
