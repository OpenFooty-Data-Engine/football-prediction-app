"""Tests that the reviewed prediction policy bytes are pinned and drift-free."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from prediction_policy import (
    POLICY_PATH,
    PredictionPolicyError,
    policy_sha256,
    verify_policy_pin,
)

ENGINE_POLICY = (
    Path(__file__).resolve().parents[2]
    / "OpenFooty-Data-Engine"
    / "config"
    / "prediction_policy.v1.json"
)


class PredictionPolicyPinTests(unittest.TestCase):
    def test_policy_matches_the_reviewed_pin(self):
        verified = verify_policy_pin()
        self.assertEqual(verified["policy_version"], "pdf-minimum-v1")
        self.assertEqual(verified["sha256"], policy_sha256())

    def test_policy_matches_engine_copy_when_present(self):
        if not ENGINE_POLICY.is_file():
            self.skipTest("Engine checkout is not available beside the App.")
        self.assertEqual(
            POLICY_PATH.read_bytes(),
            ENGINE_POLICY.read_bytes(),
            "App and Engine prediction policy files have drifted.",
        )

    def test_pin_rejects_byte_drift(self):
        policy = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as directory:
            drifted = Path(directory) / "prediction_policy.v1.json"
            drifted.write_text(json.dumps(policy, indent=4) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(PredictionPolicyError, "does not match"):
                verify_policy_pin(drifted)


if __name__ == "__main__":
    unittest.main()
