"""The release verifier must fail closed.

Health proves that a process answers. It does not prove which commit answers,
and a host that answers while running an older commit is a failed release.
"""
from __future__ import annotations

import io
import json
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
from urllib.error import HTTPError

import deployment_smoke_check as smoke

EXPECTED = "537f31659f5d474be39b882a84073ea9a08ad53e"
OLDER = "0e8e2c7f1d2a3b4c5d6e7f8091a2b3c4d5e6f708"


class FakeClock:
    def __init__(self):
        self.now = datetime(2026, 1, 1, tzinfo=UTC)

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += timedelta(seconds=seconds)


def _healthy(_origin):
    return {"check": "deployment:health", "status": "pass", "http_status": 200}


def _identity(commit, status="present", error_type=None):
    def probe(_origin):
        if status == "present":
            return {
                "status": "present",
                "commit": commit,
                "built_at_utc": "2026-01-01T00:00:00Z",
                "python": "3.13.0",
                "environment": "render",
            }
        return {"status": status, "error_type": error_type}
    return probe


def _run(expected=EXPECTED, health=None, identity=None, max_wait=60, interval=10):
    clock = FakeClock()
    result = smoke.verify_release(
        expected,
        health_probe=health or _healthy,
        identity_probe=identity or _identity(expected),
        max_wait_seconds=max_wait,
        interval_seconds=interval,
        sleep=lambda seconds: clock.advance(seconds),
        clock=clock,
    )
    return result, clock


class VerifiedReleaseTests(unittest.TestCase):
    def test_the_expected_commit_passes(self):
        result, _clock = _run()

        self.assertEqual(result["state"], smoke.RELEASE_VERIFIED)
        self.assertEqual(result["deployed_commit"], EXPECTED)
        self.assertEqual(result["python"], "3.13.0")

    def test_a_delayed_deployment_is_tolerated_within_the_window(self):
        commits = [OLDER, OLDER, EXPECTED]

        def identity(_origin):
            return _identity(commits.pop(0))(_origin)

        result, _clock = _run(identity=identity)

        self.assertEqual(result["state"], smoke.RELEASE_VERIFIED)
        self.assertEqual(len(result["observations"]), 2, "each attempt is recorded")

    def test_a_deployment_that_never_lands_fails(self):
        result, _clock = _run(identity=_identity(OLDER))

        self.assertEqual(result["state"], smoke.RELEASE_TIMEOUT)
        self.assertGreaterEqual(len(result["observations"]), 2)
        self.assertNotEqual(result["state"], smoke.RELEASE_VERIFIED)


class WrongTargetTests(unittest.TestCase):
    def test_another_host_fails(self):
        result = smoke.verify_release(EXPECTED, origin="https://example.com")
        self.assertEqual(result["state"], smoke.RELEASE_WRONG_ORIGIN)
        self.assertEqual(result["error_type"], "UnexpectedDeploymentHost")

    def test_the_retired_streamlit_host_fails(self):
        result = smoke.verify_release(
            EXPECTED, origin="https://openfooty-football-prediction.streamlit.app"
        )
        self.assertEqual(result["state"], smoke.RELEASE_WRONG_ORIGIN)

    def test_an_http_origin_fails(self):
        result = smoke.verify_release(
            EXPECTED, origin="http://openfooty-football-prediction-app.onrender.com"
        )
        self.assertEqual(result["state"], smoke.RELEASE_WRONG_ORIGIN)
        self.assertEqual(result["error_type"], "InvalidDeploymentUrl")

    def test_a_redirect_fails(self):
        health = lambda _origin: {
            "check": "deployment:health",
            "status": "fail",
            "error_type": "RedirectedDeployment",
            "redirect_host": "elsewhere.example",
        }

        result, _clock = _run(health=health)

        self.assertEqual(result["state"], smoke.RELEASE_WRONG_ORIGIN)
        self.assertEqual(result["last"]["error_type"], "RedirectedDeployment")


