# Probability mapping V2 and the 2024-25 backtest

> Historical record. The provider-snapshot commands in this note are retired
> and are not an operating procedure. Use `docs/PREDICTION_STAGE_RUNBOOK.md`.

This note records the 2024-25 data extension and the component-level mapping
experiment. Neither replaced the frozen mapping.

## Data extension

The ESPN snapshot now covers three seasons:

- 940 events, 909 completed matches, 39,996 statistic rows, 0 summary failures.
- The component-difference dataset grew from 391 to 670 rows: 2024-25 late
  rounds, all 2025-26 rounds and 2026-27 through 2026-12-13.
- The 2024-25 history fills the early 2025-26 rows, so their venue, recent-form
  and strength-of-schedule windows are no longer incomplete.

## Mappings compared

| Mapping | Training rows | Full Brier | Full log loss | 69-row validation Brier | 69-row validation log loss |
| --- | --- | --- | --- | --- | --- |
| frozen `pm:v1:afe4b3f41f1a` | 391 | 0.62581 | 1.03841 | 0.65630 | 1.08439 |
| v1 candidate `pm:v1:b640ae387e0e` | 603 | 0.62400 | 1.03547 | 0.66751 | 1.10099 |
| v2 component `pm:v2:cf636fa46acf` | 603 | 0.62185 | 1.03306 | 0.66486 | 1.09622 |
| v3 tactical `pm:v2:dcc9e8d93d23` | 603 | 0.62759 | 1.04195 | 0.66019 | 1.08898 |

The full 670-row sample favours v2 (48.51% accuracy vs 47.91% for the frozen
mapping). The common out-of-sample validation favours the frozen mapping
(46.38% accuracy vs 44.93%, Brier 0.65630 vs 0.66486, log loss 1.08439 vs
1.09622). The v3 tactical split improves on v2 out-of-sample (Brier 0.66019 vs
0.66486, log loss 1.08898 vs 1.09622) but still does not beat the frozen
mapping. The validation is the honest test, so the frozen mapping remains the
default.

The 69-row validation is the evaluation subset at and after
`2026-10-25T14:00:00Z`. The mappings' own training splits are 67 rows for the
two candidates and 39 rows for the frozen mapping; the 69-row subset is the
common comparison.

## Why the extension did not win

- The component signal is weak. The extra rows and the seven-term calibration
  do not improve out-of-sample discrimination.
- Tactical evidence is provisional for most rows and player availability is
  unknown, so the 30% and 5% components carry little information.
- The validation window is small (69 matches), so differences of one or two
  matches are within noise.

## V2 mapping

`data/probability-mapping-v2.json` is a candidate, not the default. It maps the
weighted component differences (`recent_form`, `goals_scored`,
`goals_conceded`, `home_away`, `strength_of_schedule`, `tactical`,
`player_availability`) to 1X2 through a multinomial logistic model. Missing
terms are zero; availability is not redistributed. The v1 mapping stays at
`data/probability-mapping-v1.json` and remains the default for the app and for
the target fixture's T-7, updated and final stages, so the stage comparison is
like-for-like.

## Reproduce

```bash
python scripts/build_espn_snapshot.py \
  --start-date 2024-08-01 --end-date 2026-12-31 \
  --target-date 2026-12-20 --target-event 401878739 \
  --output-dir /tmp/espn_snapshot_2024_25 --sleep-seconds 0.2 --max-summaries 1000

python scripts/build_component_difference_dataset.py \
  --snapshot /tmp/espn_snapshot_2024_25 \
  --output /tmp/espn_snapshot_2024_25/component-dataset.json \
  --mapping-output /tmp/espn_snapshot_2024_25/probability-mapping-v2.json \
  --mapping-schema v2

python scripts/evaluate_prediction_history.py \
  --dataset /tmp/espn_snapshot_2024_25/component-dataset.json \
  --mapping data/probability-mapping-v2.json \
  --output /tmp/espn_snapshot_2024_25/evaluation-v2.json
```

## Recommendation

Keep `data/probability-mapping-v1.json` (`pm:v1:afe4b3f41f1a`) as the default.
Revisit V2 with more seasons, stronger advanced features (xG, shot quality,
confirmed line-ups) and a larger validation window. Do not activate V2 until it
beats the frozen mapping out-of-sample.
