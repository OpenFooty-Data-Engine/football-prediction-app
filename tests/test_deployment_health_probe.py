import unittest
from datetime import datetime, timedelta, timezone

from deployment_health_probe import (
    classify_deployed_commit,
    classify_probe_response,
    classify_readiness_artifact,
    combine_probe_and_readiness,
)

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
MAX_AGE = 180 * 60


def readiness(status="ready", seconds_ago=60, metrics=None):
    moment = NOW - timedelta(seconds=seconds_ago)
    return {
        "status": status,
        "generated_at_utc": moment.isoformat().replace("+00:00", "Z"),
        "resource_metrics": metrics if metrics is not None else {"rss_mb": 41.5},
    }


PROTECTED = classify_probe_response(
    303, redirect_location="https://share.streamlit.io/-/auth/app?x=1"
)


class DeploymentHealthProbeTests(unittest.TestCase):
    def test_http_200_ok_confirms_health(self):
        report = classify_probe_response(200, body="ok")
        self.assertEqual(report["deployment_health"], "healthy")
        self.assertTrue(report["health_endpoint_confirmed"])
        self.assertTrue(report["healthy"])

    def test_streamlit_auth_redirect_is_protected_and_reachable(self):
        report = classify_probe_response(
            303,
            redirect_location=(
                "https://share.streamlit.io/-/auth/app?"
                "redirect_uri=https%3A%2F%2Fexample.streamlit.app%2F_stcore%2Fhealth"
            ),
        )
        self.assertEqual(report["deployment_health"], "protected_reachable")
        self.assertEqual(report["application_status"], "authentication_required")
        self.assertEqual(report["authentication"], "required")
        self.assertTrue(report["deployment_reachable"])
        self.assertIsNone(report["healthy"])
        self.assertFalse(report["health_endpoint_confirmed"])

    def test_unauthorized_or_forbidden_response_is_protected(self):
        for status in (401, 403):
            with self.subTest(status=status):
                report = classify_probe_response(status)
                self.assertEqual(report["deployment_health"], "protected_reachable")
                self.assertTrue(report["deployment_reachable"])

    def test_server_error_is_degraded(self):
        report = classify_probe_response(503)
        self.assertEqual(report["deployment_health"], "degraded")
        self.assertFalse(report["healthy"])
        self.assertEqual(report["error"], "HTTP 503")

    def test_unexpected_non_server_response_remains_unverified(self):
        report = classify_probe_response(404, body="not found")
        self.assertEqual(report["deployment_health"], "reachable_unverified")
        self.assertTrue(report["deployment_reachable"])
        self.assertIsNone(report["healthy"])


class ReadinessArtifactTests(unittest.TestCase):
    def test_missing_artifact_is_missing(self):
        report = classify_readiness_artifact(None, now=NOW, max_age_seconds=MAX_AGE)

        self.assertFalse(report["artifact_present"])
        self.assertEqual(report["application_status"], "missing")

    def test_fresh_ready_artifact_is_running(self):
        report = classify_readiness_artifact(
            readiness(), now=NOW, max_age_seconds=MAX_AGE
        )

        self.assertEqual(report["application_status"], "running")
        self.assertTrue(report["artifact_fresh"])
        self.assertEqual(report["resource_metrics"], {"rss_mb": 41.5})

    def test_stale_ready_artifact_is_stale(self):
        report = classify_readiness_artifact(
            readiness(seconds_ago=MAX_AGE + 60), now=NOW, max_age_seconds=MAX_AGE
        )

        self.assertEqual(report["application_status"], "stale")
        self.assertFalse(report["artifact_fresh"])

    def test_fresh_startup_error_is_reported_as_startup_error(self):
        report = classify_readiness_artifact(
            readiness(status="startup_error", seconds_ago=60),
            now=NOW,
            max_age_seconds=MAX_AGE,
        )

        self.assertEqual(report["application_status"], "startup_error")
        self.assertTrue(report["artifact_fresh"])

    def test_old_startup_error_expires_to_stale(self):
        report = classify_readiness_artifact(
            readiness(status="startup_error", seconds_ago=MAX_AGE * 4),
            now=NOW,
            max_age_seconds=MAX_AGE,
        )

        self.assertEqual(report["application_status"], "stale")
        self.assertEqual(report["artifact_status"], "startup_error")
        self.assertFalse(report["artifact_fresh"])

    def test_malformed_timestamp_is_invalid(self):
        report = classify_readiness_artifact(
            {"status": "ready", "generated_at_utc": "not a time"},
            now=NOW,
            max_age_seconds=MAX_AGE,
        )

        self.assertEqual(report["application_status"], "invalid")

    def test_naive_timestamp_is_invalid(self):
        report = classify_readiness_artifact(
            {"status": "ready", "generated_at_utc": "2026-12-15T11:59:00"},
            now=NOW,
            max_age_seconds=MAX_AGE,
        )

        self.assertEqual(report["application_status"], "invalid")

    def test_unknown_status_is_invalid(self):
        report = classify_readiness_artifact(
            {"status": "banana", "generated_at_utc": "2026-12-15T11:59:00Z"},
            now=NOW,
            max_age_seconds=MAX_AGE,
        )

        self.assertEqual(report["artifact_status"], "unknown")
        self.assertEqual(report["application_status"], "invalid")

    def test_offset_timestamp_is_accepted(self):
        report = classify_readiness_artifact(
            {"status": "ready", "generated_at_utc": "2026-12-15T12:59:00+01:00"},
            now=NOW,
            max_age_seconds=MAX_AGE,
        )

        self.assertEqual(report["application_status"], "running")


