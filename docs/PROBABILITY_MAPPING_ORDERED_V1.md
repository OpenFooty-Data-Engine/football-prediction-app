# Ordered probability mapping (one file per stage)

This document defines the M4 calibration layer. It replaces the single
all-purpose mapping with one frozen ordered-logistic mapping per forecast
stage, so a T-7 forecast and a final forecast are never scored by the same
frozen numbers.

## The model

The home-minus-away component difference `d` is scaled by 100 (`z = d / 100`).
The mapping is an ordered logistic:

    P(away) = s(c1 - beta * z)
    P(draw) = s(c2 - beta * z) - s(c1 - beta * z)
    P(home) = 1 - s(c2 - beta * z)

with `s` the logistic function and `c1 < c2`. `beta`, `c1` and `c2` are fitted
by maximum likelihood on chronological `(difference, outcome)` rows.

## Stage files

| Stage | File | Lead |
|-------|------|------|
| early | `mapping_h7.json` | 168 h (T-7) |
| updated | `mapping_h2.json` | 48 h (T-2) |
| final | `mapping_h0.json` | 1 h (team sheets) |

A file is frozen: `save_ordered_mapping` refuses to overwrite an existing
mapping, and the mapping carries a SHA-256 over its body. `stage_mapping_fitted`
returns true only when the running stage's file hash and configuration both
match the running code.

## Acceptance pass marks

A mapping is accepted only when every check holds:

- `beta > 0`;
- Brier score beats the training base rates;
- log loss is lower than the base rates;
- the 95% bootstrap interval for the Brier difference is wholly below zero;
- there is no systematic calibration band pattern (three or more bands shifted
  the same way, or one band off by more than twice the tolerance);
- no league with at least 50 rows is markedly worse than its own base rates.

The bookmaker Brier gap is recorded when the rows carry
`bookmaker_probabilities`.

## Leakage guard

`validate_temporal_integrity` rejects any row whose `predicted_at` is not
strictly before its `kickoff_at`. The leakage swap test (`tests/test_probability_mapping_ordered.py`)
moves a later observation into an earlier row and proves the fit refuses it. No
mapping is accepted from hindsight-scored data.

## Dataset

`scripts/build_component_difference_dataset.py --mapping-schema ordered --stage h7`
emits `(difference, outcome, kickoff_at, stage)` rows reconstructed from
pre-cutoff information only and writes the frozen stage file under
`--mapping-dir`. Rule-based tactics (M5) replace the profile tactics so backtests
are not scored with hindsight; until M5 lands, `--tactics-source rule` fails
closed.
