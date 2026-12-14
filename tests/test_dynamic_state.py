import copy
import json
import tempfile
import unittest
from pathlib import Path

from dynamic_state import (
    DynamicStateError,
    comparison_block,
    load_dynamic_state,
    strength_difference,
    team_strength,
    validate_state,
)


def _snapshot() -> dict:
    payload = {
        "state_version": "dynamic-team-strength-v1",
        "updated_at_utc": "2026-12-14T08:39:33Z",
        "league_mu": 0.25,
        "league_variance": 0.01,
        "home_advantage": 0.2,
        "home_variance": 0.01,
        "teams": {
            "H": {
                "attack": 0.4,
                "defense": 0.1,
                "attack_variance": 0.05,
                "defense_variance": 0.05,
                "matches": 12,
                "updated_at_utc": "2026-12-14T08:39:33Z",
            },
            "A": {
                "attack": -0.2,
                "defense": -0.3,
                "attack_variance": 0.05,
                "defense_variance": 0.05,
                "matches": 12,
                "updated_at_utc": "2026-12-14T08:39:33Z",
            },
        },
        "updates": [],
    }
    from dynamic_state import _snapshot_hash

    payload["snapshot_sha256"] = _snapshot_hash(payload)
    return payload


def _write(tmp: str, snapshot: dict) -> Path:
    path = Path(tmp) / "dynamic-team-strength.json"
    path.write_text(json.dumps(snapshot), encoding="utf-8")
    return path


class DynamicStateTests(unittest.TestCase):
    def test_load_and_validate_a_fresh_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _write(tmp, _snapshot())
            state = load_dynamic_state(path)
            validation = validate_state(state, now_utc="2026-12-14T10:00:00Z")
            self.assertTrue(validation["valid"])
            self.assertEqual(validation["teams"], 2)
            self.assertLess(validation["age_hours"], 2)

    def test_tampered_content_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            snapshot = _snapshot()
            snapshot["teams"]["H"]["attack"] = 2.0
            path = _write(tmp, snapshot)
            with self.assertRaises(DynamicStateError):
                load_dynamic_state(path)

    def test_unsupported_version_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            snapshot = _snapshot()
            snapshot["state_version"] = "dynamic-team-strength-v0"
            path = _write(tmp, snapshot)
            with self.assertRaises(DynamicStateError):
                load_dynamic_state(path)

    def test_stale_state_is_flagged(self):
        state = _snapshot()
        validation = validate_state(state, now_utc="2026-12-20T00:00:00Z", max_age_hours=72)
        self.assertFalse(validation["valid"])
        self.assertIn("state_stale", validation["issues"])

    def test_high_uncertainty_is_flagged(self):
        state = copy.deepcopy(_snapshot())
        state["teams"]["H"]["attack_variance"] = 0.9
        validation = validate_state(state, now_utc="2026-12-14T10:00:00Z")
        self.assertIn("high_attack_uncertainty:H", validation["issues"])

    def test_team_strength_and_difference(self):
        state = _snapshot()
        home = team_strength(state, "H")
        self.assertEqual(home["attack"], 0.4)
        difference = strength_difference(state, "H", "A")
        self.assertAlmostEqual(difference["difference"], 1.2, places=6)
        self.assertGreater(difference["uncertainty"], 0)
        self.assertIsNone(team_strength(state, "missing"))

    def test_comparison_preserves_the_static_forecast(self):
        state = _snapshot()
        block = comparison_block(
            state, home_team_id="H", away_team_id="A", static_difference=0.6,
            now_utc="2026-12-14T10:00:00Z",
        )
        self.assertFalse(block["activated"])
        self.assertEqual(block["static_difference"], 0.6)
        self.assertIn("dynamic", block)
        self.assertTrue(block["validation"]["valid"])


if __name__ == "__main__":
    unittest.main()
