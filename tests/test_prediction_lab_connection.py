"""The Prediction Lab must name its own database, never the canonical one.

Pointing the Lab at the canonical read-only URL would put forecast stages in the
wrong database, and the operator-facing message is where that mistake starts.
"""
from __future__ import annotations

import unittest
from pathlib import Path

import prediction_lab_data as lab

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "pages" / "2_Prediction_Lab.py"
CANONICAL = "OPENFOOTY_APP_READONLY_DATABASE_URL"


class ResolutionOrderTests(unittest.TestCase):
    def test_the_environment_variable_wins(self):
        url = lab.resolve_database_url("postgresql://env/lab", "postgresql://secret/lab")

        self.assertEqual(url, "postgresql://env/lab")

    def test_the_secret_is_used_when_the_environment_is_empty(self):
        url = lab.resolve_database_url("", "postgresql://secret/lab")

        self.assertEqual(url, "postgresql://secret/lab")

    def test_the_legacy_secret_is_the_last_fallback(self):
        url = lab.resolve_database_url("", "", "postgresql://legacy/lab")

        self.assertEqual(url, "postgresql://legacy/lab")

    def test_no_configuration_resolves_to_empty(self):
        self.assertEqual(lab.resolve_database_url("", None, "  "), "")


class ConnectionSourceTests(unittest.TestCase):
    def test_the_supplying_name_is_reported(self):
        source = lab.connection_source(
            ("OPENFOOTY_PREDICTION_DATABASE_URL (environment)", ""),
            ("DATABASE_URL (secrets)", "postgresql://legacy/lab"),
        )

        self.assertEqual(source, "DATABASE_URL (secrets)")

    def test_no_source_is_reported_when_nothing_is_configured(self):
        self.assertEqual(lab.connection_source(("x", ""), ("y", None)), "")


class ConnectionStateTests(unittest.TestCase):
    def test_every_state_has_operator_text(self):
        for state in (
            lab.CONNECTION_MISSING,
            lab.CONNECTION_INVALID,
            lab.CONNECTION_UNAUTHORISED,
            lab.CONNECTION_UNAVAILABLE,
            lab.CONNECTION_SCHEMA,
        ):
            text = lab.connection_message(state)
            self.assertTrue(text and text[0].isupper(), state)

    def test_the_messages_never_carry_a_credential(self):
        for state in (
            lab.CONNECTION_MISSING,
            lab.CONNECTION_INVALID,
            lab.CONNECTION_UNAUTHORISED,
            lab.CONNECTION_UNAVAILABLE,
            lab.CONNECTION_SCHEMA,
        ):
            text = lab.connection_message(state).lower()
            for forbidden in ("postgres", "password=", "://", "@"):
                self.assertNotIn(forbidden, text, state)

    def test_an_authentication_failure_is_not_reported_as_empty_history(self):
        error = Exception("password authentication failed for user 'app'")

        self.assertEqual(lab.classify_connection_error(error), lab.CONNECTION_UNAUTHORISED)
        self.assertIn("configuration fault", lab.connection_message(lab.CONNECTION_UNAUTHORISED))

    def test_a_missing_relation_is_a_schema_mismatch(self):
        class UndefinedTable(Exception):
            pass

        self.assertEqual(
            lab.classify_connection_error(UndefinedTable("relation does not exist")),
            lab.CONNECTION_SCHEMA,
        )

    def test_an_invalid_dsn_is_a_configuration_fault(self):
        self.assertEqual(
            lab.classify_connection_error(ValueError("invalid dsn: missing '='")),
            lab.CONNECTION_INVALID,
        )

    def test_an_unreachable_host_is_an_availability_fault(self):
        class OperationalError(Exception):
            pass

        self.assertEqual(
            lab.classify_connection_error(OperationalError("connection refused")),
            lab.CONNECTION_UNAVAILABLE,
        )


class PageWordingTests(unittest.TestCase):
    def test_the_page_names_the_prediction_lab_variable(self):
        text = PAGE.read_text(encoding="utf-8")

        self.assertIn("LAB_DATABASE_URL_ENV", text)
        self.assertNotIn('"OPENFOOTY_APP_READONLY_DATABASE_URL"', text)

    def test_the_page_never_names_the_canonical_database(self):
        text = PAGE.read_text(encoding="utf-8")

        self.assertNotIn(CANONICAL, text, "the Lab must not be pointed at the canonical database")

    def test_the_lab_variable_matches_the_documented_name(self):
        self.assertEqual(lab.LAB_DATABASE_URL_ENV, "OPENFOOTY_PREDICTION_DATABASE_URL")
        self.assertEqual(lab.LAB_LEGACY_SECRET_NAME, "DATABASE_URL")


if __name__ == "__main__":
    unittest.main()
