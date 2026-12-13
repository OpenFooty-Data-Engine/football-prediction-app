"""Tests for the frozen score-to-probability mapping."""
from __future__ import annotations

import copy
import json
import random
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from prediction_evidence_consumer import (
    PredictionEvidenceError,
    consume_prediction_evidence_package,
)
from probability_mapping import (
    InsufficientTrainingData,
    ProbabilityMappingError,
    build_probability_mapper,
    fit_probability_mapping,
    load_probability_mapping,
    read_mapping_rows,
    save_probability_mapping,
    validate_probability_mapping,
)

FIXTURE = Path(__file__).parent / "fixtures" / "prediction_evidence_package_v1.json"


def _rows(count: int = 400, seed: int = 11) -> list[dict]:
    rng = random.Random(seed)
    start = datetime(2025, 8, 1, tzinfo=timezone.utc)
    rows = []
    for index in range(count):
        z = rng.uniform(-1.1, 1.1)
        signal = z + rng.uniform(-0.15, 0.15)
        if signal > 0.25:
            outcome = "home"
        elif signal < -0.25:
            outcome = "away"
        else:
            outcome = "draw"
        rows.append({
            "difference": round(z * 100, 6),
            "outcome": outcome,
            "kickoff_at": (start + timedelta(days=index)).isoformat(),
        })
    return rows


def _fit(rows=None, **overrides):
    kwargs = {
        "minimum_training_rows": 100,
        "epochs": 1500,
        "created_at_utc": "2026-12-13T00:00:00Z",
    }
    kwargs.update(overrides)
    return fit_probability_mapping(_rows() if rows is None else rows, **kwargs)


class ProbabilityMappingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mapping = _fit()

    def test_fit_produces_normalised_mapping_and_metrics(self):
        mapping = self.mapping
        self.assertTrue(validate_probability_mapping(mapping))
        self.assertTrue(mapping["mapping_version"].startswith("pm:v1:"))
        self.assertEqual(mapping["classes"], ["home", "draw", "away"])
        self.assertEqual(mapping["training"]["rows"], 400)
        self.assertEqual(mapping["training"]["train_rows"], 320)
        self.assertEqual(mapping["training"]["validation_rows"], 80)
        self.assertEqual(mapping["training"]["metrics"]["validation"]["matches"], 80)
        self.assertIsNotNone(mapping["training"]["metrics"]["validation"]["multiclass_brier"])
        self.assertEqual(mapping["training"]["chronological_input"], "kickoff_at")

        mapper = build_probability_mapper(mapping)
        probabilities = mapper(50.0)
        self.assertEqual(set(probabilities), {"home", "draw", "away"})
        self.assertAlmostEqual(sum(probabilities.values()), 1.0, places=9)
        self.assertGreater(probabilities["home"], probabilities["away"])

        low = mapper(-50.0)
        self.assertGreater(low["away"], low["home"])

        neutral = mapper(0.0)
        self.assertGreaterEqual(neutral["draw"], mapper(60.0)["draw"])
        self.assertGreaterEqual(neutral["draw"], mapper(-60.0)["draw"])

    def test_fit_refuses_below_the_sample_gate(self):
        with self.assertRaisesRegex(InsufficientTrainingData, "below the mapping gate"):
            _fit(rows=_rows(count=40), minimum_training_rows=100)

    def test_fit_requires_chronological_kickoff_or_caller_order(self):
        ordered = _fit()
        train_period = ordered["training"]["train_period"]
        validation_period = ordered["training"]["validation_period"]
        self.assertLessEqual(train_period["end"], validation_period["start"])

        no_kickoff = [
            {"difference": row["difference"], "outcome": row["outcome"]}
            for row in _rows(count=120)
        ]
        mapping = _fit(rows=no_kickoff)
        self.assertEqual(mapping["training"]["chronological_input"], "caller_order")
        self.assertIsNone(mapping["training"]["train_period"])

    def test_mapping_hash_detects_tampering(self):
        tampered = copy.deepcopy(self.mapping)
        tampered["coefficients"]["home"]["z"] += 0.1
        with self.assertRaisesRegex(ProbabilityMappingError, "mapping_sha256"):
            validate_probability_mapping(tampered)

    def test_mapping_round_trip(self):
        mapping = self.mapping
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mapping.json"
            save_probability_mapping(mapping, path)
            loaded = load_probability_mapping(path)
        self.assertEqual(loaded["mapping_version"], mapping["mapping_version"])
        self.assertEqual(loaded["coefficients"], mapping["coefficients"])

    def test_mapper_reads_a_forecast_record(self):
        mapper = build_probability_mapper(self.mapping)
        probabilities = mapper({"component_difference": {"difference": 25.0}})
        self.assertAlmostEqual(sum(probabilities.values()), 1.0, places=9)
        self.assertEqual(mapper.mapping_version.startswith("pm:v1:"), True)

    def test_mapper_rejects_a_missing_difference(self):
        mapper = build_probability_mapper(self.mapping)
        with self.assertRaisesRegex(ProbabilityMappingError, "non-numeric"):
            mapper({"component_difference": {}})

    def test_mapping_matches_the_published_schema(self):
        import jsonschema
        schema = json.loads(
            (Path(__file__).resolve().parents[1] / "contracts" / "probability-mapping.v1.schema.json")
            .read_text(encoding="utf-8")
        )
        jsonschema.Draft202012Validator(schema).validate(self.mapping)

    def test_read_mapping_rows_supports_json_and_jsonl(self):
        rows = _rows(count=3)
        with tempfile.TemporaryDirectory() as directory:
            json_path = Path(directory) / "rows.json"
            jsonl_path = Path(directory) / "rows.jsonl"
            json_path.write_text(json.dumps({"rows": rows}), encoding="utf-8")
            jsonl_path.write_text(
                "\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8"
            )
            self.assertEqual(read_mapping_rows(json_path), rows)
            self.assertEqual(read_mapping_rows(jsonl_path), rows)

    def test_consumer_accepts_a_frozen_mapping(self):
        mapping = self.mapping
        package = json.loads(FIXTURE.read_text(encoding="utf-8"))
        record = consume_prediction_evidence_package(
            package,
            stage="early",
            predicted_at_utc="2026-11-30T12:00:00Z",
            expected_fixture_id=package["fixture"]["fixture_id"],
            probability_mapping=mapping,
        )
        self.assertEqual(record["mapping_version"], mapping["mapping_version"])
        self.assertNotEqual(record["status"], "BLOCKED")
        self.assertIsNotNone(record["probabilities"])
        self.assertAlmostEqual(sum(record["probabilities"].values()), 1.0, places=6)

    def test_consumer_rejects_both_mapper_and_mapping(self):
        mapping = self.mapping
        package = json.loads(FIXTURE.read_text(encoding="utf-8"))
        with self.assertRaisesRegex(PredictionEvidenceError, "either"):
            consume_prediction_evidence_package(
                package,
                stage="early",
                predicted_at_utc="2026-11-30T12:00:00Z",
                expected_fixture_id=package["fixture"]["fixture_id"],
                probability_mapper=lambda _evidence: {"home": 0.5, "draw": 0.25, "away": 0.25},
                probability_mapping=mapping,
            )


if __name__ == "__main__":
    unittest.main()
