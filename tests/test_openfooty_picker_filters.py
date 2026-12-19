"""Rendered-path tests for the catalogue filter controls."""
from __future__ import annotations

import copy
import unittest

from tests.test_openfooty_picker_ui import ready_catalogue, run_picker


def two_competition_catalogue() -> dict:
    catalogue = ready_catalogue()
    second = copy.deepcopy(catalogue["fixtures"][0])
    second.update(
        {
            "home_team_name": "Bayern Munchen",
            "away_team_name": "Dortmund",
            "competition_id": "bundesliga",
            "season_id": "20000000-0000-4000-8000-0000000000ff",
            "source_calendar_date": "2026-12-02",
            "selection_ready": False,
            "blockers": ["canonical identity review pending"],
        }
    )
    second["canonical_identity"] = {
        **second["canonical_identity"],
        "fixture_id": "20000000-0000-4000-8000-000000000002",
    }
    catalogue["fixtures"] = [catalogue["fixtures"][0], second]
    return catalogue


def search(app):
    return app.button(key="openfooty_catalogue_search_button").click().run()


def captions(app) -> str:
    return " ".join(str(item.value) for item in app.caption)


def infos(app) -> str:
    return " ".join(str(item.value) for item in app.info)


class CatalogueFilterTests(unittest.TestCase):
    def setUp(self):
        self.app = search(run_picker(two_competition_catalogue()))

    def test_every_fixture_is_shown_before_filtering(self):
        self.assertFalse(self.app.exception)
        self.assertIn("Showing 2 of 2 fixture(s)", captions(self.app))

    def test_competition_filter_narrows_the_table(self):
        app = self.app.selectbox(key="openfooty_catalogue_competition_filter").select(
            "bundesliga"
        ).run()

        self.assertIn("Showing 1 of 2 fixture(s)", captions(app))
        self.assertNotIn("Showing 2 of 2", captions(app))

    def test_team_filter_matches_the_away_team(self):
        app = self.app.text_input(key="openfooty_catalogue_team_filter").set_value(
            "dortmund"
        ).run()

        self.assertIn("Showing 1 of 2 fixture(s)", captions(app))

    def test_selectable_only_hides_blocked_fixtures(self):
        app = self.app.toggle(key="openfooty_catalogue_selectable_only").set_value(True).run()

        self.assertIn("Showing 1 of 2 fixture(s)", captions(app))

    def test_filtering_out_every_fixture_explains_how_to_reset(self):
        app = self.app.text_input(key="openfooty_catalogue_team_filter").set_value(
            "nobody"
        ).run()

        self.assertIn("No fixture matches these filters", infos(app))
        self.assertIn("Showing 0 of 2 fixture(s)", captions(app))

    def test_view_without_selectable_fixtures_says_so(self):
        app = self.app.selectbox(key="openfooty_catalogue_competition_filter").select(
            "bundesliga"
        ).run()

        self.assertIn("None of the fixtures in view are selectable yet", captions(app))

    def test_filters_survive_the_inspect_rerun(self):
        app = self.app.text_input(key="openfooty_catalogue_team_filter").set_value(
            "arsenal"
        ).run()
        app = app.button(key="openfooty_catalogue_inspect_button").click().run()

        self.assertFalse(app.exception)
        self.assertIn("Showing 1 of 2 fixture(s)", captions(app))


if __name__ == "__main__":
    unittest.main()
