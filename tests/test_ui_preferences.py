"""Preferences are per-session and never touch canonical data."""
from __future__ import annotations

import unittest

import ui_preferences as prefs


class FakeState(dict):
    pass


class FakeSt:
    def __init__(self):
        self.session_state = FakeState()


class RecentTests(unittest.TestCase):
    def test_a_viewed_fixture_moves_to_the_front_without_duplicating(self):
        st = FakeSt()
        prefs.record_fixture(st, "f1", "Arsenal vs Chelsea")
        prefs.record_fixture(st, "f2", "Liverpool vs Everton")
        prefs.record_fixture(st, "f1", "Arsenal vs Chelsea")
        self.assertEqual([item["fixture_id"] for item in prefs.recent_fixtures(st)], ["f1", "f2"])

    def test_the_list_is_capped(self):
        st = FakeSt()
        for index in range(12):
            prefs.record_fixture(st, f"f{index}", f"Fixture {index}", limit=4)
        self.assertEqual(len(prefs.recent_fixtures(st, limit=10)), 4)

    def test_a_blank_fixture_is_ignored(self):
        st = FakeSt()
        prefs.record_fixture(st, "", "")
        self.assertEqual(prefs.recent_fixtures(st), [])

    def test_destinations_are_deduplicated_and_ordered(self):
        st = FakeSt()
        for key in ("fixtures", "lab", "fixtures"):
            prefs.record_destination(st, key)
        self.assertEqual(prefs.recent_destinations(st), ["fixtures", "lab"])

    def test_a_bare_import_without_session_state_is_safe(self):
        class NoState:
            pass

        prefs.record_fixture(NoState(), "f1", "x")
        self.assertEqual(prefs.recent_fixtures(NoState()), [])
        self.assertEqual(prefs.recent_destinations(NoState()), [])


class FavouriteTests(unittest.TestCase):
    def test_a_favourite_toggles_and_reports_its_new_state(self):
        st = FakeSt()
        self.assertTrue(prefs.toggle_favourite(st, prefs.FAVOURITE_TEAMS, "Arsenal"))
        self.assertTrue(prefs.is_favourite(st, prefs.FAVOURITE_TEAMS, "Arsenal"))
        self.assertFalse(prefs.toggle_favourite(st, prefs.FAVOURITE_TEAMS, "Arsenal"))
        self.assertFalse(prefs.is_favourite(st, prefs.FAVOURITE_TEAMS, "Arsenal"))

    def test_an_unknown_bucket_is_refused(self):
        st = FakeSt()
        self.assertFalse(prefs.toggle_favourite(st, "of_unknown", "Arsenal"))
        self.assertEqual(prefs.favourites(st, "of_unknown"), [])


class SavedViewTests(unittest.TestCase):
    def test_a_saved_view_keeps_only_non_empty_filters(self):
        st = FakeSt()
        self.assertTrue(prefs.save_view(st, "Weekend", {"competition": "Premier League", "team": ""}))
        view = prefs.saved_views(st)[0]
        self.assertEqual(view["name"], "Weekend")
        self.assertEqual(view["params"], {"competition": "Premier League"})

    def test_a_blank_name_is_refused(self):
        st = FakeSt()
        self.assertFalse(prefs.save_view(st, "  ", {"team": "Arsenal"}))
        self.assertEqual(prefs.saved_views(st), [])

    def test_saving_the_same_name_replaces_it(self):
        st = FakeSt()
        prefs.save_view(st, "Weekend", {"team": "Arsenal"})
        prefs.save_view(st, "Weekend", {"team": "Chelsea"})
        self.assertEqual(len(prefs.saved_views(st)), 1)
        self.assertEqual(prefs.saved_views(st)[0]["params"], {"team": "Chelsea"})

    def test_the_query_string_is_stable_and_sorted(self):
        self.assertEqual(
            prefs.query_string({"team": "Arsenal", "period": "Upcoming", "from": ""}),
            "period=Upcoming&team=Arsenal",
        )


class OnboardingTests(unittest.TestCase):
    def test_onboarding_is_unseen_until_marked(self):
        st = FakeSt()
        self.assertFalse(prefs.onboarding_seen(st))
        prefs.mark_onboarding_seen(st)
        self.assertTrue(prefs.onboarding_seen(st))
