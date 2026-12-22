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
from utc_time import StrictUtcError, as_utc, strict_utc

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


class SharedStrictParserTests(unittest.TestCase):
    """One implementation now backs every strict parser in the contract layer.

    Seven modules used to carry their own copy of the ``endswith("Z")`` idiom.
    The copies had already drifted: one leaked a bare ``ValueError`` from
    ``fromisoformat`` with no field name. These tests pin the shared rule.
    """

    def test_a_zulu_timestamp_is_accepted(self):
        self.assertEqual(strict_utc(AWARE, field="kickoff"), EXPECTED)

    def test_an_offset_is_rejected_rather_than_rewritten(self):
        with self.assertRaises(StrictUtcError) as raised:
            strict_utc("2026-12-05T21:00:00+01:00", field="kickoff")
        self.assertEqual(raised.exception.reason, StrictUtcError.NOT_EXPLICIT)

    def test_a_missing_zone_is_rejected(self):
        with self.assertRaises(StrictUtcError) as raised:
            strict_utc(NAIVE, field="kickoff")
        self.assertEqual(raised.exception.reason, StrictUtcError.NOT_EXPLICIT)

    def test_a_malformed_zulu_value_is_distinguished_from_a_missing_zone(self):
        with self.assertRaises(StrictUtcError) as raised:
            strict_utc("not-a-dateZ", field="kickoff")
        self.assertEqual(raised.exception.reason, StrictUtcError.MALFORMED)

    def test_non_strings_are_rejected(self):
        for value in (None, 0, True, [], {}):
            with self.assertRaises(StrictUtcError, msg=repr(value)):
                strict_utc(value, field="kickoff")

    def test_the_field_name_reaches_every_caller(self):
        with self.assertRaises(StrictUtcError) as raised:
            strict_utc(NAIVE, field="reviewed_at")
        self.assertEqual(raised.exception.field, "reviewed_at")

    def test_the_contract_parsers_agree_on_every_rejection(self):
        from openfooty_contract import OpenFootyContractError, _utc_timestamp
        from openfooty_readiness import _parse_utc as readiness_parse
        from openfooty_sos_freshness import (
            OpenFootySoSFreshnessError,
            _parse_utc as sos_parse,
        )

        for value in (NAIVE, "not-a-dateZ", "   ", None):
            with self.assertRaises(OpenFootyContractError, msg=repr(value)):
                _utc_timestamp(value, "ts")
            with self.assertRaises(ValueError, msg=repr(value)):
                readiness_parse(value)
            with self.assertRaises(OpenFootySoSFreshnessError, msg=repr(value)):
                sos_parse(value, "ts")
