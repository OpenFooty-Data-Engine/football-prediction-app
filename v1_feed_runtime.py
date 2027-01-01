"""V1 evaluation feed runtime (operations entry point).

Wires the immutable association producer (``prediction_result_producer``) and
the app-to-engine adapter (``prediction_feed_adapter``) onto a prediction store
that is either a PostgreSQL database URL (production) or a SQLite file path
(dev/lab).

Commands:
    produce  Load genuine stored stages + settled results, elect and persist
             append-only result associations (and an evaluation snapshot).
    feed     Build the engine evaluator's JSON inputs (predictions and baseline
             results) from the stored immutable associations.

This is the runtime layer only; it never fabricates predictions, never rewrites
history, and never writes to a database except the append-only association and
snapshot tables.
"""
from __future__ import annotations

import argparse
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from prediction_feed_adapter import (
    ENGINE_MODEL_VERSION,
    build_feed_input,
    map_baseline_result,
)
from prediction_result_producer import (
    ensure_schema,
    load_result_associations,
    produce_result_associations,
    verify_persisted_associations,
)
from prediction_stage_postgres import load_prediction_stages as load_postgres_stages
from prediction_stage_store import load_prediction_stages as load_sqlite_stages


def _is_postgres(database: str) -> bool:
    return "://" in database


def _load(database: str) -> list[dict[str, Any]]:
    if _is_postgres(database):
        return load_postgres_stages(database)
    return load_sqlite_stages(Path(database))


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _fixtures_from_results(results: Mapping[str, Any], stages: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        stage["fixture_id"]: {"kickoff_utc": stage.get("kickoff_at_utc")}
        for stage in stages
        if stage.get("fixture_id")
    }


def _produce(args) -> int:
    stages = _load(args.database)
    results_file = Path(args.results)
    fixtures_file = Path(args.fixtures) if args.fixtures else None
    results = _read_json(results_file)
    fixtures = _read_json(fixtures_file) if fixtures_file else _fixtures_from_results(results, stages)
    corrections = _read_json(Path(args.corrected_results)) if args.corrected_results else []

    if not args.no_migrations:
        ensure_schema(args.database)
    summary = produce_result_associations(
        args.database, stages, fixtures, results, corrections=corrections
    )
    verify = verify_persisted_associations(args.database, summary["associations"])
    print(json.dumps({
        "command": "produce",
        "stages_loaded": len(stages),
        "result_fixtures": len(results),
        "associations_elected": len(summary["associations"]),
        "exclusions": summary["exclusions"],
        "rows_written": summary["written"],
        "corrections_applied": summary["corrections_applied"],
        "immutability_matches": verify["matches"],
        "stored_rows": verify["stored_rows"],
    }, indent=2, sort_keys=True, default=str))
    return 0


def _feed(args) -> int:
    stages = _load(args.database)
    associations = load_result_associations(args.database)
    stages_by_key = {
        (stage["fixture_id"], stage["stage"]): stage
        for stage in stages
        if stage.get("fixture_id") and stage.get("stage")
    }
    feed = build_feed_input(
        associations,
        stages_by_key,
        evaluation_start_utc=args.evaluation_start,
        evaluation_end_utc=args.evaluation_end,
        as_of_utc=args.evaluation_as_of,
    )
    baseline_results: list[dict[str, Any]] = []
    if args.baseline_results:
        baseline_results = [
            map_baseline_result(
                result,
                evaluation_start_utc=args.evaluation_start,
            )
            for result in _read_json(Path(args.baseline_results))
        ]

    out = Path(args.output_dir)
    _write_json(out / "predictions.json", feed["predictions"])
    _write_json(out / "baseline_results.json", baseline_results)
    _write_json(out / "feed_exclusions.json", feed["exclusions"])
    _write_json(out / "feed_manifest.json", {
        "evaluation_start_utc": args.evaluation_start,
        "evaluation_end_utc": args.evaluation_end,
        "evaluation_as_of_utc": args.evaluation_as_of,
        "engine_model_version": ENGINE_MODEL_VERSION,
        "prediction_count": len(feed["predictions"]),
        "baseline_count": len(baseline_results),
        "exclusions": feed["exclusions"],
    })
    print(json.dumps({
        "command": "feed",
        "prediction_count": len(feed["predictions"]),
        "baseline_count": len(baseline_results),
        "exclusion_fixtures": len(feed["exclusions"]),
        "output_dir": str(out),
    }, indent=2, sort_keys=True))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    produce = subparsers.add_parser("produce", help="Elect + persist result associations.")
    produce.add_argument("--database", required=True, help="PostgreSQL URL or SQLite file path.")
    produce.add_argument("--results", required=True, help="JSON: {fixture_id: [result rows]}.")
    produce.add_argument("--fixtures", help="JSON: {fixture_id: {kickoff_utc}}; defaults to stages.")
    produce.add_argument("--corrected-results", help="JSON list of correction mappings.")
    produce.add_argument("--no-migrations", action="store_true",
                         help="Do not ensure schema (operator already applied Migrations 3/4/5).")
    produce.set_defaults(func=_produce)

    feed = subparsers.add_parser("feed", help="Build engine evaluator JSON inputs.")
    feed.add_argument("--database", required=True, help="PostgreSQL URL or SQLite file path.")
    feed.add_argument("--evaluation-start", required=True)
    feed.add_argument("--evaluation-end", required=True)
    feed.add_argument("--evaluation-as-of", required=True)
    feed.add_argument("--baseline-results", help="JSON list of settled results before evaluation start.")
    feed.add_argument("--output-dir", required=True)
    feed.set_defaults(func=_feed)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())