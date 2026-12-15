#!/usr/bin/env python3
"""Classify saved forecast errors against verified results (post-match only)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Mapping

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from prediction_error_taxonomy import TAXONOMY_VERSION, classify_stage_records
from prediction_stage_postgres import load_prediction_stages as load_postgres_stages
from prediction_stage_store import load_prediction_stages


def build_report(
    records: list[Mapping[str, Any]],
    results_by_fixture: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    classified = classify_stage_records(records, results_by_fixture)
    return {
        "taxonomy_version": TAXONOMY_VERSION,
        "stages": len(records),
        "classified": classified,
        "note": (
            "Post-hoc attribution only. Saved forecasts and mappings are never "
            "rewritten."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", default=None)
    parser.add_argument(
        "--database-url",
        default=None,
        help="Read from PostgreSQL instead of the SQLite store, e.g. \"$DATABASE_URL\".",
    )
    parser.add_argument(
        "--results",
        required=True,
        help="JSON object: fixture_id -> {home_goals, away_goals, post_match?}",
    )
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    if not args.store and not args.database_url:
        parser.error("one of --store or --database-url is required")

    records = (
        load_postgres_stages(args.database_url)
        if args.database_url
        else load_prediction_stages(args.store)
    )
    results = json.loads(Path(args.results).read_text(encoding="utf-8"))
    if not isinstance(results, Mapping):
        raise ValueError("results must be a JSON object keyed by fixture_id")
    text = json.dumps(build_report(records, results), indent=2, sort_keys=True)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