class MissingOrUnusableIdentityTests(unittest.TestCase):
    def test_an_unreachable_host_fails(self):
        health = lambda _origin: {"status": "fail", "error_type": "URLError"}

        result, _clock = _run(health=health)

        self.assertEqual(result["state"], smoke.RELEASE_UNHEALTHY)

    def test_a_missing_identity_cannot_pass(self):
        result, _clock = _run(identity=_identity("", "absent", "BuildIdentityNotPublished"))

        self.assertEqual(result["state"], smoke.RELEASE_IDENTITY_MISSING)

    def test_a_malformed_identity_cannot_pass(self):
        result, _clock = _run(identity=_identity("", "invalid", "MalformedBuildIdentity"))

        self.assertEqual(result["state"], smoke.RELEASE_IDENTITY_INVALID)

    def test_a_short_deployed_commit_is_not_an_identity(self):
        result, _clock = _run(identity=_identity(OLDER[:7]))

        self.assertEqual(result["state"], smoke.RELEASE_IDENTITY_INVALID)

    def test_a_short_expected_commit_is_rejected_before_probing(self):
        result, _clock = _run(expected="537f316")

        self.assertEqual(result["state"], smoke.RELEASE_IDENTITY_INVALID)
        self.assertEqual(result["error_type"], "MalformedExpectedCommit")

    def test_a_mismatched_commit_is_never_verified(self):
        result, _clock = _run(identity=_identity(OLDER), max_wait=0)

        self.assertIn(result["state"], {smoke.RELEASE_TIMEOUT, smoke.RELEASE_COMMIT_MISMATCH})
        self.assertFalse(result.get("state") == smoke.RELEASE_VERIFIED)


class BuildIdentityDocumentTests(unittest.TestCase):
    def _probe(self, body):
        class Response(io.BytesIO):
            status = 200

        def opener(_request, timeout=None):
            return Response(body)

        return smoke.probe_build_identity(
            smoke.PRODUCTION_ORIGIN, opener=opener
        )

    def test_a_document_with_extra_fields_is_rejected(self):
        document = {
            "schema": "openfooty.build.v1",
            "application": "football-prediction-app",
            "release": "openfooty-neon-picker",
            "commit": EXPECTED,
            "built_at_utc": "2026-01-01T00:00:00Z",
            "environment": "render",
            "python": "3.13.0",
            "DATABASE_URL": "postgresql://user:pw@host/db",
        }

        result = self._probe(json.dumps(document).encode())

        self.assertEqual(result["status"], "invalid")
        self.assertEqual(result["error_type"], "UnexpectedBuildIdentityField")

    def test_a_document_with_a_short_commit_is_rejected(self):
        document = {
            "schema": "openfooty.build.v1",
            "application": "football-prediction-app",
            "release": "openfooty-neon-picker",
            "commit": EXPECTED[:12],
            "built_at_utc": "2026-01-01T00:00:00Z",
            "environment": "render",
            "python": "3.13.0",
        }

        result = self._probe(json.dumps(document).encode())

        self.assertEqual(result["status"], "invalid")
        self.assertEqual(result["error_type"], "MissingBuildCommit")

    def test_an_unpublished_static_route_is_absent_not_invalid(self):
        result = self._probe(b"<!doctype html><html></html>")

        self.assertEqual(result["status"], "absent")
        self.assertEqual(result["error_type"], "BuildIdentityNotPublished")


class RedirectHandlingTests(unittest.TestCase):
    def test_a_redirect_is_a_failure_and_names_only_the_host(self):
        def opener(_request, timeout=None):
            raise HTTPError(
                f"{smoke.PRODUCTION_ORIGIN}/_stcore/health",
                302,
                "Found",
                {"Location": "https://elsewhere.example/landing?next=/x"},
                io.BytesIO(b""),
            )

        result = smoke.probe_deployment(smoke.PRODUCTION_ORIGIN, opener=opener)

        self.assertEqual(result["status"], "fail")
        self.assertEqual(result["error_type"], "RedirectedDeployment")
        self.assertEqual(result["redirect_host"], "elsewhere.example")
        self.assertNotIn("next=", json.dumps(result))

    def test_no_secret_can_appear_in_a_release_report(self):
        result, _clock = _run()

        serialised = json.dumps(result).lower()

        for forbidden in ("postgres", "password", "token", "secret", "@"):
            self.assertNotIn(forbidden, serialised)


if __name__ == "__main__":
    unittest.main()


METRICS = {
    "rss_mb": 212.5,
    "max_rss_mb": 240.1,
    "uptime_seconds": 3600.0,
    "cpu_user_seconds": 12.5,
    "cpu_system_seconds": 3.25,
    "python_version": "3.13.0",
    "streamlit_version": "1.40.0",
    "platform": "Linux-6.8.0-x86_64-with-glibc2.39",
    "pid": 42,
}


