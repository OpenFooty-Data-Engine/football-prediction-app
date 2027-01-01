"""WS1 app-side: the connection configuration can never silently use a superuser.

These tests lock down the two Phase-2 guarantees that live on the app side:

1. The canonical read path is bound to OPENFOOTY_APP_READONLY_DATABASE_URL and
   deliberately ignores the platform-injected DATABASE_URL (the writable
   owner). The app therefore cannot drift back onto the postgres superuser.
2. The Prediction Lab path never reuses the canonical read-only URL; the legacy
   DATABASE_URL secret remains the last-resort Lab source and is reported as
   such, exactly as documented in the WS2 separation plan.
"""
from __future__ import annotations

import inspect
import io
import unittest
from unittest import mock

import database_connection
import prediction_lab_data

from database_connection import pooled_connect


class CanonicalReadPathTests(unittest.TestCase):
    def test_plain_database_url_is_ignored_for_canonical_reads(self):
        with mock.patch.dict(
            "os.environ",
            {"DATABASE_URL": "postgresql://postgres:pw@neon/openfooty"},
            clear=False,
        ):
            self.assertEqual(database_connection.environment_database_url(), "")

    def test_dedicated_readonly_env_wins_over_database_url(self):
        with mock.patch.dict(
            "os.environ",
            {
                "DATABASE_URL": "postgresql://postgres:pw@host/openfooty",
                "OPENFOOTY_APP_READONLY_DATABASE_URL": "postgresql://openfooty_app_runtime:secret@host/openfooty?sslmode=require",
            },
            clear=False,
        ):
            url = database_connection.environment_database_url()
            self.assertTrue(url.startswith("postgresql://openfooty_app_runtime"))

    def test_prediction_url_never_falls_back_to_readonly_env(self):
        # Only the canonical read-only variable set => the Lab must resolve empty
        # (the Lab path never reads the canonical read-only variable).
        with mock.patch.dict(
            "os.environ",
            {
                "OPENFOOTY_APP_READONLY_DATABASE_URL": "postgresql://openfooty_app_runtime:secret@host/openfooty",
                "OPENFOOTY_PREDICTION_DATABASE_URL": "",
            },
            clear=False,
        ):
            self.assertEqual(database_connection.environment_prediction_database_url(), "")
            self.assertEqual(prediction_lab_data.resolve_database_url("", None, ""), "")

    def test_legacy_secret_is_last_resort_and_named(self):
        url = prediction_lab_data.resolve_database_url("", "", "postgresql://legacy/lab")
        self.assertEqual(url, "postgresql://legacy/lab")
        self.assertEqual(
            prediction_lab_data.connection_source(
                ("OPENFOOTY_PREDICTION_DATABASE_URL (environment)", ""),
                ("DATABASE_URL (secrets)", "postgresql://legacy/lab"),
            ),
            "DATABASE_URL (secrets)",
        )


class SuperuserWarningTests(unittest.TestCase):
    def test_postgres_superuser_url_warns(self):
        stderr = io.StringIO()
        returned = database_connection.warn_on_obvious_superuser(
            "postgresql://postgres:pw@host/openfooty", stderr=stderr
        )
        self.assertEqual(returned, "postgresql://postgres:pw@host/openfooty")
        self.assertIn("superuser", stderr.getvalue())

    def test_dedicated_runtime_login_does_not_warn(self):
        stderr = io.StringIO()
        database_connection.warn_on_obvious_superuser(
            "postgresql://openfooty_app_runtime:pw@host/openfooty", stderr=stderr
        )
        self.assertEqual(stderr.getvalue(), "")


class DefenseInDepthTests(unittest.TestCase):
    def test_pooled_connect_defaults_to_read_only(self):
        signature = inspect.signature(database_connection.pooled_connect)
        self.assertTrue(signature.parameters["read_only"].default)

    def test_connect_requires_a_nonempty_url(self):
        with self.assertRaises(ValueError):
            database_connection.connect("")


if __name__ == "__main__":
    unittest.main()