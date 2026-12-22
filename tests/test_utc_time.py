"""One UTC rule for the UI: naive input must never raise mid-render."""
from __future__ import annotations

import importlib.util
import sys
import unittest
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

import openfooty_neon_picker_ui as picker
from utc_time import as_utc

ROOT = Path(__file__).resolve().parent.parent


def _load_page(name: str, relative: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class AsUtcTests(unittest.TestCase):
    def test_z_suffix_and_offset_spellings_agree(self):
        expected = datetime(2026, 12, 5, 20, 0, tzinfo=UTC)

        self.assertEqual(as_utc("2026-12-05T20:00:00Z"), expected)
        self.assertEqual(as_utc("2026-12-05T20:00:00+00:00"), expected)
        self.assertEqual(as_utc("2026-12-05T21:00:00+01:00"), expected)

    def test_naive_input_is_read_as_utc_rather_than_returned_naive(self):
        moment = as_utc("2026-12-05T20:00:00")

        self.assertIsNotNone(moment)
        self.assertEqual(moment.tzinfo, UTC)

    def test_naive_datetime_and_timestamp_become_aware(self):
        self.assertEqual(as_utc(datetime(2026, 12, 5, 20, 0)).tzinfo, UTC)
        self.assertEqual(as_utc(pd.Timestamp("2026-12-05T20:00:00")).tzinfo, UTC)

    def test_aware_datetime_is_normalised_to_utc(self):
        moment = as_utc(datetime(2026, 12, 5, 21, 0, tzinfo=timezone(timedelta(hours=1))))

        self.assertEqual(moment, datetime(2026, 12, 5, 20, 0, tzinfo=UTC))

    def test_blank_garbage_and_missing_values_have_no_moment(self):
        for value in (None, "", "   ", "not a time", True):
            self.assertIsNone(as_utc(value), msg=repr(value))


class PredictionLabDateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = _load_page("page2_utc_test", "pages/2_Prediction_Lab.py")

    def test_naive_kickoff_does_not_raise(self):
        self.assertIn(self.page._days_until("2026-12-05T20:00:00"), {"started", "unknown"})

    def test_unknown_values_report_unknown(self):
        self.assertEqual(self.page._days_until(None), "unknown")
        self.assertEqual(self.page._days_until("not a time"), "unknown")

    def test_future_aware_kickoff_is_measured_in_hours(self):
        future = (datetime.now(UTC) + timedelta(hours=5)).isoformat()

        self.assertIn("hours", self.page._days_until(future))


class PickerUpcomingFilterTests(unittest.TestCase):
    def test_naive_kickoffs_are_classified_without_raising(self):
        rows = [
            {"fixture_id": "future", "kickoff_utc": "2099-01-01T12:00:00"},
            {"fixture_id": "past", "kickoff_utc": "2000-01-01T12:00:00"},
            {"fixture_id": "garbage", "kickoff_utc": "not a time"},
            {"fixture_id": "missing", "kickoff_utc": None},
        ]

        visible = picker.visible_fixtures(rows, period="Upcoming")

        self.assertEqual([row["fixture_id"] for row in visible], ["future"])

    def test_aware_spellings_are_classified_the_same_way(self):
        rows = [
            {"fixture_id": "z", "kickoff_utc": "2099-01-01T12:00:00Z"},
            {"fixture_id": "offset", "kickoff_utc": "2099-01-01T13:00:00+01:00"},
        ]

        visible = picker.visible_fixtures(rows, period="Upcoming")

        self.assertEqual({row["fixture_id"] for row in visible}, {"z", "offset"})


if __name__ == "__main__":
    unittest.main()
