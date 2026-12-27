"""Missing, unknown, unavailable, zero, conflicting and stale stay distinct."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import unittest

import ui_data_state as states


class CountTests(unittest.TestCase):
    def test_an_unreadable_source_is_unknown_not_zero(self):
        self.assertEqual(states.classify_count(0, known=False), states.UNKNOWN)

    def test_a_missing_value_is_missing(self):
        self.assertEqual(states.classify_count(None), states.MISSING)

    def test_a_reported_zero_is_a_verified_zero(self):
        self.assertEqual(states.classify_count(0), states.VERIFIED_ZERO)

    def test_a_positive_count_is_available(self):
        self.assertEqual(states.classify_count(4), states.AVAILABLE)

    def test_text_that_is_not_a_number_is_unknown(self):
        self.assertEqual(states.classify_count("many"), states.UNKNOWN)


class RowTests(unittest.TestCase):
    def test_no_rows_are_missing_but_an_unreadable_source_is_unknown(self):
        self.assertEqual(states.classify_rows([]), states.MISSING)
        self.assertEqual(states.classify_rows(None), states.MISSING)
        self.assertEqual(states.classify_rows([], known=False), states.UNKNOWN)

    def test_a_threshold_can_mark_a_partial_set(self):
        self.assertEqual(states.classify_rows([1], partial_below=2), states.PARTIAL)
        self.assertEqual(states.classify_rows([1, 2], partial_below=2), states.AVAILABLE)


class FreshnessTests(unittest.TestCase):
    def test_a_recent_timestamp_is_available(self):
        now = datetime(2026, 1, 10, 12, tzinfo=UTC)
        self.assertEqual(states.classify_freshness("2026-01-10T06:00:00Z", now=now), states.AVAILABLE)

    def test_an_old_timestamp_is_stale(self):
        now = datetime(2026, 1, 10, 12, tzinfo=UTC)
        old = (now - timedelta(hours=states.STALE_AFTER_HOURS + 1)).isoformat()
        self.assertEqual(states.classify_freshness(old, now=now), states.STALE)

    def test_a_missing_timestamp_is_missing_and_bad_text_is_unknown(self):
        self.assertEqual(states.classify_freshness(None), states.MISSING)
        self.assertEqual(states.classify_freshness("not a time"), states.UNKNOWN)

    def test_a_future_timestamp_is_not_called_fresh(self):
        now = datetime(2026, 1, 10, 12, tzinfo=UTC)
        self.assertEqual(states.classify_freshness("2026-01-12T00:00:00Z", now=now), states.UNKNOWN)


class ConflictAndSummaryTests(unittest.TestCase):
    def test_two_disagreeing_values_conflict(self):
        self.assertEqual(states.classify_conflict([2, 3]), states.CONFLICTING)

    def test_one_value_is_available_and_none_is_missing(self):
        self.assertEqual(states.classify_conflict([2, 2]), states.AVAILABLE)
        self.assertEqual(states.classify_conflict([None, ""]), states.MISSING)

    def test_the_summary_reports_the_most_serious_state(self):
        self.assertEqual(
            states.worst([states.AVAILABLE, states.PARTIAL, states.CONFLICTING]),
            states.CONFLICTING,
        )
        self.assertEqual(states.worst([]), states.AVAILABLE)

    def test_every_state_has_a_label_and_a_meaning(self):
        for state in states.STATES:
            self.assertTrue(states.state_label(state))
            self.assertTrue(states.describe(state))
        self.assertEqual(len(states.legend_rows()), len(states.STATES))
