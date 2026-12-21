"""Path containment tests for the Prediction Lab data sources."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from prediction_lab_data import DATA_DIR, PredictionLabPathError, resolve_data_path


class PredictionLabPathTests(unittest.TestCase):
    def test_data_relative_path_is_accepted(self):
        self.assertEqual(
            resolve_data_path("probability-mapping-v1.json"),
            (DATA_DIR / "probability-mapping-v1.json").resolve(),
        )

    def test_repo_relative_data_path_is_accepted(self):
        self.assertEqual(
            resolve_data_path("data/probability-mapping-v1.json"),
            (DATA_DIR / "probability-mapping-v1.json").resolve(),
        )

    def test_parent_traversal_is_rejected(self):
        with self.assertRaises(PredictionLabPathError):
            resolve_data_path("../README.md")

    def test_absolute_path_outside_data_is_rejected(self):
        with self.assertRaises(PredictionLabPathError):
            resolve_data_path("/etc/passwd")

    def test_symlink_outside_data_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            outside = Path(tmp) / "outside.json"
            outside.write_text("{}", encoding="utf-8")
            link = DATA_DIR / ".path-test-link.json"
            try:
                link.symlink_to(outside)
                with self.assertRaises(PredictionLabPathError):
                    resolve_data_path(link.name)
            finally:
                link.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
