"""Tests for consuming the engine evidence package and storing stages."""
from __future__ import annotations

import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from openfooty_strength_of_schedule import (
    adapt_openfooty_strength_of_schedule_feature,
    validate_openfooty_strength_of_schedule_feature,
)
from prediction_evidence_consumer import (
    UNMAPPED_STAGE_SHA256,
    PredictionEvidenceError,
    consume_prediction_evidence_package,
)
from prediction_stage_store import (
    ImmutableStageConflict,
    PredictionStageStoreError,
    load_prediction_stages,
    save_prediction_stage,
    verify_stage_chain,
)
from probability_mapping import build_probability_mapper, load_probability_mapping

FIXTURE = Path(__file__).parent / "fixtures" / "prediction_evidence_package_v1.json"


def _engine_package() -> dict:
    """Return the unmodified Engine acceptance package (model gate is blocked)."""
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _package() -> dict:
    """Synthetic approved-contract fixture for testing downstream scoring only."""
    package = _engine_package()
    response = package["response_v2"]
    response["prediction_action_ready"] = True
    response["model_readiness"] = {
        "status": "approved",
        "approved_evidence_ref": "test-only:approved-model-input-contract",
        "blockers": [],
    }
    return _rehash(package)


def _rehash(package: dict) -> dict:
    body = {key: value for key, value in package.items() if key != "package_sha256"}
    package["package_sha256"] = hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    return package


def _rehash_record(record: dict) -> dict:
    body = {key: value for key, value in record.items() if key != "record_sha256"}
    record["record_sha256"] = hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    return record


def _mapper(home: float = 0.5, draw: float = 0.25, away: float = 0.25):
    return lambda _evidence: {"home": home, "draw": draw, "away": away}


def _consume(package: dict, **overrides):
    fixture = package.get("fixture") or {}
    kwargs = {
        "stage": "early",
        "predicted_at_utc": "2026-11-30T12:00:00Z",
        "expected_fixture_id": fixture.get("fixture_id"),
    }
    kwargs.update(overrides)
    return consume_prediction_evidence_package(package, **kwargs)


