"""Single-fixture pipeline acceptance: engine package -> stages -> evaluation.

Uses the engine's evidence-package example and the frozen mapping, so it proves
the app-side chain the P6 milestone describes. A production run needs the live
engine and a real upcoming fixture; this test pins the contract between them.
"""
from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from prediction_error_taxonomy import classify_prediction_error
from prediction_evaluation import evaluate_prediction_ledger
from prediction_evidence_consumer import consume_prediction_evidence_package
from prediction_stage_store import (
    load_prediction_stages,
    save_prediction_stage,
    verify_stage_chain,
)
from probability_mapping import build_probability_mapper, load_probability_mapping

FIXTURE = Path(__file__).parent / "fixtures" / "prediction_evidence_package_v1.json"
MAPPING = Path(__file__).parents[1] / "data" / "probability-mapping-v1.json"


def package() -> dict:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    response = payload["response_v2"]
    response["prediction_action_ready"] = True
    response["model_readiness"] = {
        "status": "approved",
        "approved_evidence_ref": "test-only:approved-model-input-contract",
        "blockers": [],
    }
    return rehash(payload)


def rehash(payload: dict) -> dict:
    body = {key: value for key, value in payload.items() if key != "package_sha256"}
    payload["package_sha256"] = hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    return payload


def confirmed_xi_package() -> dict:
    payload = package()
    for side in ("home", "away"):
        payload["coverage"][side]["starting_xi_count"] = 11
        payload["availability"][side]["status"] = "confirmed_available"
    return rehash(payload)


class PipelineEndToEndTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = str(Path(self.tmp.name) / "stages.sqlite3")
        self.mapping = load_probability_mapping(MAPPING)
        self.mapper = build_probability_mapper(self.mapping)

    def consume(self, payload: dict, stage: str, predicted_at: str) -> dict:
        return consume_prediction_evidence_package(
            payload,
            stage=stage,
            predicted_at_utc=predicted_at,
            expected_fixture_id=payload["fixture"]["fixture_id"],
            probability_mapping=self.mapping,
        )

    def test_three_stages_are_immutable_and_evaluated(self):
        fixture = package()["fixture"]
        fixture_id = fixture["fixture_id"]

        early = self.consume(package(), "early", "2026-11-30T12:00:00Z")
        updated = self.consume(package(), "updated", "2026-12-05T12:00:00Z")
        final = self.consume(confirmed_xi_package(), "final", "2026-12-07T18:00:00Z")

        # T-7 with unknown availability and provisional tactics is LIMITED, not blocked.
        self.assertEqual(early["status"], "LIMITED")
        self.assertAlmostEqual(sum(early["probabilities"].values()), 1.0, places=6)
        self.assertEqual(early["mapping_version"], self.mapping["mapping_version"])
        # The final uses the confirmed XI.
        self.assertNotEqual(final["status"], "BLOCKED")
        self.assertNotIn("NO_CONFIRMED_XI", final["blockers"])
        self.assertEqual(
            [early["stage"], updated["stage"], final["stage"]],
            ["early", "updated", "final"],
        )

        for record in (early, updated, final):
            save_prediction_stage(self.store, record)
        chain = verify_stage_chain(self.store, fixture_id=fixture_id)
        self.assertTrue(chain["immutable"])
        self.assertFalse(chain["rewritten"])
        self.assertEqual(chain["record_count"], 3)

        # Re-saving T-7 is idempotent and never rewritten by the later stages.
        save_prediction_stage(self.store, early)
        stored_early = [
            record for record in load_prediction_stages(self.store, fixture_id=fixture_id)
            if record["stage"] == "early"
        ]
        self.assertEqual(len(stored_early), 1)
        self.assertEqual(stored_early[0]["record_sha256"], early["record_sha256"])

        # Evaluate the preserved T-7 forecast against a verified result.
        predicted = max(early["probabilities"], key=early["probabilities"].get)
        actual_home, actual_away = {
            "home": (0, 2), "away": (2, 0), "draw": (2, 0)
        }[predicted]
        ledger = [{
            "fixture_id": f"espn:{fixture_id}",
            "fixture_provider": "espn",
            "competition": fixture["competition_id"],
            "season": fixture["season_id"],
            "home_team": fixture["home_team"],
            "away_team": fixture["away_team"],
            "kickoff_at": fixture["kickoff_at_utc"],
            "predicted_at": early["predicted_at_utc"],
            "model_home_win": early["probabilities"]["home"] * 100.0,
            "model_draw": early["probabilities"]["draw"] * 100.0,
            "model_away_win": early["probabilities"]["away"] * 100.0,
            "actual_home_goals": actual_home,
            "actual_away_goals": actual_away,
            "actual_result_provider": "espn",
            "actual_result_fixture_id": fixture_id,
            "actual_result_verification": (
                "exact_provider_fixture_team_competition_season_and_90_minute_score"
            ),
            "actual_result_verified_at": "2026-12-07T21:45:00Z",
        }]
        evaluation = evaluate_prediction_ledger(ledger)
        self.assertEqual(evaluation["model"]["matches"], 1)
        self.assertIsNotNone(evaluation["model"]["multiclass_brier"])
        self.assertIsNotNone(evaluation["model"]["log_loss"])

        # Post-match attribution cites the limited evidence that was known at T-7.
        classification = classify_prediction_error(
            early, actual_home_goals=actual_home, actual_away_goals=actual_away
        )
        self.assertEqual(classification["status"], "incorrect")
        self.assertIn("player_availability_changes", classification["categories"])
        self.assertIn("tactical_mismatch", classification["categories"])


if __name__ == "__main__":
    unittest.main()
