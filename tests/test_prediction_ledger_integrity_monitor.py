"""Offline tests for the read-only prediction ledger integrity monitor."""
from __future__ import annotations

import contextlib
import io
import unittest
from unittest import mock

from prediction_ledger_integrity_monitor import (
    _read_only_connect,
    main,
    run_ledger_audit,
)


class _Cursor:
    def __init__(self, rows):
        self._rows = rows
        self.executed_sql = None

    def execute(self, sql):
        self.executed_sql = sql

    def fetchall(self):
        return self._rows

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


class _Connection:
    def __init__(self, rows):
        self._rows = rows

    def cursor(self):
        return _Cursor(self._rows)

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def connector(rows):
    return lambda database_url: _Connection(rows)


def record(record_id: str, **overrides) -> tuple:
    payload = {
        "record_id": record_id,
        "model_home_win": 45.0,
        "model_draw": 30.0,
        "model_away_win": 25.0,
    }
    payload.update(overrides)
    return (record_id, payload, "2026-12-01T00:00:00Z", "2026-12-01T00:00:00Z")


class LedgerAuditTests(unittest.TestCase):
    def test_clean_ledger_passes(self):
        result = run_ledger_audit(
            "postgres://example", connect=connector([record("a"), record("b")])
        )

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["checked_rows"], 2)
        self.assertEqual(result["violation_count"], 0)

    def test_record_id_mismatch_is_a_violation(self):
        row = ("a", dict(record("a")[1], record_id="other"), None, None)
        result = run_ledger_audit("postgres://example", connect=connector([row]))

        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["violations"][0]["code"], "record_id_mismatch")

    def test_non_object_payload_is_a_violation(self):
        result = run_ledger_audit(
            "postgres://example", connect=connector([("a", ["not", "an", "object"], None, None)])
        )

        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["violations"][0]["code"], "payload_not_object")

    def test_probability_sum_is_checked(self):
        result = run_ledger_audit(
            "postgres://example",
            connect=connector([record("a", model_home_win=10.0, model_draw=10.0, model_away_win=10.0)]),
        )

        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["violations"][0]["code"], "probability_sum")

    def test_duplicate_record_ids_are_reported(self):
        result = run_ledger_audit(
            "postgres://example", connect=connector([record("a"), record("a")])
        )

        codes = [violation["code"] for violation in result["violations"]]
        self.assertIn("duplicate_record_id", codes)

    def test_duplicate_fixture_stage_is_reported(self):
        rows = [
            record("a", fixture_id="fx-1", stage="early"),
            record("b", fixture_id="fx-1", stage="early"),
        ]
        result = run_ledger_audit("postgres://example", connect=connector(rows))
        codes = [violation["code"] for violation in result["violations"]]
        self.assertIn("duplicate_fixture_stage", codes)

    def test_missing_or_naive_kickoff_timestamp_is_reported(self):
        rows = [
            record(
                "a",
                fixture_id="fx-1",
                stage="early",
                predicted_at="2026-12-01T00:00:00Z",
                kickoff_at="2026-12-05 20:00:00",
            )
        ]
        result = run_ledger_audit("postgres://example", connect=connector(rows))
        codes = [violation["code"] for violation in result["violations"]]
        self.assertIn("missing_or_invalid_kickoff_timestamp", codes)

    def test_missing_prediction_timestamp_is_reported(self):
        rows = [
            record(
                "a",
                fixture_id="fx-1",
                stage="early",
                kickoff_at="2026-12-05T20:00:00Z",
            )
        ]
        result = run_ledger_audit("postgres://example", connect=connector(rows))
        codes = [violation["code"] for violation in result["violations"]]
        self.assertIn("missing_or_invalid_prediction_timestamp", codes)

    def test_post_kickoff_prediction_is_reported(self):
        rows = [
            record(
                "a",
                fixture_id="fx-1",
                stage="early",
                predicted_at="2026-12-05T20:00:00Z",
                kickoff_at="2026-12-05T20:00:00Z",
            )
        ]
        result = run_ledger_audit("postgres://example", connect=connector(rows))
        codes = [violation["code"] for violation in result["violations"]]
        self.assertIn("post_kickoff_prediction", codes)

    def test_unverified_completed_fixture_is_reported(self):
        rows = [
            record(
                "a",
                fixture_id="fx-1",
                stage="early",
                actual_home_goals=2,
                actual_away_goals=0,
            )
        ]
        result = run_ledger_audit("postgres://example", connect=connector(rows))
        codes = [violation["code"] for violation in result["violations"]]
        self.assertIn("unverified_completed_fixture", codes)

    def test_superseded_row_does_not_create_duplicate_violation(self):
        rows = [
            record(
                "a",
                fixture_id="fx-1",
                stage="early",
                superseded_by_record_id="b",
            ),
            record("b", fixture_id="fx-1", stage="early"),
        ]
        result = run_ledger_audit("postgres://example", connect=connector(rows))
        codes = [violation["code"] for violation in result["violations"]]
        self.assertNotIn("duplicate_fixture_stage", codes)

    def test_database_failure_fails_closed(self):
        def failing_connect(database_url):
            raise RuntimeError("connection refused")

        result = run_ledger_audit("postgres://example", connect=failing_connect)

        self.assertEqual(result["status"], "failed_closed")
        self.assertIn("connection refused", result["error"])

    def test_missing_database_url_fails_closed(self):
        result = run_ledger_audit("")

        self.assertEqual(result["status"], "failed_closed")
        self.assertIn("DATABASE_URL is required", result["error"])

    def test_default_connection_is_read_only(self):
        with mock.patch("psycopg.connect") as connect:
            _read_only_connect("postgres://example")

        connect.assert_called_once()
        kwargs = connect.call_args.kwargs
        self.assertEqual(kwargs["connect_timeout"], 10)
        self.assertIn("default_transaction_read_only=on", kwargs["options"])

    def test_main_reports_not_configured_without_credentials(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main({}), 0)

    def test_main_exits_non_zero_on_violations(self):
        with contextlib.redirect_stdout(io.StringIO()):
            code = main(
                {"DATABASE_URL": "postgres://example"},
                connect=connector([record("a", model_home_win=90.0)]),
            )

        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
