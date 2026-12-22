#!/usr/bin/env python3
"""Consume one engine package and save one immutable prediction stage.

The runner resolves ``mapping_{h7,h2,h0}.json`` from ``--mapping-dir`` unless an
explicit ``--mapping`` is supplied. A blocked stage is reported and is not saved,
so the previous forecast remains the latest forecast. A final stage without
confirmed XIs is therefore blocked rather than labelled final.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from prediction_evidence_consumer import (
    STAGE_TO_ORDERED_MAPPING,
    consume_prediction_evidence_package,
)
from prediction_stage_postgres import (
    save_prediction_stage as save_prediction_stage_postgres,
)
from prediction_stage_postgres import verify_stage_chain as verify_stage_chain_postgres
from prediction_stage_store import save_prediction_stage, verify_stage_chain
from probability_mapping_ordered import (
    MAPPING_SCHEMA_VERSION,
    default_mapping_configuration,
    mapping_matches_configuration,
    stage_mapping_path,
    validate_ordered_mapping,
)


def resolve_mapping(
    *, stage: str, mapping: str | None, mapping_dir: str | Path
) -> tuple[dict | None, Path | None]:
    """Resolve the frozen stage mapping, or report that none is available."""
    if mapping:
        path = Path(mapping)
        if not path.is_file():
            raise FileNotFoundError(f"Mapping file does not exist: {path}")
    else:
        path = stage_mapping_path(STAGE_TO_ORDERED_MAPPING[stage], mapping_dir)
        if not path.is_file():
            return None, None
    resolved = json.loads(path.read_text(encoding="utf-8"))
    if resolved.get("mapping_schema_version") == MAPPING_SCHEMA_VERSION:
        validate_ordered_mapping(resolved)
        if not mapping_matches_configuration(resolved, default_mapping_configuration()):
            raise ValueError("mapping configuration does not match the frozen policy")
    return resolved, path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", required=True)
    parser.add_argument("--stage", required=True, choices=("early", "updated", "final"))
    parser.add_argument("--predicted-at", required=True)
    parser.add_argument("--store", default="data/prediction-stages.sqlite3")
    parser.add_argument(
        "--database-url",
        default=os.environ.get("OPENFOOTY_PREDICTION_DATABASE_URL") or None,
        help="Write to the separate Prediction Lab PostgreSQL store; defaults to OPENFOOTY_PREDICTION_DATABASE_URL.",
    )
    parser.add_argument("--mapping", default=None)
    parser.add_argument("--mapping-dir", default="data")
    args = parser.parse_args()

    package = json.loads(Path(args.package).read_text(encoding="utf-8"))
    try:
        mapping, mapping_path = resolve_mapping(
            stage=args.stage, mapping=args.mapping, mapping_dir=args.mapping_dir
        )
    except (OSError, ValueError) as error:
        print(json.dumps({
            "saved": False,
            "stage": args.stage,
            "status": "BLOCKED",
            "blockers": [f"stage_mapping_unreadable:{error}"],
            "message": "The stage mapping could not be read; nothing was saved.",
        }, indent=2, sort_keys=True))
        return 2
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
            "mapping_path": str(mapping_path) if mapping_path else None,
            "message": "A blocked stage is not saved; the previous forecast remains the latest forecast.",
        }, indent=2, sort_keys=True))
        return 2
    if args.database_url:
        save_prediction_stage_postgres(args.database_url, record)
        chain = verify_stage_chain_postgres(
            args.database_url, fixture_id=record["fixture_id"]
        )
        store_label = "postgresql"
    else:
        save_prediction_stage(args.store, record)
        chain = verify_stage_chain(args.store, fixture_id=record["fixture_id"])
        store_label = str(args.store)
    print(json.dumps({
        "saved": True,
        "store": store_label,
        "fixture_id": record["fixture_id"],
        "stage": record["stage"],
        "status": record["status"],
        "probabilities": record["probabilities"],
        "probability_sum": round(sum((record["probabilities"] or {}).values()), 9),
        "model_version": record["model_version"],
        "mapping_version": record["mapping_version"],
        "mapping_sha256": record["mapping_sha256"],
        "policy_version": record["policy_version"],
        "mapping_path": str(mapping_path) if mapping_path else None,
        "flags": record["flags"],
        "chain": chain,
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
