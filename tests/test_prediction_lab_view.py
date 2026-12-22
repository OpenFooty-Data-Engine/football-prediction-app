"""The Prediction Lab formatting helpers, tested without a Streamlit runtime."""
from __future__ import annotations

import unittest
from datetime import UTC, datetime

import prediction_lab_view as view


class PercentAndMetricTests(unittest.TestCase):
    def test_percent_keeps_one_decimal_and_a_missing_value_is_a_dash(self):
        self.assertEqual(view.percent(0.4567), "45.7%")
        self.assertEqual(view.percent(0), "0.0%")
        self.assertEqual(view.percent(None), view.DASH)

    def test_metric_appends_its_suffix_only_when_a_value_exists(self):
        self.assertEqual(view.metric(3, " pts"), "3 pts")
        self.assertEqual(view.metric(0), "0")
        self.assertEqual(view.metric(None, " pts"), view.DASH)

    def test_pp_delta_always_carries_a_sign(self):
        self.assertEqual(view.pp_delta(0.1234), "+12.3")
        self.assertEqual(view.pp_delta(-0.05), "-5.0")
        self.assertEqual(view.pp_delta(None), view.DASH)

    def test_fixed_respects_its_digit_count(self):
        self.assertEqual(view.fixed(1.23456, 2), "1.23")
        self.assertEqual(view.fixed(1.23456, 0, " x"), "1 x")
        self.assertEqual(view.fixed(None, 2), view.DASH)


class DaysUntilTests(unittest.TestCase):
    NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)

    def test_a_past_kickoff_reads_as_started(self):
        self.assertEqual(view.days_until("2026-12-15T11:00:00Z", now=self.NOW), "started")

    def test_under_two_days_is_reported_in_hours(self):
        self.assertEqual(view.days_until("2026-12-16T12:00:00Z", now=self.NOW), "24 hours")

    def test_beyond_two_days_is_reported_in_days(self):
        self.assertEqual(view.days_until("2026-12-20T12:00:00Z", now=self.NOW), "5.0 days")

    def test_a_naive_timestamp_is_read_as_utc_rather_than_raising(self):
        self.assertEqual(view.days_until("2026-12-20T12:00:00", now=self.NOW), "5.0 days")

    def test_unparseable_values_report_unknown(self):
        for value in (None, "", "not a time", True):
            self.assertEqual(view.days_until(value, now=self.NOW), "unknown", msg=repr(value))


class FixtureLabelTests(unittest.TestCase):
    def test_team_names_win_over_the_identifier(self):
        records = [{"fixture_id": "abc123", "home_team": "Arsenal", "away_team": "Chelsea"}]

        self.assertEqual(view.fixture_label(records, "abc123"), "Arsenal vs Chelsea")

    def test_a_record_without_teams_falls_back_to_the_kickoff_date(self):
        records = [{"fixture_id": "abc123", "kickoff_at_utc": "2026-12-20T15:00:00Z"}]

        self.assertEqual(view.fixture_label(records, "abc123"), "abc123 · 2026-12-20")

    def test_a_missing_record_falls_back_to_the_short_identifier(self):
        self.assertEqual(view.fixture_label([], "abcdefghij"), "abcdefgh")


class SafeErrorTests(unittest.TestCase):
    def test_only_the_class_name_survives(self):
        error = RuntimeError("password=hunter2 host=db.internal connection refused")

        self.assertEqual(view.safe_error(error), "RuntimeError")


if __name__ == "__main__":
    unittest.main()