class CombineProbeAndReadinessTests(unittest.TestCase):
    def combine(self, http_report=None, readiness_report=None, runtime=None):
        return combine_probe_and_readiness(
            http_report or PROTECTED,
            readiness_report,
            runtime,
            now=NOW,
            max_age_seconds=MAX_AGE,
        )

    def test_fresh_ready_artifact_is_running(self):
        self.assertEqual(self.combine(readiness_report=readiness())["deployment_health"], "running")

    def test_missing_artifact_is_reachable_unverified(self):
        report = self.combine()

        self.assertEqual(report["deployment_health"], "reachable_unverified")
        self.assertIn("no recent readiness heartbeat", report["reason"])

    def test_stale_artifact_is_reachable_unverified(self):
        report = self.combine(readiness_report=readiness(seconds_ago=MAX_AGE + 1))

        self.assertEqual(report["deployment_health"], "reachable_unverified")
        self.assertEqual(report["artifact_status"], "ready")

    def test_startup_error_is_degraded(self):
        report = self.combine(readiness_report=readiness(status="startup_error"))

        self.assertEqual(report["deployment_health"], "degraded")
        self.assertIn("startup error", report["reason"])

    def test_stale_startup_error_is_reachable_unverified(self):
        report = self.combine(
            readiness_report=readiness(status="startup_error", seconds_ago=MAX_AGE * 4)
        )

        self.assertEqual(report["deployment_health"], "reachable_unverified")
        self.assertIn("older than the freshness window", report["reason"])

    def test_build_tag_is_surfaced_from_the_artifact(self):
        report = self.combine(
            readiness_report={
                "status": "ready",
                "generated_at_utc": (NOW - timedelta(seconds=60)).isoformat().replace("+00:00", "Z"),
                "build_tag": "openfooty-neon-picker 2026-12-21",
            }
        )

        self.assertEqual(report["build_tag"], "openfooty-neon-picker 2026-12-21")

    def test_runtime_error_newer_than_heartbeat_is_degraded(self):
        report = self.combine(
            readiness_report=readiness(seconds_ago=600),
            runtime={"generated_at_utc": (NOW - timedelta(seconds=60)).isoformat().replace("+00:00", "Z")},
        )

        self.assertEqual(report["deployment_health"], "degraded")
        self.assertTrue(report["runtime_error_newer"])

    def test_runtime_error_older_than_heartbeat_is_running(self):
        report = self.combine(
            readiness_report=readiness(seconds_ago=60),
            runtime={"generated_at_utc": (NOW - timedelta(seconds=600)).isoformat().replace("+00:00", "Z")},
        )

        self.assertEqual(report["deployment_health"], "running")
        self.assertFalse(report["runtime_error_newer"])

    def test_stale_runtime_error_is_ignored(self):
        report = self.combine(
            readiness_report=readiness(seconds_ago=MAX_AGE + 10),
            runtime={"generated_at_utc": (NOW - timedelta(seconds=MAX_AGE + 5)).isoformat().replace("+00:00", "Z")},
        )

        self.assertEqual(report["deployment_health"], "reachable_unverified")

    def test_server_error_is_degraded(self):
        report = self.combine(http_report=classify_probe_response(503), readiness_report=readiness())

        self.assertEqual(report["deployment_health"], "degraded")

    def test_unreachable_host_is_unreachable(self):
        report = self.combine(
            http_report={"deployment_reachable": False, "deployment_health": "unreachable"}
        )

        self.assertEqual(report["deployment_health"], "unreachable")

    def test_confirmed_health_endpoint_is_running_without_artifact(self):
        report = self.combine(http_report=classify_probe_response(200, body="ok"))

        self.assertEqual(report["deployment_health"], "running")

    def test_invalid_artifact_is_unverified_not_running(self):
        report = self.combine(readiness_report={"status": "ready", "generated_at_utc": "x"})

        self.assertEqual(report["deployment_health"], "reachable_unverified")
        self.assertEqual(report["application_status"], "invalid")

    def test_resource_metrics_are_carried_through(self):
        report = self.combine(readiness_report=readiness(metrics={"rss_mb": 12.5, "pid": 7}))

        self.assertEqual(report["resource_metrics"], {"rss_mb": 12.5, "pid": 7})


