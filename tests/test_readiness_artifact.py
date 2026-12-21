"""Tests for the app-written readiness heartbeat."""
from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import readiness_artifact
from readiness_artifact import (
    BUILD_TAG,
    REPORT_NAME,
    bucket_moment,
    build_readiness_payload,
    collect_resource_metrics,
    record_readiness,
)


class _FakeSt:
    def __init__(self, secrets=None):
        self.secrets = dict(secrets or {})
        self.session_state = {}


class PayloadTests(unittest.TestCase):
    def test_ready_payload_carries_schema_build_and_metrics(self):
        payload = build_readiness_payload(status="ready")

        self.assertEqual(payload["schema_version"], 1)
        self.assertEqual(payload["report_name"], REPORT_NAME)
        self.assertEqual(payload["status"], "ready")
        self.assertEqual(payload["build_tag"], BUILD_TAG)
        self.assertIn("resource_metrics", payload)
        self.assertNotIn("traceback_redacted", payload)

    def test_startup_error_payload_keeps_the_redacted_trace(self):
        payload = build_readiness_payload(
            status="startup_error", traceback_redacted="Traceback: redacted"
        )

        self.assertEqual(payload["status"], "startup_error")
        self.assertEqual(payload["traceback_redacted"], "Traceback: redacted")

    def test_unknown_status_is_rejected(self):
        with self.assertRaises(ValueError):
            build_readiness_payload(status="maybe")

    def test_generated_at_is_utc_with_a_z_suffix(self):
        payload = build_readiness_payload(
            status="ready",
            generated_at=datetime(2026, 12, 15, 10, 30, tzinfo=timezone.utc),
        )

        self.assertEqual(payload["generated_at_utc"], "2026-12-15T10:30:00Z")

    def test_bucket_floors_the_timestamp(self):
        moment = datetime(2026, 12, 15, 10, 29, 59, tzinfo=timezone.utc)

        self.assertEqual(
            bucket_moment(moment, 1800),
            datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc),
        )


class ResourceMetricTests(unittest.TestCase):
    def test_metrics_cover_the_documented_keys(self):
        metrics = collect_resource_metrics()

        for key in (
            "rss_mb",
            "max_rss_mb",
            "cpu_user_seconds",
            "cpu_system_seconds",
            "uptime_seconds",
            "pid",
            "python_version",
            "streamlit_version",
            "platform",
        ):
            self.assertIn(key, metrics)
        self.assertGreater(metrics["pid"], 0)
        self.assertIsNotNone(metrics["python_version"])

    def test_metrics_degrade_to_none_when_proc_and_rusage_are_absent(self):
        with mock.patch.object(readiness_artifact, "_read_vm_rss_mb", return_value=None), \
                mock.patch.object(readiness_artifact, "_resource", None):
            metrics = collect_resource_metrics()

        self.assertIsNone(metrics["rss_mb"])
        self.assertIsNone(metrics["max_rss_mb"])
        self.assertIsNone(metrics["cpu_user_seconds"])


class RecordReadinessTests(unittest.TestCase):
    def test_ready_heartbeat_is_uploaded_with_a_bucketed_timestamp(self):
        st = _FakeSt()
        with mock.patch("readiness_artifact.upload_report_once") as upload:
            payload = record_readiness(st)

        self.assertEqual(upload.call_count, 1)
        name, sent = upload.call_args[0][1], upload.call_args[0][2]
        self.assertEqual(name, REPORT_NAME)
        self.assertEqual(sent["status"], "ready")
        moment = datetime.fromisoformat(payload["generated_at_utc"].replace("Z", "+00:00"))
        self.assertEqual(int(moment.timestamp()) % 1800, 0)

    def test_startup_error_is_not_bucketed(self):
        st = _FakeSt()
        with mock.patch("readiness_artifact.upload_report_once"):
            payload = record_readiness(
                st, status="startup_error", traceback_redacted="redacted"
            )

        moment = datetime.fromisoformat(payload["generated_at_utc"].replace("Z", "+00:00"))
        self.assertLess(abs(datetime.now(timezone.utc) - moment), timedelta(seconds=30))
        self.assertEqual(payload["traceback_redacted"], "redacted")

    def test_fresh_published_heartbeat_skips_the_write(self):
        st = _FakeSt()
        with mock.patch("readiness_artifact._latest_artifact_is_fresh", return_value=True), \
                mock.patch("readiness_artifact.upload_report_once") as upload:
            self.assertEqual(record_readiness(st), {})

        upload.assert_not_called()

    def test_upload_failure_is_recorded_and_swallowed(self):
        st = _FakeSt()
        with mock.patch(
            "readiness_artifact.upload_report_once", side_effect=RuntimeError("no token")
        ):
            payload = record_readiness(st)

        self.assertEqual(payload["status"], "ready")
        self.assertIn("no token", st.session_state["github_readiness_upload_error"])

    def test_missing_token_does_not_raise(self):
        st = _FakeSt()

        with mock.patch("readiness_artifact.upload_report_once") as upload:
            record_readiness(st)

        upload.assert_called_once()


if __name__ == "__main__":
    unittest.main()
