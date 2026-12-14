"""Tests for the prediction stage runner's mapping resolution."""
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "run_prediction_stage.py"
SPEC = importlib.util.spec_from_file_location("run_prediction_stage", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)


class RunPredictionStageTests(unittest.TestCase):
    def test_resolve_mapping_uses_the_stage_specific_file(self):
        with tempfile.TemporaryDirectory() as directory:
            mapping = {"mapping_version": "test-h7", "stage": "h7"}
            (Path(directory) / "mapping_h7.json").write_text(
                json.dumps(mapping), encoding="utf-8"
            )
            resolved, path = MODULE.resolve_mapping(
                stage="early", mapping=None, mapping_dir=directory
            )
            self.assertEqual(resolved, mapping)
            self.assertEqual(path.name, "mapping_h7.json")

    def test_resolve_mapping_returns_none_when_no_frozen_mapping_exists(self):
        with tempfile.TemporaryDirectory() as directory:
            resolved, path = MODULE.resolve_mapping(
                stage="early", mapping=None, mapping_dir=directory
            )
            self.assertIsNone(resolved)
            self.assertIsNone(path)

    def test_explicit_missing_mapping_is_an_error(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(FileNotFoundError, "does not exist"):
                MODULE.resolve_mapping(
                    stage="early",
                    mapping=str(Path(directory) / "missing.json"),
                    mapping_dir=directory,
                )

    def test_ordered_mapping_with_a_different_configuration_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mapping_h7.json"
            path.write_text(
                json.dumps({
                    "mapping_schema_version": MODULE.MAPPING_SCHEMA_VERSION,
                    "configuration": {"train_fraction": 0.5},
                }),
                encoding="utf-8",
            )
            with mock.patch.object(MODULE, "validate_ordered_mapping"), mock.patch.object(
                MODULE, "mapping_matches_configuration", return_value=False
            ):
                with self.assertRaisesRegex(ValueError, "configuration"):
                    MODULE.resolve_mapping(
                        stage="early", mapping=None, mapping_dir=directory
                    )

    def test_main_passes_the_resolved_stage_mapping_to_the_consumer(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            package_path = root / "package.json"
            package_path.write_text("{}", encoding="utf-8")
            mapping = {"mapping_version": "test-h7", "stage": "h7"}
            (root / "mapping_h7.json").write_text(json.dumps(mapping), encoding="utf-8")
            captured = {}

            def fake_consume(_package, *, stage, predicted_at_utc, probability_mapping):
                captured["stage"] = stage
                captured["predicted_at_utc"] = predicted_at_utc
                captured["mapping"] = probability_mapping
                return {
                    "status": "LIMITED",
                    "fixture_id": "fixture-1",
                    "stage": stage,
                    "probabilities": {"home": 0.4, "draw": 0.3, "away": 0.3},
                    "model_version": "V1",
                    "mapping_version": "test-h7",
                    "mapping_sha256": "a" * 64,
                    "policy_version": "pdf-minimum-v1",
                    "flags": [],
                }

            argv = [
                "runner",
                "--package", str(package_path),
                "--stage", "early",
                "--predicted-at", "2026-12-01T10:00:00Z",
                "--store", str(root / "stages.sqlite3"),
                "--mapping-dir", str(root),
            ]
            with mock.patch.object(
                MODULE, "consume_prediction_evidence_package", side_effect=fake_consume
            ), mock.patch.object(MODULE, "save_prediction_stage") as save, mock.patch.object(
                MODULE, "verify_stage_chain", return_value={"record_count": 1}
            ), mock.patch.object(sys, "argv", argv):
                self.assertEqual(MODULE.main(), 0)

            self.assertEqual(captured["stage"], "early")
            self.assertEqual(captured["mapping"], mapping)
            save.assert_called_once()


if __name__ == "__main__":
    unittest.main()
