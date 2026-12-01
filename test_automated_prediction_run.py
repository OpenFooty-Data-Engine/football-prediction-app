import unittest

from automated_prediction_run import resolve_fixture_option, resolve_option


class AutomatedPredictionRunTests(unittest.TestCase):
    def test_exact_display_option_is_preferred(self):
        self.assertEqual(
            resolve_option(["Premier League — England", "La Liga — Spain"], "Premier League — England", "competition"),
            "Premier League — England",
        )

    def test_unique_name_prefix_resolves_display_label(self):
        self.assertEqual(
            resolve_option(["Premier League — England", "La Liga — Spain"], "Premier League", "competition"),
            "Premier League — England",
        )

    def test_ambiguous_name_requires_full_display_label(self):
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            resolve_option(["Premier League — England", "Premier League — India"], "Premier League", "competition")

    def test_missing_option_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "was not returned"):
            resolve_option(["Premier League — England"], "Bundesliga", "competition")

    def test_auto_fixture_selection_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Automatic fixture selection is disabled"):
            resolve_fixture_option(
                ["Fulham vs Brighton · Sat 05 Dec 15:00 UTC", "Arsenal vs Chelsea · Sun 06 Dec 16:00 UTC"],
                "AUTO",
                "AUTO",
            )

    def test_exact_fixture_pair_resolves_full_picker_label(self):
        self.assertEqual(
            resolve_fixture_option(
                ["Fulham vs Brighton · Sat 05 Dec 15:00 UTC · Premier League · 123"],
                "Fulham",
                "Brighton",
            ),
            "Fulham vs Brighton · Sat 05 Dec 15:00 UTC · Premier League · 123",
        )

    def test_auto_is_rejected_even_when_only_one_side_uses_it(self):
        with self.assertRaisesRegex(ValueError, "Automatic fixture selection is disabled"):
            resolve_fixture_option(["Fulham vs Brighton · Sat 05 Dec"], "AUTO", "Brighton")

    def test_missing_home_or_away_selection_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "explicitly selected"):
            resolve_fixture_option(["Fulham vs Brighton · Sat 05 Dec"], "", "Brighton")

    def test_empty_fixture_picker_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "no selectable fixtures"):
            resolve_fixture_option([], "AUTO", "AUTO")

    def test_empty_selection_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "required"):
            resolve_option(["Arsenal", "Chelsea"], "", "home team")


if __name__ == "__main__":
    unittest.main()
