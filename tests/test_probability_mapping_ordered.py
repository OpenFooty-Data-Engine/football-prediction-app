from __future__ import annotations

import hashlib
import json
import random
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from probability_mapping_ordered import (
    DEFAULT_MINIMUM_TRAINING_ROWS,
    InsufficientTrainingData,
    OrderedMappingError,
    _probabilities,
    _sigmoid,
    build_ordered_mapper,
    fit_ordered_mapping,
    load_ordered_mapping,
    mapping_matches_configuration,
    save_ordered_mapping,
    stage_mapping_fitted,
    stage_mapping_path,
    validate_ordered_mapping,
    validate_temporal_integrity,
)


def _rows(count=1500, seed=7, *, bookmaker=True, beta=0.6, c1=-0.25, c2=0.25):
    from probability_mapping_ordered import CLASSES

    rng = random.Random(seed)
    base = datetime(2025, 8, 1, 15, tzinfo=timezone.utc)
    rows = []
    for index in range(count):
        kickoff = base + timedelta(days=index // 4, hours=(index % 4) * 3)
        z = rng.uniform(-1.0, 1.0)
        probabilities = _probabilities(beta, c1, c2, z)
        outcome = rng.choices(list(CLASSES), weights=[probabilities[name] for name in CLASSES])[0]
        row = {
            "difference": round(z * 100.0, 6),
            "outcome": outcome,
            "kickoff_at": kickoff.isoformat().replace("+00:00", "Z"),
            "predicted_at": (kickoff - timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
            "competition_id": "eng-pl:2026-27",
        }
        if bookmaker:
            row["bookmaker_probabilities"] = {"home": 0.42, "draw": 0.16, "away": 0.42}
        rows.append(row)
    return rows


class FitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mapping = fit_ordered_mapping(_rows(), stage="h0")

    def test_mapping_is_valid_and_accepted(self):
        self.assertTrue(validate_ordered_mapping(self.mapping))
        self.assertTrue(self.mapping["acceptance"]["passed"])
        self.assertGreater(self.mapping["coefficients"]["beta"], 0)
        self.assertLess(self.mapping["coefficients"]["c1"], self.mapping["coefficients"]["c2"])
        self.assertEqual(self.mapping["stage"], "h0")

    def test_probabilities_sum_to_one(self):
        for z in (-1.0, -0.2, 0.0, 0.2, 1.0):
            total = sum(_probabilities(
                self.mapping["coefficients"]["beta"],
                self.mapping["coefficients"]["c1"],
                self.mapping["coefficients"]["c2"],
                z,
            ).values())
            self.assertAlmostEqual(total, 1.0, places=9)

    def test_mapper_is_monotone_in_the_difference(self):
        mapper = build_ordered_mapper(self.mapping)
        low = mapper({"component_difference": {"difference": -30}})
        high = mapper({"component_difference": {"difference": 30}})
        self.assertGreater(high["home"], low["home"])
        self.assertLess(high["away"], low["away"])
        self.assertEqual(mapper.mapping_version, self.mapping["mapping_version"])
        self.assertEqual(mapper.stage, "h0")

    def test_formula_matches_the_module(self):
        coefficients = self.mapping["coefficients"]
        beta, c1, c2 = coefficients["beta"], coefficients["c1"], coefficients["c2"]
        for z in (-0.4, 0.0, 0.4):
            expected_away = _sigmoid(c1 - beta * z)
            expected_draw = _sigmoid(c2 - beta * z) - expected_away
            expected_home = 1 - _sigmoid(c2 - beta * z)
            probabilities = _probabilities(beta, c1, c2, z)
            self.assertAlmostEqual(probabilities["away"], expected_away, places=9)
            self.assertAlmostEqual(probabilities["draw"], expected_draw, places=9)
            self.assertAlmostEqual(probabilities["home"], expected_home, places=9)

    def test_training_is_chronological_and_records_the_gap(self):
        training = self.mapping["training"]
        self.assertLessEqual(training["train_period"]["end"], training["validation_period"]["start"])
        self.assertLess(training["metrics"]["fitted"]["brier"], training["metrics"]["base"]["brier"])
        self.assertLess(training["brier_difference_interval"]["upper"], 0)
        self.assertIsNotNone(training["bookmaker_gap"])
        self.assertFalse(training["calibration"]["pattern_detected"])
        self.assertEqual(training["leagues"]["markedly_worse"], [])

    def test_insufficient_rows_are_rejected(self):
        with self.assertRaises(InsufficientTrainingData):
            fit_ordered_mapping(_rows(count=DEFAULT_MINIMUM_TRAINING_ROWS - 1), stage="h7")


class FreezeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mapping = fit_ordered_mapping(_rows(), stage="h7")

    def test_save_refuses_to_overwrite_and_round_trips(self):
        with tempfile.TemporaryDirectory() as directory:
            path = stage_mapping_path("h7", directory)
            save_ordered_mapping(self.mapping, path)
            with self.assertRaises(OrderedMappingError):
                save_ordered_mapping(self.mapping, path)
            loaded = load_ordered_mapping(path)
            self.assertEqual(loaded["mapping_version"], self.mapping["mapping_version"])

    def test_stage_gating_checks_hash_and_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            save_ordered_mapping(self.mapping, stage_mapping_path("h7", directory))
            configuration = self.mapping["configuration"]
            self.assertTrue(stage_mapping_fitted("h7", directory, configuration))
            self.assertFalse(stage_mapping_fitted("h2", directory, configuration))
            wrong = dict(configuration)
            wrong["train_fraction"] = 0.5
            self.assertFalse(stage_mapping_fitted("h7", directory, wrong))
            self.assertTrue(mapping_matches_configuration(self.mapping, configuration))

    def test_tampered_hash_is_rejected(self):
        tampered = json.loads(json.dumps(self.mapping))
        tampered["coefficients"]["beta"] = 99.0
        with self.assertRaises(OrderedMappingError):
            validate_ordered_mapping(tampered)

    def test_unaccepted_mapping_cannot_be_saved(self):
        tampered = json.loads(json.dumps(self.mapping))
        tampered["acceptance"] = {"passed": False, "checks": {}}
        tampered["mapping_sha256"] = ""
        from probability_mapping_ordered import _mapping_body, _sha256
        tampered["mapping_sha256"] = _sha256(_mapping_body(tampered))
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(OrderedMappingError):
                save_ordered_mapping(tampered, Path(directory) / "mapping_h7.json")


class LeakageTests(unittest.TestCase):
    def test_prediction_at_kickoff_is_rejected(self):
        rows = _rows(count=4)
        rows[2]["predicted_at"] = rows[2]["kickoff_at"]
        with self.assertRaises(OrderedMappingError):
            validate_temporal_integrity(rows)

    def test_swapping_a_later_observation_into_an_earlier_row_fails(self):
        rows = _rows(count=DEFAULT_MINIMUM_TRAINING_ROWS + 40)
        # A later fixture's observation is swapped into the first row, which then
        # claims evidence from after its own kickoff.
        rows[0]["predicted_at"] = rows[-1]["kickoff_at"]
        with self.assertRaises(OrderedMappingError):
            fit_ordered_mapping(rows, stage="h0")

    def test_missing_timestamps_are_rejected(self):
        rows = _rows(count=2)
        rows[1].pop("predicted_at")
        with self.assertRaises(OrderedMappingError):
            validate_temporal_integrity(rows)


class ConsumerIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.package = json.loads(
            (Path(__file__).parent / "fixtures" / "prediction_evidence_package_v1.json").read_text(
                encoding="utf-8"
            )
        )
        response = cls.package["response_v2"]
        response["prediction_action_ready"] = True
        response["model_readiness"] = {
            "status": "approved",
            "approved_evidence_ref": "test-only:approved-model-input-contract",
            "blockers": [],
        }
        body = {key: value for key, value in cls.package.items() if key != "package_sha256"}
        cls.package["package_sha256"] = hashlib.sha256(
            json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        cls.early = fit_ordered_mapping(_rows(), stage="h7")

    def test_consumer_uses_the_ordered_mapping(self):
        from prediction_evidence_consumer import consume_prediction_evidence_package

        record = consume_prediction_evidence_package(
            self.package,
            stage="early",
            predicted_at_utc="2026-11-30T12:00:00Z",
            probability_mapping=self.early,
        )
        self.assertIsNotNone(record["probabilities"])
        self.assertAlmostEqual(sum(record["probabilities"].values()), 1.0, places=6)
        self.assertEqual(record["mapping_version"], self.early["mapping_version"])

    def test_consumer_refuses_a_mapping_from_another_stage(self):
        from prediction_evidence_consumer import (
            PredictionEvidenceError,
            consume_prediction_evidence_package,
        )

        final = fit_ordered_mapping(_rows(), stage="h0")
        with self.assertRaises(PredictionEvidenceError):
            consume_prediction_evidence_package(
                self.package,
                stage="early",
                predicted_at_utc="2026-11-30T12:00:00Z",
                probability_mapping=final,
            )


if __name__ == "__main__":
    unittest.main()
