from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from engine import component_difference
from player_availability import (
    availability_difference,
    availability_from_sums,
    player_importance,
    resolve_side_availability,
    score_availability,
)

AS_OF = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)


def _side(published, players):
    return {"as_of_utc": published.isoformat().replace("+00:00", "Z"), "players": players}


def _player(status="in_xi", minutes=900, **extra):
    return {"player_id": extra.pop("player_id", "p"), "status": status, "minutes_last_ten": minutes, **extra}


def _team(name, *, availability=None, tactical=60):
    return {
        "name": name,
        "matches": [
            {"goals_for": 2, "goals_against": 0, "opponent_strength": 70}
            for _ in range(10)
        ],
        "home_rating": 80 if name == "Home" else None,
        "away_rating": 60 if name == "Away" else None,
        "player_availability": availability,
        "playing_style": tactical,
        "defensive_structure": tactical,
        "attacking_approach": tactical,
        "tactical_compatibility": tactical,
    }


class WorkedExampleTests(unittest.TestCase):
    def test_document_worked_examples(self):
        self.assertEqual(availability_from_sums(1.20, 11.00), 89.1)
        self.assertEqual(availability_from_sums(1.50, 11.00), 86.4)
        self.assertEqual(availability_from_sums(0.0, 11.00), 100.0)
        self.assertEqual(availability_from_sums(11.00, 11.00), 0.0)

    def test_importance_is_the_share_of_minutes(self):
        self.assertEqual(player_importance(900), 1.0)
        self.assertEqual(player_importance(450), 0.5)
        self.assertEqual(player_importance(0), 0.0)
        with self.assertRaises(ValueError):
            player_importance(901)
        with self.assertRaises(ValueError):
            player_importance(-1)


class ScoreAvailabilityTests(unittest.TestCase):
    def test_full_xi_is_100(self):
        players = [_player("in_xi", player_id=f"p{i}") for i in range(11)]
        self.assertEqual(score_availability(players)["availability"], 100.0)

    def test_whole_squad_out_is_zero(self):
        players = [_player("ruled_out", player_id=f"p{i}") for i in range(11)]
        self.assertEqual(score_availability(players)["availability"], 0.0)

    def test_p_miss_table(self):
        players = [
            _player("doubtful", player_id="a"),
            _player("probable", player_id="b"),
            _player("starter_on_bench", player_id="c"),
        ]
        self.assertEqual(score_availability(players)["availability"], 66.7)

    def test_unverified_rumour_is_zero_with_a_flag(self):
        result = score_availability([_player("unverified_rumour", player_id="a")])
        self.assertEqual(result["availability"], 100.0)
        self.assertIn("UNVERIFIED_RUMOUR:a", result["flags"])

    def test_unknown_status_is_rejected(self):
        with self.assertRaises(ValueError):
            score_availability([_player("maybe")])

    def test_v2_multipliers(self):
        players = [
            _player("ruled_out", player_id="gk", is_goalkeeper=True),
            _player("ruled_out", player_id="key"),
            _player("in_xi", player_id="squad"),
        ]
        self.assertEqual(score_availability(players)["availability"], 33.3)
        self.assertEqual(
            score_availability(players, version="V2", key_players=["key"])["availability"],
            26.7,
        )


class ThreeBranchTests(unittest.TestCase):
    def test_both_sides_fresh_is_computed(self):
        home = _side(AS_OF - timedelta(hours=24), [_player("in_xi")])
        away = _side(AS_OF - timedelta(hours=24), [_player("ruled_out")])
        result = availability_difference(home, away, as_of_utc=AS_OF.isoformat())
        self.assertEqual(result["basis"], "computed")
        self.assertAlmostEqual(result["term"], 0.05 * 100.0)
        self.assertEqual(result["flags"], [])

    def test_one_side_missing_uses_the_league_average(self):
        home = _side(AS_OF - timedelta(hours=24), [_player("in_xi")])
        result = availability_difference(home, None, as_of_utc=AS_OF.isoformat())
        self.assertEqual(result["basis"], "imputed")
        self.assertIn("away:IMPUTED", result["flags"])
        self.assertAlmostEqual(result["term"], 0.05 * 10.0)

    def test_neither_side_has_news_is_zero_with_flag(self):
        result = availability_difference(None, None, as_of_utc=AS_OF.isoformat())
        self.assertEqual(result["basis"], "unknown_both")
        self.assertEqual(result["term"], 0.0)
        self.assertEqual(result["flags"], ["UNKNOWN_BOTH"])

    def test_stale_news_counts_as_missing(self):
        home = _side(AS_OF - timedelta(hours=100), [_player("in_xi")])
        side = resolve_side_availability(home, as_of_utc=AS_OF.isoformat())
        self.assertEqual(side["basis"], "stale")
        self.assertIn("STALE", side["flags"])

    def test_invalid_players_are_flagged(self):
        home = _side(AS_OF - timedelta(hours=1), [_player("nope")])
        side = resolve_side_availability(home, as_of_utc=AS_OF.isoformat())
        self.assertEqual(side["basis"], "invalid")
        self.assertIn("INVALID_AVAILABILITY", side["flags"])


class ComponentDifferenceThreeBranchTests(unittest.TestCase):
    def test_both_fresh_include_a_computed_term(self):
        availability = {
            "as_of_utc": AS_OF.isoformat(),
            "home": _side(AS_OF - timedelta(hours=24), [_player("in_xi")]),
            "away": _side(AS_OF - timedelta(hours=24), [_player("ruled_out")]),
        }
        result = component_difference(_team("Home"), _team("Away"), availability=availability)
        self.assertEqual(result["availability_basis"], "computed")
        self.assertAlmostEqual(result["terms"]["player_availability"], 5.0)
        self.assertEqual(result["availability_flags"], [])
        self.assertEqual(result["weight_total_used"], 1.0)

    def test_one_side_missing_is_flagged_imputed(self):
        availability = {
            "as_of_utc": AS_OF.isoformat(),
            "home": _side(AS_OF - timedelta(hours=24), [_player("in_xi")]),
            "away": None,
        }
        result = component_difference(_team("Home"), _team("Away"), availability=availability)
        self.assertEqual(result["availability_basis"], "imputed")
        self.assertIn("away:IMPUTED", result["availability_flags"])
        self.assertAlmostEqual(result["terms"]["player_availability"], 0.5)

    def test_neither_side_has_news_keeps_a_zero_term(self):
        result = component_difference(
            _team("Home"),
            _team("Away"),
            availability={"as_of_utc": AS_OF.isoformat(), "home": None, "away": None},
        )
        self.assertEqual(result["terms"]["player_availability"], 0.0)
        self.assertEqual(result["availability_flags"], ["UNKNOWN_BOTH"])
        self.assertTrue(result["availability_included"])
        self.assertEqual(result["weight_total_used"], 1.0)

    def test_legacy_path_is_unchanged(self):
        result = component_difference(_team("Home", availability=80), _team("Away", availability=60))
        self.assertEqual(result["availability_basis"], "legacy")
        self.assertAlmostEqual(result["terms"]["player_availability"], 1.0)
        self.assertEqual(result["availability_flags"], [])


if __name__ == "__main__":
    unittest.main()
