"""The two-tier timestamp rule: display coerces, contract rejects.

Timestamps are parsed by hand in about forty places. The split is deliberate —
a page must render a dash where a stored forecast must refuse — so both halves
are pinned here. Merging one into the other would either crash a render or
silently reinterpret a forecast whose zone is unknown.
"""
from __future__ import annotations

import unittest
from datetime import UTC, datetime

from prediction_evidence_consumer import PredictionEvidenceError, _utc
from prediction_ledger_integrity_monitor import _timestamp
from prediction_stage_store import utc_moment
from utc_time import as_utc

NAIVE = "2026-12-05T20:00:00"
AWARE = "2026-12-05T20:00:00Z"
EXPECTED = datetime(2026, 12, 5, 20, 0, tzinfo=UTC)


class DisplayParsingCoercesTests(unittest.TestCase):
    def test_a_missing_offset_is_read_as_utc(self):
        self.assertEqual(as_utc(NAIVE), EXPECTED)

    def test_an_explicit_offset_is_honoured(self):
        self.assertEqual(as_utc("2026-12-05T21:00:00+01:00"), EXPECTED)

    def test_an_unparseable_value_becomes_none_instead_of_raising(self):
        for value in (None, "", "   ", "not a time", True):
            self.assertIsNone(as_utc(value), msg=repr(value))


class ContractParsingRejectsTests(unittest.TestCase):
    def test_the_stage_store_refuses_a_timestamp_without_a_zone(self):
        self.assertIsNone(utc_moment(NAIVE))

    def test_the_stage_store_accepts_a_zoned_timestamp(self):
        self.assertEqual(utc_moment(AWARE), EXPECTED)

    def test_the_ledger_monitor_refuses_a_timestamp_without_a_zone(self):
        self.assertIsNone(_timestamp(NAIVE))

    def test_the_evidence_consumer_raises_on_a_timestamp_without_a_zone(self):
        with self.assertRaises(PredictionEvidenceError):
            _utc(NAIVE, "predicted_at_utc")

    def test_the_evidence_consumer_accepts_a_zoned_timestamp(self):
        self.assertEqual(_utc(AWARE, "predicted_at_utc"), EXPECTED)


if __name__ == "__main__":
    unittest.main()
