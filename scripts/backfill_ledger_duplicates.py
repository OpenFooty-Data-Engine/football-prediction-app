"""Mark earlier duplicate ledger forecasts as superseded without deleting rows."""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from prediction_storage import (
    load_prediction_ledger,
    plan_duplicate_supersessions,
    supersede_ledger_rows,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", default=os.environ.get("DATABASE_URL", ""))
    parser.add_argument("--csv", type=Path, help="Plan from an exported ledger CSV instead of the database.")
    parser.add_argument(
        "--stage",
        default="unspecified",
        help="Stage for CSV rows when the export has no stage column.",
    )
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.csv:
        with args.csv.open(newline="", encoding="utf-8") as handle:
            records = [
                {
                    "record_id": row.get("record_id"),
                    "fixture_id": row.get("fixture_id"),
                    "stage": row.get("stage") or args.stage,
                    "predicted_at": row.get("predicted_at"),
                    "kickoff_at": row.get("kickoff_at"),
                }
                for row in csv.DictReader(handle)
            ]
        plan = plan_duplicate_supersessions(records)
        print(json.dumps({"duplicates": plan, "count": len(plan)}, indent=2, sort_keys=True))
        return 0
    if not args.database_url:
        print(json.dumps({"status": "not_configured"}, indent=2, sort_keys=True))
        return 0
    records = load_prediction_ledger(args.database_url)
    plan = plan_duplicate_supersessions(records)
    result = {"duplicates": plan, "count": len(plan), "applied": False}
    if args.apply and plan:
        result["marked"] = supersede_ledger_rows(args.database_url, plan)
        result["applied"] = True
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
