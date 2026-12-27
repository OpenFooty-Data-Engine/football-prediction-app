"""Bookmarkable filters and the inclusive date range."""
from __future__ import annotations

from datetime import UTC, date, datetime

import unittest

import ui_shared
from fixture_windows import UPCOMING_WINDOW_DAYS


class FakeQuery(dict):
    pass


class FakeSt:
    def __init__(self):
        self.query_params = FakeQuery()


NOW = datetime(2026, 1, 10, 12, tzinfo=UTC)
ROWS = [
    {"fixture_id": "before", "home_team": "A", "away_team": "B",
     "kickoff_utc": "2026-01-09T23:00:00Z"},
    {"fixture_id": "start", "home_team": "C", "away_team": "D",
     "kickoff_utc": "2026-01-10T08:00:00Z"},
    {"fixture_id": "end", "home_team": "E", "away_team": "F",
     "kickoff_utc": "2026-01-12T22:00:00Z"},
    {"fixture_id": "after", "home_team": "G", "away_team": "H",
     "kickoff_utc": "2026-01-13T00:00:00Z"},
    {"fixture_id": "undated", "home_team": "I", "away_team": "J", "kickoff_utc": None},
]


class DateRangeTests(unittest.TestCase):
    def test_both_bounds_are_inclusive(self):
        visible = ui_shared.filter_rows(
            ROWS, from_date=date(2026, 1, 10), to_date=date(2026, 1, 12)
        )
        self.assertEqual([row["fixture_id"] for row in visible], ["start", "end"])

    def test_one_bound_still_applies(self):
        self.assertEqual(
            [row["fixture_id"] for row in ui_shared.filter_rows(ROWS, to_date=date(2026, 1, 9))],
            ["before"],
        )

    def test_a_date_range_excludes_undated_rows(self):
        visible = ui_shared.filter_rows(ROWS, from_date=date(2026, 1, 1))
        self.assertNotIn("undated", [row["fixture_id"] for row in visible])

    def test_the_date_range_combines_with_the_upcoming_window(self):
        visible = ui_shared.filter_rows(
            ROWS, period=ui_shared.PERIOD_UPCOMING, now=NOW, to_date=date(2026, 1, 12)
        )
        # "start" has already kicked off at NOW, so the window excludes it; the
        # date bound then excludes nothing else inside the window.
        self.assertEqual([row["fixture_id"] for row in visible], ["end"])

    def test_the_upcoming_window_is_still_seven_days(self):
        self.assertEqual(UPCOMING_WINDOW_DAYS, 7)


class QueryParamTests(unittest.TestCase):
    def test_parse_query_date_accepts_iso_and_rejects_junk(self):
        self.assertEqual(ui_shared.parse_query_date("2026-01-10"), date(2026, 1, 10))
        self.assertIsNone(ui_shared.parse_query_date("10/01/2026"))
        self.assertIsNone(ui_shared.parse_query_date(""))

    def test_initial_index_falls_back_to_the_default(self):
        self.assertEqual(ui_shared.initial_index(["a", "b"], "b"), 1)
        self.assertEqual(ui_shared.initial_index(["a", "b"], "zzz", default=0), 0)

    def test_query_value_reads_the_first_repeated_parameter(self):
        st = FakeSt()
        st.query_params["team"] = ["Arsenal", "Chelsea"]
        self.assertEqual(ui_shared.query_value(st, "team"), "Arsenal")
        self.assertEqual(ui_shared.query_value(st, "missing", "fallback"), "fallback")

    def test_publish_query_writes_filters_and_drops_defaults(self):
        st = FakeSt()
        ui_shared.publish_query(
            st,
            {"team": "Arsenal", "period": "", "sort": "Kickoff, earliest first"},
            defaults={"sort": "Kickoff, earliest first"},
        )
        self.assertEqual(dict(st.query_params), {"team": "Arsenal"})

    def test_publish_query_removes_a_parameter_that_became_a_default(self):
        st = FakeSt()
        st.query_params["team"] = "Arsenal"
        ui_shared.publish_query(st, {"team": ""})
        self.assertNotIn("team", st.query_params)

    def test_a_date_bounds_caption_names_what_is_applied(self):
        self.assertEqual(
            ui_shared.date_bounds_text(date(2026, 1, 1), date(2026, 1, 7)),
            "kick-off 2026-01-01 to 2026-01-07",
        )
        self.assertEqual(ui_shared.date_bounds_text(None, None), "")