class PredictionEvidenceConsumerTests(unittest.TestCase):
    def test_unapproved_engine_contract_blocks_before_component_scoring(self):
        record = _consume(_engine_package())

        self.assertEqual(record["status"], "BLOCKED")
        self.assertIn("MODEL_INPUT_CONTRACT_NOT_APPROVED", record["blockers"])
        self.assertIsNone(record["component_scores"])
        self.assertIsNone(record["component_difference"])
        self.assertIsNone(record["probabilities"])

    def test_embedded_response_fixture_identity_must_match_package(self):
        package = _package()
        package["response_v2"]["fixture"]["canonical_identity"]["home_team_id"] = (
            "10000000-0000-4000-8000-000000000099"
        )
        _rehash(package)

        with self.assertRaisesRegex(PredictionEvidenceError, "home_team_id"):
            _consume(package)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def database(self) -> Path:
        return Path(self.tmp.name) / "predictions.sqlite3"

    def test_engine_package_is_consumed_as_scores_only_without_inventing_probabilities(self):
        record = _consume(_package())

        self.assertEqual(record["status"], "SCORES_ONLY")
        self.assertEqual(record["competition_id"], "eng-pl")
        self.assertEqual(record["season_id"], "eng-pl:2026-27")
        self.assertEqual(record["home_team_id"], "10000000-0000-4000-8000-000000000000")
        self.assertEqual(record["away_team_id"], "10000000-0000-4000-8000-000000000001")
        self.assertEqual(record["home_team"], "Team 00")
        self.assertEqual(record["away_team"], "Team 01")
        self.assertIsNone(record["probabilities"])
        self.assertIsNone(record["mapping_version"])
        self.assertEqual(record["model_version"], "V1")
        self.assertEqual(record["policy_version"], "pdf-minimum-v1")
        self.assertEqual(len(record["policy_sha256"]), 64)
        self.assertEqual(record["mapping_id"], "unmapped:scores-only")
        self.assertEqual(record["mapping_sha256"], UNMAPPED_STAGE_SHA256)
        self.assertTrue(record["evidence_ids"])
        self.assertEqual(record["feature_schema_version"], "openfooty-prediction-data-v2")
        self.assertIsNotNone(record["component_scores"])
        home = record["component_scores"]["home"]["components"]
        self.assertEqual(
            set(home),
            {
                "recent_form",
                "goals_scored",
                "goals_conceded",
                "home_away",
                "strength_of_schedule",
            },
        )
        self.assertNotIn("player_availability", home)
        # The package has no tactical compatibility, so the partial tactical set
        # must not carry the full 30% weight.
        self.assertIsNone(record["component_scores"]["home"]["tactical_rating"])
        self.assertEqual(
            set(record["component_scores"]["home"]["tactical_subcomponents"]),
            {"playing_style", "defensive_structure", "attacking_approach"},
        )
        difference = record["component_difference"]
        self.assertFalse(difference["weights_redistributed"])
        # Both sides have no player news: the D3 rule keeps the 5% weight and
        # sets the term to zero, flagged UNKNOWN_BOTH rather than dropped.
        self.assertTrue(difference["availability_included"])
        self.assertEqual(difference["terms"]["player_availability"], 0.0)
        self.assertEqual(difference["availability_basis"], "unknown_both")
        self.assertEqual(difference["availability_flags"], ["UNKNOWN_BOTH"])
        self.assertIsNone(difference["terms"]["tactical"])
        self.assertIn("tactical", difference["missing_components"])
        self.assertAlmostEqual(difference["weight_total_used"], 0.70, places=6)
        self.assertIn("home:availability_unknown", record["flags"])
        self.assertIn("home:tactics_provisional", record["flags"])
        self.assertIn("UNKNOWN_BOTH", record["flags"])
        self.assertFalse(record["weights_redistributed"])
        self.assertFalse(record["missing_data_imputed"])
        self.assertEqual(len(record["record_sha256"]), 64)

    def test_fitted_mapping_returns_valid_probabilities(self):
        record = _consume(
            _package(), probability_mapper=_mapper(), mapping_version="mapping:v1"
        )
        self.assertEqual(record["status"], "LIMITED")
        self.assertEqual(record["probabilities"], {"home": 0.5, "draw": 0.25, "away": 0.25})
        self.assertAlmostEqual(sum(record["probabilities"].values()), 1.0, places=6)
        self.assertEqual(record["mapping_version"], "mapping:v1")

    def test_postponed_fixture_blocks_the_forecast(self):
        package = _package()
        package["fixture"]["lifecycle_status"] = "postponed"
        _rehash(package)
        record = _consume(package, probability_mapper=_mapper())
        self.assertEqual(record["status"], "BLOCKED")
        self.assertIn("FIXTURE_POSTPONED", record["blockers"])
        self.assertIsNone(record["probabilities"])

    def test_final_stage_requires_a_confirmed_xi(self):
        record = _consume(
            _package(),
            stage="final",
            predicted_at_utc="2026-12-07T18:00:00Z",
            probability_mapper=_mapper(),
        )
        self.assertEqual(record["status"], "BLOCKED")
        self.assertIn("NO_CONFIRMED_XI", record["blockers"])
        self.assertIsNone(record["probabilities"])

    def test_final_stage_blocks_a_partial_xi(self):
        package = _package()
        for side in ("home", "away"):
            package["coverage"][side]["starting_xi_count"] = 10
            package["availability"][side]["status"] = "confirmed_available"
        _rehash(package)
        record = _consume(
            package,
            stage="final",
            predicted_at_utc="2026-12-07T18:00:00Z",
            probability_mapper=_mapper(),
        )
        self.assertEqual(record["status"], "BLOCKED")
        self.assertIn("NO_CONFIRMED_XI", record["blockers"])
        self.assertIsNone(record["probabilities"])

    def test_final_stage_accepts_confirmed_xi_and_known_availability(self):
        package = _package()
        for side in ("home", "away"):
            package["coverage"][side]["starting_xi_count"] = 11
            package["availability"][side]["status"] = "confirmed_available"
        _rehash(package)
        record = _consume(
            package,
            stage="final",
            predicted_at_utc="2026-12-07T18:00:00Z",
            probability_mapper=_mapper(),
        )
        self.assertNotIn("NO_CONFIRMED_XI", record["blockers"])
        self.assertNotEqual(record["status"], "BLOCKED")
        self.assertNotIn("home:availability_unknown", record["flags"])
        self.assertEqual(record["probabilities"], {"home": 0.5, "draw": 0.25, "away": 0.25})

    def test_tampered_package_is_rejected(self):
        package = _package()
        package["coverage"]["home"]["recent_matches"] = 99
        with self.assertRaisesRegex(PredictionEvidenceError, "package_sha256"):
            _consume(package)

    def test_engine_sos_feature_is_accepted_by_the_app_adapter(self):
        package = _package()
        feature = package["strength_of_schedule"]
        validate_openfooty_strength_of_schedule_feature(feature)
        fixture = package["fixture"]
        adapted = adapt_openfooty_strength_of_schedule_feature(
            feature,
            expected_fixture_id=fixture["fixture_id"],
            expected_competition_id=fixture["competition_id"],
            expected_season_id=fixture["season_id"],
            expected_kickoff_utc=fixture["kickoff_at_utc"],
            expected_home_team_id=fixture["home_team_id"],
            expected_away_team_id=fixture["away_team_id"],
        )
        self.assertTrue(adapted["complete"])
        self.assertIsNone(adapted["prediction_score"])
        self.assertIsNone(adapted["prediction_probabilities"])

    def test_stage_store_rejects_unapproved_blocked_records(self):
        blocked = _consume(_engine_package())

        self.assertEqual(blocked["status"], "BLOCKED")
        with self.assertRaisesRegex(
            PredictionStageStoreError, "Blocked records cannot be persisted"
        ):
            save_prediction_stage(self.database(), blocked)
        self.assertEqual(load_prediction_stages(self.database()), [])

    def test_stage_store_keeps_every_stage_immutable_and_is_idempotent(self):
        package = _package()
        early = _consume(package)
        updated = _consume(package, stage="updated", predicted_at_utc="2026-12-05T12:00:00Z")

        save_prediction_stage(self.database(), early)
        save_prediction_stage(self.database(), updated)
        save_prediction_stage(self.database(), early)

        records = load_prediction_stages(self.database(), fixture_id=early["fixture_id"])
        self.assertEqual([record["stage"] for record in records], ["early", "updated"])
        self.assertEqual(records[0]["component_scores"], early["component_scores"])
        self.assertEqual(records[0]["record_sha256"], early["record_sha256"])

        chain = verify_stage_chain(self.database(), fixture_id=early["fixture_id"])
        self.assertEqual(
            chain,
            {
                "fixture_id": early["fixture_id"],
                "stages": ["early", "updated"],
                "record_count": 2,
                "immutable": True,
                "rewritten": False,
                "mapping_id": "unmapped:scores-only",
                "cross_mapping": False,
            },
        )

    def test_stage_store_rejects_a_rescheduled_fixture(self):
        early = _consume(_package())
        save_prediction_stage(self.database(), early)

        rescheduled_package = _package()
        rescheduled_package["fixture"]["kickoff_at_utc"] = "2026-12-08T19:45:00Z"
        _rehash(rescheduled_package)
        updated = _consume(
            rescheduled_package,
            stage="updated",
            predicted_at_utc="2026-12-05T12:00:00Z",
        )
        with self.assertRaisesRegex(ImmutableStageConflict, "kickoff changed"):
            save_prediction_stage(self.database(), updated)

        records = load_prediction_stages(self.database(), fixture_id=early["fixture_id"])
        self.assertEqual([record["stage"] for record in records], ["early"])
        self.assertEqual(records[0]["record_sha256"], early["record_sha256"])

    def test_stage_store_rejects_adding_an_earlier_stage_after_a_later_one(self):
        updated = _consume(
            _package(), stage="updated", predicted_at_utc="2026-12-05T12:00:00Z"
        )
        save_prediction_stage(self.database(), updated)
        early = _consume(_package())
        with self.assertRaisesRegex(ImmutableStageConflict, "lifecycle order"):
            save_prediction_stage(self.database(), early)
        records = load_prediction_stages(self.database(), fixture_id=early["fixture_id"])
        self.assertEqual([record["stage"] for record in records], ["updated"])

    def test_stage_store_rejects_a_stage_predicted_before_an_existing_stage(self):
        early = _consume(_package())
        save_prediction_stage(self.database(), early)
        updated = _consume(
            _package(),
            stage="updated",
            predicted_at_utc="2026-11-29T12:00:00Z",
        )
        with self.assertRaisesRegex(ImmutableStageConflict, "predicted after"):
            save_prediction_stage(self.database(), updated)
        records = load_prediction_stages(self.database(), fixture_id=early["fixture_id"])
        self.assertEqual([record["stage"] for record in records], ["early"])

    def test_stage_store_rejects_rewriting_a_saved_stage(self):
        early = _consume(_package())
        save_prediction_stage(self.database(), early)

        rewritten = copy.deepcopy(early)
        rewritten["status"] = "FULL"
        _rehash_record(rewritten)
        with self.assertRaises(ImmutableStageConflict):
            save_prediction_stage(self.database(), rewritten)

        records = load_prediction_stages(self.database(), fixture_id=early["fixture_id"])
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["status"], "SCORES_ONLY")

    def test_three_stage_chain_keeps_early_and_updated_forecasts_unchanged(self):
        early_package = _package()
        final_package = _package()
        for side in ("home", "away"):
            final_package["coverage"][side]["starting_xi_count"] = 11
            final_package["availability"][side]["status"] = "confirmed_available"
        _rehash(final_package)

        early = _consume(early_package, probability_mapper=_mapper())
        updated = _consume(
            early_package,
            stage="updated",
            predicted_at_utc="2026-12-05T12:00:00Z",
            probability_mapper=_mapper(),
        )
        final = _consume(
            final_package,
            stage="final",
            predicted_at_utc="2026-12-07T18:00:00Z",
            probability_mapper=_mapper(),
        )
        self.assertNotEqual(final["status"], "BLOCKED")
        for record in (early, updated, final):
            save_prediction_stage(self.database(), record)

        records = load_prediction_stages(self.database(), fixture_id=early["fixture_id"])
        self.assertEqual([record["stage"] for record in records], ["early", "updated", "final"])
        self.assertEqual(records[0]["record_sha256"], early["record_sha256"])
        self.assertEqual(records[1]["record_sha256"], updated["record_sha256"])
        self.assertEqual(records[2]["record_sha256"], final["record_sha256"])
        self.assertEqual(records[0]["probabilities"], {"home": 0.5, "draw": 0.25, "away": 0.25})
        self.assertEqual(records[2]["probabilities"], {"home": 0.5, "draw": 0.25, "away": 0.25})
        self.assertEqual(
            verify_stage_chain(self.database(), fixture_id=early["fixture_id"])["stages"],
            ["early", "updated", "final"],
        )

    def test_stage_store_rejects_a_tampered_record_hash(self):
        record = _consume(_package())
        record["status"] = "FULL"
        with self.assertRaisesRegex(PredictionStageStoreError, "record_sha256"):
            save_prediction_stage(self.database(), record)

    def test_probability_mapping_must_sum_to_one(self):
        with self.assertRaisesRegex(PredictionEvidenceError, "sum to one"):
            _consume(_package(), probability_mapper=_mapper(0.6, 0.3, 0.3))

    def test_blocked_stage_never_calls_the_probability_mapping(self):
        package = _package()
        package["fixture"]["lifecycle_status"] = "postponed"
        _rehash(package)
        called = []

        def mapper(_evidence):
            called.append(True)
            return {"home": 0.5, "draw": 0.25, "away": 0.25}

        record = _consume(package, probability_mapper=mapper)
        self.assertEqual(record["status"], "BLOCKED")
        self.assertFalse(called)
        self.assertIsNone(record["probabilities"])

    def test_blocked_engine_response_is_reported_without_scores(self):
        package = _package()
        package["response_status"] = "BLOCKED"
        package["fixture"] = None
        package["strength_of_schedule"] = None
        package["coverage"] = None
        package["availability"] = None
        package["readiness"] = {
            "status": "BLOCKED",
            "blockers": ["fixture_evidence_unavailable"],
            "flags": [],
            "policy_version": "pdf-minimum-v1",
        }
        package["missing_fields"] = ["fixture"]
        package["blockers"] = ["fixture_evidence_unavailable"]
        _rehash(package)

        record = _consume(package, expected_fixture_id=None)
        self.assertEqual(record["status"], "BLOCKED")
        self.assertIsNone(record["component_scores"])
        self.assertIsNone(record["probabilities"])
        self.assertIsNone(record["fixture_id"])

    def test_v2_mapping_uses_component_terms(self):
        mapping = load_probability_mapping(
            Path(__file__).resolve().parents[1] / "data" / "probability-mapping-v2.json"
        )
        record = _consume(_package(), probability_mapper=build_probability_mapper(mapping))

        self.assertEqual(record["mapping_version"], mapping["mapping_version"])
        self.assertAlmostEqual(sum(record["probabilities"].values()), 1.0, places=6)


if __name__ == "__main__":
    unittest.main()


def test_evidence_after_forecast_is_flagged():
    package = _package()
    record = _consume(package, stage="early", predicted_at_utc="2026-12-01T00:00:00Z")
    assert "EVIDENCE_AFTER_FORECAST" in record["flags"]
    assert record["status"] in {"LIMITED", "SCORES_ONLY"}
