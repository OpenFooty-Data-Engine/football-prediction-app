"""Tests for immutable prediction-stage settlement."""
from __future__ import annotations

import hashlib
import json
import math
import tempfile
import unittest
from pathlib import Path

from prediction_feature_provenance import feature_provenance_fields
from prediction_stage_settlement import (
    PredictionSettlementError,
    SettlementConflict,
    build_settlement,
    load_settlements,
    save_settlement,
    settle_latest_stage,
)
from prediction_stage_store import load_prediction_stages, save_prediction_stage

FIXTURE_ID = "fixture-1"


def _record(stage: str, predicted_at: str, probabilities: dict[str, float] | None = None) -> dict:
    record = {
        "fixture_id": FIXTURE_ID,
        "stage": stage,
        "predicted_at_utc": predicted_at,
        "kickoff_at_utc": "2026-12-07T19:45:00Z",
        "model_version": "V1",
        "mapping_version": "mapping:test",
        "mapping_id": "mapping:test",
        "mapping_sha256": "a" * 64,
        "feature_schema_version": "openfooty-prediction-data-v2",
        "evidence_ids": ["source:fixture"],
        "status": "LIMITED",
        "probabilities": probabilities or {"home": 0.5, "draw": 0.3, "away": 0.2},
    }
    record.update(feature_provenance_fields(record))
    body = {key: value for key, value in record.items() if key != "record_sha256"}
    record["record_sha256"] = hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    return record


class PredictionStageSettlementTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.stage_store = Path(self.tmp.name) / "stages.sqlite3"
        self.settlement_store = Path(self.tmp.name) / "settlements.sqlite3"

    def test_settlement_scores_the_exact_stage_record(self):
        record = _record("early", "2026-11-30T12:00:00Z")
        settlement = build_settlement(
            record,
            home_goals=2,
            away_goals=1,
            settled_at_utc="2026-12-08T00:00:00Z",
            result_source="verified-provider",
            result_ref="result-1",
        )
        self.assertEqual(settlement["outcome"], "home")
        self.assertEqual(settlement["stage_record_sha256"], record["record_sha256"])
        self.assertAlmostEqual(settlement["brier"], 0.38, places=9)
        self.assertAlmostEqual(settlement["log_loss"], -math.log(0.5), places=9)
        self.assertTrue(settlement["correct"])
        self.assertTrue(settlement["stage_record_unchanged"])
        self.assertEqual(settlement["result_ref"], "result-1")

    def test_settlement_store_is_idempotent_and_immutable(self):
        record = _record("early", "2026-11-30T12:00:00Z")
        first = build_settlement(
            record,
            home_goals=1,
            away_goals=1,
            settled_at_utc="2026-12-08T00:00:00Z",
            result_source="verified-provider",
        )
        save_settlement(self.settlement_store, first)
        save_settlement(self.settlement_store, first)
        self.assertEqual(len(load_settlements(self.settlement_store, fixture_id=FIXTURE_ID)), 1)

        changed = build_settlement(
            record,
            home_goals=2,
            away_goals=1,
            settled_at_utc="2026-12-08T00:00:00Z",
            result_source="verified-provider",
        )
        with self.assertRaisesRegex(SettlementConflict, "cannot be rewritten"):
            save_settlement(self.settlement_store, changed)
        self.assertEqual(load_settlements(self.settlement_store)[0]["outcome"], "draw")

    def test_settle_latest_stage_prefers_final_and_leaves_stages_untouched(self):
        early = _record("early", "2026-11-30T12:00:00Z")
        updated = _record("updated", "2026-12-05T12:00:00Z")
        final = _record("final", "2026-12-07T18:00:00Z")
        for record in (early, updated, final):
            save_prediction_stage(self.stage_store, record)

        settlement = settle_latest_stage(
            self.stage_store,
            self.settlement_store,
            fixture_id=FIXTURE_ID,
            home_goals=0,
            away_goals=2,
            settled_at_utc="2026-12-08T00:00:00Z",
            result_source="verified-provider",
        )
        self.assertEqual(settlement["stage"], "final")
        self.assertEqual(settlement["outcome"], "away")
        stages = load_prediction_stages(self.stage_store, fixture_id=FIXTURE_ID)
        self.assertEqual([record["stage"] for record in stages], ["early", "updated", "final"])
        self.assertEqual(stages[2]["record_sha256"], final["record_sha256"])

    def test_blocked_stage_and_invalid_scores_are_rejected(self):
        blocked = _record("early", "2026-11-30T12:00:00Z")
        blocked["status"] = "BLOCKED"
        with self.assertRaisesRegex(PredictionSettlementError, "blocked"):
            build_settlement(
                blocked,
                home_goals=1,
                away_goals=0,
                settled_at_utc="2026-12-08T00:00:00Z",
                result_source="verified-provider",
            )
        record = _record("early", "2026-11-30T12:00:00Z")
        for home, away in ((-1, 0), (True, 0), (1.5, 0)):
            with self.assertRaisesRegex(PredictionSettlementError, "non-negative integer"):
                build_settlement(
                    record,
                    home_goals=home,
                    away_goals=away,
                    settled_at_utc="2026-12-08T00:00:00Z",
                    result_source="verified-provider",
                )

    def test_tampered_settlement_hash_is_rejected(self):
        record = _record("early", "2026-11-30T12:00:00Z")
        settlement = build_settlement(
            record,
            home_goals=1,
            away_goals=0,
            settled_at_utc="2026-12-08T00:00:00Z",
            result_source="verified-provider",
        )
        settlement["outcome"] = "away"
        with self.assertRaisesRegex(PredictionSettlementError, "settlement_sha256"):
            save_settlement(self.settlement_store, settlement)


if __name__ == "__main__":
    unittest.main()
