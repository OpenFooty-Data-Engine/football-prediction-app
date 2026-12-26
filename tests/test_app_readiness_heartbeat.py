"""Rendered-path tests for the readiness heartbeat written by app.py."""
from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app.py"
# The startup guard lives in the entry point; the heartbeat and its banner are
# written by the dashboard, which is the surface "/" renders.
DASHBOARD = Path(__file__).resolve().parents[1] / "pages" / "0_Dashboard.py"
SOURCE = APP.read_text(encoding="utf-8")
DASHBOARD_SOURCE = DASHBOARD.read_text(encoding="utf-8")


class AppReadinessHeartbeatTests(unittest.TestCase):
    def test_successful_render_writes_a_ready_heartbeat(self):
        with mock.patch("readiness_artifact.upload_report_once") as upload:
            app = AppTest.from_file(str(APP), default_timeout=60).run()

        self.assertFalse(app.exception)
        upload.assert_called_once()
        name, payload = upload.call_args[0][1], upload.call_args[0][2]
        self.assertEqual(name, "deployment_readiness")
        self.assertEqual(payload["status"], "ready")

    def test_failed_heartbeat_upload_does_not_break_the_render(self):
        with mock.patch(
            "readiness_artifact.upload_report_once",
            side_effect=RuntimeError("GITHUB_REPORT_TOKEN is not configured"),
        ):
            app = AppTest.from_file(str(APP), default_timeout=60).run()

        self.assertFalse(app.exception)
        self.assertTrue(app.caption)

    def test_a_disabled_archive_raises_no_warning_on_a_normal_render(self):
        from app_report_persistence import ReportPersistenceDisabled

        with mock.patch(
            "readiness_artifact.upload_report_once",
            side_effect=ReportPersistenceDisabled("GITHUB_REPORT_TOKEN is not configured"),
        ):
            app = AppTest.from_file(str(APP), default_timeout=60).run()

        self.assertFalse(app.exception)
        warnings = " ".join(str(item.value) for item in app.warning)
        self.assertNotIn("Readiness heartbeat upload failed", warnings)
        self.assertNotIn("GITHUB_REPORT_TOKEN", warnings)

    def test_a_disabled_heartbeat_is_stated_rather_than_silently_dropped(self):
        """The heartbeat is optional telemetry, and its absence is stated.

        With no GITHUB_REPORT_TOKEN the upload is disabled by design. The caption
        must say so without implying the token is needed to identify the deployed
        build: that identity is published separately at /app/static/build.json.
        """
        from app_report_persistence import ReportPersistenceDisabled

        with mock.patch(
            "readiness_artifact.upload_report_once",
            side_effect=ReportPersistenceDisabled("GITHUB_REPORT_TOKEN is not configured"),
        ):
            app = AppTest.from_file(str(APP), default_timeout=60).run()

        self.assertFalse(app.exception)
        captions = " ".join(str(item.value) for item in app.caption)
        self.assertIn("telemetry is not published", captions)
        self.assertIn("GITHUB_REPORT_TOKEN", captions)
        self.assertIn("app itself is unaffected", captions)
        self.assertIn(
            "static/build.json",
            captions,
            "the caption must name the token-free build identity endpoint",
        )

    def test_a_configured_token_suppresses_the_disabled_note(self):
        from app_report_persistence import report_persistence_enabled

        class _Secrets(dict):
            pass

        class _St:
            def __init__(self, secrets):
                self.secrets = secrets

        self.assertFalse(report_persistence_enabled(_St(_Secrets())))
        self.assertTrue(
            report_persistence_enabled(_St(_Secrets(GITHUB_REPORT_TOKEN="ghp_example")))
        )

        class _Broken:
            @property
            def secrets(self):
                raise RuntimeError("no secrets backend")

        self.assertFalse(report_persistence_enabled(_Broken()))

    def test_the_disabled_note_precedes_the_heartbeat(self):
        """The note is part of the page, not an afterthought after telemetry."""
        self.assertLess(
            DASHBOARD_SOURCE.index("if not report_persistence_enabled(st):"),
            DASHBOARD_SOURCE.index("record_readiness(st)"),
        )

    def test_startup_guard_writes_a_startup_error_marker(self):
        self.assertIn('record_readiness(st, status="startup_error"', SOURCE)
        self.assertIn("traceback_redacted=safe_trace", SOURCE)

    def test_heartbeat_failure_is_surfaced_without_exposing_the_trace(self):
        self.assertIn("github_readiness_upload_error", DASHBOARD_SOURCE)
        self.assertIn("redact_secrets", DASHBOARD_SOURCE)
        self.assertNotIn("st.exception(", DASHBOARD_SOURCE)
        self.assertNotIn("st.exception(", SOURCE)


if __name__ == "__main__":
    unittest.main()
