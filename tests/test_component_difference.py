from __future__ import annotations

import unittest

from engine import component_difference


def _team(name, *, goals_for, goals_against, venue_rating, availability, tactical=60):
    return {
        "name": name,
        "matches": [
            {
                "goals_for": goals_for,
                "goals_against": goals_against,
                "opponent_strength": 70,
            }
            for _ in range(10)
        ],
        "home_rating": venue_rating if name == "Home" else None,
        "away_rating": venue_rating if name == "Away" else None,
        "player_availability": availability,
        "playing_style": tactical,
        "defensive_structure": tactical,
        "attacking_approach": tactical,
        "tactical_compatibility": tactical,
    }


def _pair(*, home_availability=80, away_availability=60):
    home = _team(
        "Home", goals_for=2, goals_against=0, venue_rating=80,
        availability=home_availability, tactical=70,
    )
    away = _team(
        "Away", goals_for=1, goals_against=1, venue_rating=60,
        availability=away_availability, tactical=50,
    )
    return home, away


class ComponentDifferenceTests(unittest.TestCase):
    def test_all_components_present_uses_full_weight(self):
        home, away = _pair()
        result = component_difference(home, away)
        self.assertTrue(result["availability_included"])
        self.assertEqual(result["weight_total_used"], 1.0)
        self.assertFalse(result["weights_redistributed"])
        self.assertEqual(result["missing_components"], [])
        self.assertAlmostEqual(result["terms"]["player_availability"], 1.0)
        self.assertGreater(result["difference"], 0)

    def test_unknown_availability_is_dropped_without_rescaling(self):
        home, away = _pair(home_availability=None, away_availability=None)
        with_availability = component_difference(*_pair())
        result = component_difference(home, away)
        self.assertFalse(result["availability_included"])
        self.assertIsNone(result["terms"]["player_availability"])
        self.assertEqual(result["weight_total_used"], 0.95)
        self.assertFalse(result["weights_redistributed"])
        # Dropping the 5% term removes exactly that term; the other weights are
        # untouched, so the difference falls by the availability contribution.
        self.assertAlmostEqual(
            result["difference"], with_availability["difference"] - 1.0
        )

    def test_explicit_availability_unknown_override_excludes_term(self):
        home, away = _pair()
        result = component_difference(home, away, availability_known=False)
        self.assertFalse(result["availability_included"])
        self.assertEqual(result["weight_total_used"], 0.95)

    def test_missing_component_is_reported_and_not_redistributed(self):
        home, away = _pair()
        for match in home["matches"]:
            match.pop("opponent_strength")
        result = component_difference(home, away)
        self.assertIn("strength_of_schedule", result["missing_components"])
        self.assertFalse(result["weights_redistributed"])
        self.assertAlmostEqual(result["weight_total_used"], 0.85)


if __name__ == "__main__":
    unittest.main()
