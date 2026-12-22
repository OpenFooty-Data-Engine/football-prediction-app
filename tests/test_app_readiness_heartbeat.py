"""Rendered-path tests for the readiness heartbeat written by app.py."""
from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app.py"
SOURCE = APP.read_text(encoding="utf-8")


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

    def test_startup_guard_writes_a_startup_error_marker(self):
        self.assertIn('record_readiness(st, status="startup_error"', SOURCE)
        self.assertIn("traceback_redacted=safe_trace", SOURCE)

    def test_heartbeat_failure_is_surfaced_without_exposing_the_trace(self):
        self.assertIn("github_readiness_upload_error", SOURCE)
        self.assertNotIn("st.exception(", SOURCE)


if __name__ == "__main__":
    unittest.main()