class ResourceMetricsTests(unittest.TestCase):
    """Resource metrics are reported, and never decide the release."""

    def _write(self, directory, *, payload=None, raw=None, name="latest.json"):
        path = Path(directory) / name
        if raw is not None:
            path.write_text(raw, encoding="utf-8")
        else:
            path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def _payload(self, *, metrics=None, minutes_old=1, commit=EXPECTED, status="ready"):
        moment = datetime.now(UTC) - timedelta(minutes=minutes_old)
        return {
            "schema_version": "openfooty.readiness.v1",
            "report_name": "deployment_readiness",
            "status": status,
            "generated_at_utc": moment.isoformat().replace("+00:00", "Z"),
            "build_tag": f"render-{commit[:8]}",
            "build": {"commit": commit, "service": "render"},
            "resource_metrics": dict(METRICS if metrics is None else metrics),
        }

    def _release(self, path, **overrides):
        options = {
            "health_probe": _healthy,
            "identity_probe": _identity(EXPECTED),
            "max_wait_seconds": 0,
            "interval_seconds": 0,
            "sleep": lambda seconds: None,
            "readiness_artifact_path": path,
        }
        options.update(overrides)
        return smoke.verify_release(EXPECTED, **options)

    def test_published_metrics_are_reported(self):
        with TemporaryDirectory() as directory:
            path = self._write(directory, payload=self._payload())
            result = self._release(path)

        metrics = result["resource_metrics"]
        self.assertEqual(result["state"], smoke.RELEASE_VERIFIED)
        self.assertTrue(metrics["available"])
        self.assertEqual(metrics["reason"], "published")
        self.assertEqual(metrics["metrics"]["rss_mb"], 212.5)
        self.assertEqual(metrics["metrics"]["max_rss_mb"], 240.1)
        self.assertEqual(metrics["metrics"]["uptime_seconds"], 3600.0)
        self.assertEqual(metrics["metrics"]["cpu_user_seconds"], 12.5)
        self.assertEqual(metrics["metrics"]["cpu_system_seconds"], 3.25)
        self.assertEqual(metrics["metrics"]["python_version"], "3.13.0")
        self.assertEqual(metrics["metrics"]["streamlit_version"], "1.40.0")
        self.assertEqual(metrics["metrics"]["platform"], METRICS["platform"])
        self.assertFalse(metrics["affects_release_verification"])

    def test_a_missing_heartbeat_is_unavailable_and_the_release_still_verifies(self):
        # Item 3 of the review: telemetry is optional, so its absence must be
        # reported as unavailable without either blocking or faking a pass.
        with TemporaryDirectory() as directory:
            missing = Path(directory) / "latest.json"
            result = self._release(missing)

        self.assertEqual(result["state"], smoke.RELEASE_VERIFIED)
        self.assertFalse(result["resource_metrics"]["available"])
        self.assertEqual(result["resource_metrics"]["reason"], "not_published")
        self.assertIn("no readiness heartbeat", result["resource_metrics"]["message"])

    def test_a_missing_heartbeat_cannot_pass_a_failed_release(self):
        with TemporaryDirectory() as directory:
            missing = Path(directory) / "latest.json"
            result = self._release(
                missing,
                identity_probe=_identity(None, status="absent", error_type="NoIdentity"),
            )

        self.assertEqual(result["state"], smoke.RELEASE_IDENTITY_MISSING)
        self.assertNotEqual(result["state"], smoke.RELEASE_VERIFIED)
        self.assertFalse(result["resource_metrics"]["available"])

    def test_metrics_cannot_rescue_a_commit_mismatch(self):
        with TemporaryDirectory() as directory:
            path = self._write(directory, payload=self._payload())
            result = self._release(path, identity_probe=_identity(OLDER))

        self.assertNotEqual(result["state"], smoke.RELEASE_VERIFIED)
        self.assertTrue(result["resource_metrics"]["available"])
        self.assertFalse(result["resource_metrics"]["affects_release_verification"])

    def test_only_known_metric_keys_are_reported(self):
        leaking = dict(METRICS, database_url="postgresql://user:secret@db/app", token="ghp_example")
        with TemporaryDirectory() as directory:
            path = self._write(directory, payload=self._payload(metrics=leaking))
            report = self._release(path)

        rendered = json.dumps(report)
        self.assertNotIn("postgresql://", rendered)
        self.assertNotIn("ghp_example", rendered)
        self.assertEqual(
            sorted(report["resource_metrics"]["metrics"]), sorted(smoke.RESOURCE_METRIC_KEYS)
        )

    def test_a_stale_heartbeat_is_flagged_but_still_reported(self):
        with TemporaryDirectory() as directory:
            path = self._write(directory, payload=self._payload(minutes_old=600))
            report = self._release(path)

        metrics = report["resource_metrics"]
        self.assertTrue(metrics["available"])
        self.assertTrue(metrics["artifact_stale"])
        self.assertGreater(metrics["artifact_age_seconds"], 180 * 60)

    def test_a_malformed_heartbeat_is_unavailable_not_fatal(self):
        with TemporaryDirectory() as directory:
            path = self._write(directory, raw="{not json")
            report = self._release(path)

        self.assertFalse(report["resource_metrics"]["available"])
        self.assertEqual(report["resource_metrics"]["reason"], "malformed")

    def test_an_oversized_heartbeat_is_refused(self):
        with TemporaryDirectory() as directory:
            path = self._write(directory, raw="x" * (smoke.READINESS_ARTIFACT_MAX_BYTES + 1))
            payload, reason = smoke.load_readiness_artifact(path)

        self.assertIsNone(payload)
        self.assertEqual(reason, "oversized")

    def test_the_summary_block_lists_the_requested_metrics(self):
        with TemporaryDirectory() as directory:
            path = self._write(directory, payload=self._payload())
            block = smoke.resource_metrics_markdown(self._release(path)["resource_metrics"])

        for expected in (
            "RSS (MB)",
            "Peak RSS (MB)",
            "Uptime (s)",
            "CPU user (s)",
            "CPU system (s)",
            "Python",
            "Streamlit",
            "Platform",
        ):
            self.assertIn(expected, block)

    def test_the_summary_block_states_unavailable_without_a_heartbeat(self):
        block = smoke.resource_metrics_markdown(
            smoke.summarize_resource_metrics(None, reason="not_published")
        )

        self.assertIn("Unavailable", block)
        self.assertIn("not_published", block)
        self.assertIn("never turn an unverified release into a pass", block)

    def test_the_metrics_mode_writes_the_block_and_probes_nothing(self):
        with TemporaryDirectory() as directory:
            artifact = self._write(directory, payload=self._payload())
            summary = Path(directory) / "summary.md"
            with mock.patch.object(smoke, "probe_deployment") as probe:
                code = smoke.main(
                    [
                        "--metrics-summary",
                        str(summary),
                        "--readiness-artifact",
                        str(artifact),
                    ]
                )
            block = summary.read_text(encoding="utf-8")

        self.assertEqual(code, 0)
        self.assertFalse(probe.called, "the metrics mode must not probe any host")
        self.assertIn("Peak RSS (MB)", block)

    def test_the_metrics_mode_exits_zero_without_telemetry(self):
        with TemporaryDirectory() as directory:
            summary = Path(directory) / "summary.md"
            code = smoke.main(
                [
                    "--metrics-summary",
                    str(summary),
                    "--readiness-artifact",
                    str(Path(directory) / "absent.json"),
                ]
            )
            block = summary.read_text(encoding="utf-8")

        self.assertEqual(code, 0, "missing telemetry must not fail the run")
        self.assertIn("Unavailable", block)

    def test_a_blank_numeric_environment_default_does_not_crash(self):
        # The workflow exports an empty string when the repository variable is
        # unset, so a blank value must fall back to the default.
        blank = {
            "READINESS_MAX_AGE_MINUTES": "",
            "OPENFOOTY_RELEASE_WAIT_SECONDS": "",
            "OPENFOOTY_RELEASE_INTERVAL_SECONDS": "",
        }
        with TemporaryDirectory() as directory:
            summary = Path(directory) / "summary.md"
            with mock.patch.dict("os.environ", blank):
                code = smoke.main(["--metrics-summary", str(summary)])
            block = summary.read_text(encoding="utf-8")

        self.assertEqual(code, 0)
        self.assertIn("Unavailable", block)
        self.assertEqual(smoke._environment_float("READINESS_MAX_AGE_MINUTES", 180.0), 180.0)
        self.assertEqual(smoke._environment_float("OPENFOOTY_RELEASE_WAIT_SECONDS", 600.0), 600.0)
