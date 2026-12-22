"""Offline tests for the shared PostgreSQL connection helper."""
from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest import mock

import psycopg

from database_connection import (
    READONLY_DATABASE_URL_ENV,
    PREDICTION_DATABASE_URL_ENV,
    environment_prediction_database_url,
    connect,
    connection_options,
    environment_database_url,
    readonly_database_url,
)

REMOTE_URL = "postgresql://user:secret@db.example.com:5432/app"
LOCAL_URL = "postgresql://user:secret@localhost:5432/app"


class ConnectionOptionTests(unittest.TestCase):
    def test_remote_hosts_require_tls(self):
        options = connection_options(REMOTE_URL)

        self.assertEqual(options["sslmode"], "require")

    def test_explicit_sslmode_is_not_overridden(self):
        options = connection_options(REMOTE_URL + "?sslmode=verify-full")

        self.assertNotIn("sslmode", options)

    def test_local_hosts_keep_the_driver_default(self):
        options = connection_options(LOCAL_URL)

        self.assertNotIn("sslmode", options)

    def test_session_settings_are_not_sent_as_startup_options(self):
        options = connection_options(REMOTE_URL)

        self.assertNotIn("options", options)

    def test_connect_sets_read_only_on_the_connection(self):
        class FakeConnection:
            read_only = False

        connection = FakeConnection()

        result = connect(REMOTE_URL, read_only=True, connector=lambda *args, **kwargs: connection)

        self.assertIs(result, connection)
        self.assertTrue(connection.read_only)

    def test_extra_options_override_the_defaults(self):
        calls = []

        def connector(database_url, **options):
            calls.append(options)
            return "connection"

        connect(
            REMOTE_URL,
            connector=connector,
            extra_options={"sslmode": "verify-full", "sslrootcert": "/tmp/root.crt"},
        )

        self.assertEqual(calls[0]["sslmode"], "verify-full")
        self.assertEqual(calls[0]["sslrootcert"], "/tmp/root.crt")

    def test_keyword_dsn_with_a_remote_host_requires_tls(self):
        options = connection_options("host=db.example.com dbname=football")

        self.assertEqual(options["sslmode"], "require")

    def test_keyword_dsn_with_a_local_host_skips_tls(self):
        options = connection_options("host=localhost dbname=football")

        self.assertNotIn("sslmode", options)

    def test_keyword_dsn_respects_an_explicit_sslmode(self):
        options = connection_options("host=db.example.com sslmode=verify-full")

        self.assertNotIn("sslmode", options)

    def test_url_without_a_host_is_treated_as_a_local_socket(self):
        options = connection_options("postgresql:///football")

        self.assertNotIn("sslmode", options)


class ConnectRetryTests(unittest.TestCase):
    def test_transient_failures_are_retried(self):
        calls = []
        sleeps = []

        def flaky(database_url, **options):
            calls.append(options)
            if len(calls) < 3:
                raise psycopg.OperationalError("connection reset")
            return "connection"

        result = connect(REMOTE_URL, connector=flaky, sleep=sleeps.append)

        self.assertEqual(result, "connection")
        self.assertEqual(len(calls), 3)
        self.assertEqual(sleeps, [0.25, 0.5])

    def test_persistent_failure_raises_after_the_last_attempt(self):
        calls = []

        def failing(database_url, **options):
            calls.append(options)
            raise psycopg.OperationalError("unreachable")

        with self.assertRaises(psycopg.OperationalError):
            connect(REMOTE_URL, connector=failing, sleep=lambda seconds: None)

        self.assertEqual(len(calls), 3)

    def test_non_transient_errors_are_not_retried(self):
        calls = []

        def broken(database_url, **options):
            calls.append(options)
            raise ValueError("bad configuration")

        with self.assertRaises(ValueError):
            connect(REMOTE_URL, connector=broken, sleep=lambda seconds: None)

        self.assertEqual(len(calls), 1)

    def test_missing_database_url_is_rejected(self):
        with self.assertRaises(ValueError):
            connect("")


if __name__ == "__main__":
    unittest.main()


class EnvironmentDatabaseUrlTests(unittest.TestCase):
    def test_the_injected_read_only_url_is_returned_stripped(self):
        with mock.patch.dict(
            os.environ, {READONLY_DATABASE_URL_ENV: "  postgresql://reader@db/app  "}
        ):
            self.assertEqual(environment_database_url(), "postgresql://reader@db/app")

    def test_an_unset_variable_is_empty_rather_than_an_error(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(environment_database_url(), "")

    def test_a_platform_injected_database_url_is_ignored(self):
        # Render sets DATABASE_URL automatically for an attached database, and
        # that credential is normally the writable owner. Honouring it would let
        # the app write to the canonical database it advertises as read-only.
        with mock.patch.dict(
            os.environ, {"DATABASE_URL": "postgresql://owner:secret@db/app"}, clear=True
        ):
            self.assertEqual(environment_database_url(), "")


if __name__ == "__main__":
    unittest.main()

class EnvironmentPredictionDatabaseUrlTests(unittest.TestCase):
    def test_only_the_dedicated_prediction_url_is_used(self):
        with mock.patch.dict(
            os.environ,
            {PREDICTION_DATABASE_URL_ENV: "  postgresql://prediction@db/app  "},
            clear=True,
        ):
            self.assertEqual(
                environment_prediction_database_url(),
                "postgresql://prediction@db/app",
            )

    def test_render_database_url_and_canonical_readonly_url_are_not_prediction_urls(self):
        with mock.patch.dict(
            os.environ,
            {
                "DATABASE_URL": "postgresql://render-owner@db/app",
                READONLY_DATABASE_URL_ENV: "postgresql://canonical-reader@db/app",
            },
            clear=True,
        ):
            self.assertEqual(environment_prediction_database_url(), "")


class ReadonlyUrlResolutionTests(unittest.TestCase):
    """One resolver for "environment first, then secrets", used by every page."""

    def test_the_environment_wins(self):
        with mock.patch.dict(os.environ, {READONLY_DATABASE_URL_ENV: "postgresql://env/db"}, clear=True):
            self.assertEqual(
                readonly_database_url({"OPENFOOTY_APP_READONLY_DATABASE_URL": "postgresql://secret/db"}),
                "postgresql://env/db",
            )

    def test_secrets_are_the_fallback(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(
                readonly_database_url({READONLY_DATABASE_URL_ENV: "postgresql://secret/db"}),
                "postgresql://secret/db",
            )

    def test_no_configuration_is_empty(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(readonly_database_url({}), "")
            self.assertEqual(readonly_database_url(None), "")

    def test_a_broken_secrets_object_is_empty_not_fatal(self):
        class BrokenSecrets:
            def get(self, *_args, **_kwargs):
                raise RuntimeError("no secrets file")

        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(readonly_database_url(BrokenSecrets()), "")

    def test_the_platform_database_url_is_never_used(self):
        with mock.patch.dict(os.environ, {"DATABASE_URL": "postgresql://owner@db/app"}, clear=True):
            self.assertEqual(readonly_database_url({}), "")

    def test_the_ui_surface_does_not_hardcode_the_name(self):
        root = Path(__file__).resolve().parents[1]
        for relative in ("app.py", "pages/2_Prediction_Lab.py", "pages/3_OpenFooty_Data.py"):
            source = (root / relative).read_text(encoding="utf-8")
            self.assertNotIn(
                '"OPENFOOTY_APP_READONLY_DATABASE_URL"',
                source,
                f"{relative} must use READONLY_DATABASE_URL_ENV instead of the literal",
            )
