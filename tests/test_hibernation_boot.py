"""WS3: hibernation-resilient boot + empty-vs-unavailable semantics.

Render Free may spin the app down; the app must boot with zero database
handshakes and must never conflate "the database is reachable and empty" with
"the database is unreachable".
"""
from __future__ import annotations

import os
import subprocess
import sys
import unittest
from unittest import mock

import psycopg

import database_connection
import database_session
import prediction_storage as storage

MODULES_TO_IMPORT = [
    "app",
    "database_connection",
    "database_session",
    "prediction_lab_data",
    "prediction_storage",
    "ui_shared",
]


class BootWithoutDatabaseTests(unittest.TestCase):
    def test_no_configured_urls_mean_lazy_empty_reads(self):
        with mock.patch.dict(
            "os.environ",
            {"DATABASE_URL": "", "OPENFOOTY_APP_READONLY_DATABASE_URL": "", "OPENFOOTY_PREDICTION_DATABASE_URL": ""},
            clear=False,
        ):
            self.assertEqual(database_connection.environment_database_url(), "")
            self.assertEqual(database_connection.environment_prediction_database_url(), "")

    def test_app_modules_import_without_any_database_settings(self):
        env = {key: value for key, value in os.environ.items() if not key.startswith("OPENFOOTY")}
        env.pop("DATABASE_URL", None)
        for module in MODULES_TO_IMPORT:
            result = subprocess.run(
                [sys.executable, "-c", f"import {module}"],
                cwd=os.path.dirname(database_connection.__file__),
                env=env,
                capture_output=True,
                text=True,
                timeout=90,
            )
            self.assertEqual(
                result.returncode,
                0,
                f"{module} must import without any DB configuration: {result.stderr[-500:]}",
            )


class EmptyVersusUnavailableTests(unittest.TestCase):
    def test_no_url_is_unconfigured_and_never_touches_the_network(self):
        touched: list[str] = []

        def failing_open(_url):
            touched.append("connect")
            raise AssertionError("an unconfigured store must not connect")

        state = storage.ledger_store_state("", connect_fn=failing_open)
        self.assertEqual(state["state"], storage.LEDGER_STATE_UNCONFIGURED)
        self.assertEqual(touched, [])

    @staticmethod
    def _fake_connection(cursor):
        connection = mock.MagicMock()
        connection.__enter__.return_value = connection
        connection.__exit__.return_value = False
        cursor_holder = mock.MagicMock()
        cursor_holder.__enter__.return_value = cursor
        connection.cursor.return_value = cursor_holder
        return connection

    def test_absent_table_state_is_distinct_from_unavailable(self):
        cursor = mock.MagicMock()
        cursor.execute.side_effect = psycopg.errors.UndefinedTable(
            "relation prediction_ledger does not exist"
        )
        state = storage.ledger_store_state(
            "postgresql://x@y/z", connect_fn=lambda _url: self._fake_connection(cursor)
        )
        self.assertEqual(state["state"], storage.LEDGER_STATE_ABSENT)
        self.assertFalse(state["present"])

    def test_unreachable_host_state_is_unavailable(self):
        def refused_open(_url):
            raise psycopg.OperationalError("connection refused")

        state = storage.ledger_store_state("postgresql://x@y/z", connect_fn=refused_open)
        self.assertEqual(state["state"], storage.LEDGER_STATE_UNAVAILABLE)
        self.assertFalse(state["present"])

    def test_present_table_state(self):
        cursor = mock.MagicMock()
        cursor.fetchone.return_value = (True,)
        state = storage.ledger_store_state(
            "postgresql://x@y/z", connect_fn=lambda _url: self._fake_connection(cursor)
        )
        self.assertEqual(state["state"], storage.LEDGER_STATE_PRESENT)
        self.assertTrue(state["present"])


class ProbeStateTests(unittest.TestCase):
    def test_probe_reports_unavailable_without_exposing_credentials(self):
        class RefusedPool:
            read_only = True

            def acquire(self):
                raise psycopg.OperationalError("connection refused")

        state = database_session.probe_database(RefusedPool())  # type: ignore[arg-type]
        self.assertFalse(state.reachable)
        self.assertEqual(state.state, "unavailable")
        self.assertNotIn("password", state.detail.lower())


if __name__ == "__main__":
    unittest.main()