#!/usr/bin/env python3
"""Score the frozen mapping against a retained component-difference dataset."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from prediction_history_evaluation import evaluate_dataset
from probability_mapping import load_probability_mapping


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--mapping", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    rows = json.loads(Path(args.dataset).read_text(encoding="utf-8"))
    mapping = load_probability_mapping(args.mapping)
    evaluation = evaluate_dataset(rows, mapping)
    Path(args.output).write_text(json.dumps(evaluation, indent=2), encoding="utf-8")
    summary = {
        key: evaluation.get(key)
        for key in ("model", "eligibility_audit", "top_outcome_calibration")
    }
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