if __name__ == "__main__":
    unittest.main()


class DeployedCommitTests(unittest.TestCase):
    """The heartbeat names the commit; the probe states whether it is current."""

    def test_a_full_sha_match_is_reported(self):
        commit = "8f7c006009152f838970097da8bfc5f098faf084"
        report = classify_deployed_commit(commit, commit)

        self.assertEqual(report["result"], "match")
        self.assertTrue(report["deployed_commit_matches"])

    def test_an_abbreviated_sha_matches_the_full_one(self):
        report = classify_deployed_commit("8f7c006", "8f7c006009152f838970097da8bfc5f098faf084")

        self.assertEqual(report["result"], "match")

    def test_a_different_commit_is_a_mismatch_not_a_silent_pass(self):
        report = classify_deployed_commit("deadbeefcafe", "8f7c006009152f838970097da8bfc5f098faf084")

        self.assertEqual(report["result"], "mismatch")
        self.assertFalse(report["deployed_commit_matches"])
        self.assertIn("deployment may be pending or failed", report["note"])

    def test_an_unknown_commit_is_unknown_not_a_match(self):
        for pair in ((None, "8f7c006"), ("8f7c006", None), ("", ""), (None, None)):
            report = classify_deployed_commit(*pair)
            self.assertEqual(report["result"], "unknown", msg=str(pair))
            self.assertIsNone(report["deployed_commit_matches"])

    def test_the_heartbeat_build_block_is_read(self):
        payload = readiness()
        payload["build"] = {
            "build_tag": "openfooty-neon-picker 8f7c00600915",
            "commit": "8f7c006009152f838970097da8bfc5f098faf084",
            "commit_short": "8f7c00600915",
            "service": "openfooty-football-prediction-app",
            "branch": "main",
        }

        report = classify_readiness_artifact(payload, now=NOW, max_age_seconds=MAX_AGE)

        self.assertEqual(report["build_commit"], "8f7c006009152f838970097da8bfc5f098faf084")
        self.assertEqual(report["build_service"], "openfooty-football-prediction-app")

    def test_a_heartbeat_without_a_build_block_reports_no_commit(self):
        report = classify_readiness_artifact(readiness(), now=NOW, max_age_seconds=MAX_AGE)

        self.assertIsNone(report["build_commit"])
        self.assertIsNone(report["build_service"])

    def test_a_malformed_build_block_does_not_break_the_probe(self):
        payload = readiness()
        payload["build"] = {"commit": 123, "service": ["x"]}

        report = classify_readiness_artifact(payload, now=NOW, max_age_seconds=MAX_AGE)

        self.assertIsNone(report["build_commit"])
        self.assertIsNone(report["build_service"])

    def test_the_combined_report_carries_the_build_commit(self):
        payload = readiness()
        payload["build"] = {"commit": "8f7c006009152f838970097da8bfc5f098faf084"}
        combined = combine_probe_and_readiness(
            PROTECTED, payload, now=NOW, max_age_seconds=MAX_AGE
        )

        self.assertEqual(combined["build_commit"], "8f7c006009152f838970097da8bfc5f098faf084")
