#!/usr/bin/env python3
"""Consume one engine package and save one immutable prediction stage.

A blocked stage is reported and is not saved, so the previous forecast remains
the latest forecast. A final stage without confirmed XIs is therefore blocked
rather than labelled final.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from prediction_evidence_consumer import consume_prediction_evidence_package
from prediction_stage_store import save_prediction_stage, verify_stage_chain


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", required=True)
    parser.add_argument("--stage", required=True, choices=("early", "updated", "final"))
    parser.add_argument("--predicted-at", required=True)
    parser.add_argument("--store", default="/tmp/espn_snapshot/prediction-stages.sqlite3")
    parser.add_argument("--mapping", default=None)
    args = parser.parse_args()

    package = json.loads(Path(args.package).read_text(encoding="utf-8"))
    mapping = json.loads(Path(args.mapping).read_text(encoding="utf-8")) if args.mapping else None
    record = consume_prediction_evidence_package(
        package,
        stage=args.stage,
        predicted_at_utc=args.predicted_at,
        probability_mapping=mapping,
    )
    if record["status"] == "BLOCKED":
        print(json.dumps({
            "saved": False,
            "stage": args.stage,
            "status": record["status"],
            "flags": record["flags"],
            "blockers": record["blockers"],
            "message": "A blocked stage is not saved; the previous forecast remains the latest forecast.",
        }, indent=2, sort_keys=True))
        return 2
    save_prediction_stage(args.store, record)
    chain = verify_stage_chain(args.store, fixture_id=record["fixture_id"])
    print(json.dumps({
        "saved": True,
        "fixture_id": record["fixture_id"],
        "stage": record["stage"],
        "status": record["status"],
        "probabilities": record["probabilities"],
        "flags": record["flags"],
        "chain": chain,
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
