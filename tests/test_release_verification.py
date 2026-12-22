"""The release verifier must fail closed.

Health proves that a process answers. It does not prove which commit answers,
and a host that answers while running an older commit is a failed release.
"""
from __future__ import annotations

import io
import json
import unittest
from datetime import UTC, datetime, timedelta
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
