# Score-to-probability mapping v1

The app owns probabilities. The engine supplies evidence and never calculates a
forecast. This document describes the app layer that turns the model's
home-minus-away component difference into genuine 1X2 probabilities.

## Why a separate mapping is required

A weighted component difference is a score, not a probability. Presenting
`difference = 18.4` as a 62% home chance would invent a calibration that has
never been measured. The mapping is fitted on historical `(difference, outcome)`
rows and frozen to a versioned document. When no fitted mapping is supplied, the
app records `SCORES_ONLY` and emits no probabilities.

## Model

The mapping is a multinomial logistic calibration over the home, draw and away
classes:

```
z = clip(component_difference / 100, -1.2, 1.2)
logit_k = bias_k + z_k * z + z_squared_k * z * z
P(k) = softmax(logit_k)
```

The quadratic term lets the draw probability peak near a level score instead of
falling monotonically. Coefficients are fitted by full-batch gradient descent
with L2 regularisation. The fit is deterministic for a given input.

## Training rules

- Rows contain `difference`, `outcome` in `home|draw|away`, and optionally
  `kickoff_at`.
- When every row has `kickoff_at`, rows are sorted before splitting. Otherwise
  the supplied order is treated as chronological and recorded as
  `caller_order`.
- The split is chronological: the first 80% trains and the later 20% validates.
  Future matches are never mixed into the training partition.
- The default sample gate is 380 rows, one full 20-team season. A fit below the
  gate raises `InsufficientTrainingData`; it never returns a partial mapping.
- Validation metrics are multiclass Brier score, log loss, accuracy and
  top-outcome calibration error.

## Frozen document

The fit returns a JSON document matching
[`contracts/probability-mapping.v1.schema.json`](../contracts/probability-mapping.v1.schema.json).
It contains the coefficients, the feature specification, the training metadata,
the split metrics and two content identifiers:

- `mapping_sha256`: SHA-256 of the canonical document without the hash and
  version fields.
- `mapping_version`: `pm:v1:<first 12 hex characters of the hash>`.

`validate_probability_mapping` recomputes the hash, so an edited coefficient is
rejected. `save_probability_mapping` writes atomically; `load_probability_mapping`
validates on read.

## Usage

Fit from a JSON array, a `{ "rows": [...] }` document, or JSONL:

```bash
python probability_mapping.py fit \
  --input historical_rows.jsonl \
  --output config/probability_mapping.v1.json
```

Apply and validate:

```bash
python probability_mapping.py predict --mapping config/probability_mapping.v1.json --difference 18.4
python probability_mapping.py validate --mapping config/probability_mapping.v1.json
```

In code:

```python
from probability_mapping import build_probability_mapper, load_probability_mapping
from prediction_evidence_consumer import consume_prediction_evidence_package

mapping = load_probability_mapping("config/probability_mapping.v1.json")
record = consume_prediction_evidence_package(
    package,
    stage="early",
    predicted_at_utc="2026-12-13T12:00:00Z",
    probability_mapping=mapping,
)
```

The consumer records `mapping_version` on the immutable forecast record and
validates that the three probabilities sum to one.

## Non-negotiable rules

- No random train/test split and no leakage of later matches into training.
- No imputation of missing rows or outcomes.
- No redistribution of the component weights inside the mapping.
- A league-rate baseline is never labelled a V1 or V2 prediction.
- A mapping is optional. Without one, the app stays in `SCORES_ONLY`.

## Current status

No production mapping is shipped in this repository. The available historical
records are not yet a sufficient, independently verified sample, so the app
correctly remains `SCORES_ONLY` until a mapping is fitted from at least one
season of verified rows. The fitter and the consumer integration are ready for
that dataset.
