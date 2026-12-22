"""Classify the unauthenticated Streamlit deployment health probe."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping


def classify_probe_response(
    http_status: int,
    *,
    body: str = "",
    redirect_location: str = "",
) -> dict[str, Any]:
    """Distinguish a healthy endpoint from a protected but reachable app."""
    status = int(http_status)
    location = str(redirect_location or "")
    if status == 200 and str(body or "").strip().lower() == "ok":
        return {
            "deployment_reachable": True,
            "application_status": "healthy",
            "deployment_health": "healthy",
            "health_endpoint_confirmed": True,
            "healthy": True,
            "result": "healthy",
        }

    auth_redirect = (
        status in (301, 302, 303, 307, 308)
        and "share.streamlit.io/-/auth/app" in location
    )
    if auth_redirect or status in (401, 403):
        return {
            "deployment_reachable": True,
            "application_status": "authentication_required",
            "deployment_health": "protected_reachable",
            "authentication": "required",
            "health_endpoint_confirmed": False,
            "healthy": None,
            "result": "protected_endpoint_reachable",
            "note": (
                "The deployment host and app route are reachable and enforce "
                "authentication. This unauthenticated probe cannot verify the "
                "authenticated Streamlit session; app smoke and contract checks "
                "are reported separately."
            ),
        }

    if 500 <= status <= 599:
        return {
            "deployment_reachable": True,
            "application_status": "unhealthy",
            "deployment_health": "degraded",
            "health_endpoint_confirmed": False,
            "healthy": False,
            "result": "application_error",
            "error": f"HTTP {status}",
        }

    return {
        "deployment_reachable": 100 <= status <= 599,
        "application_status": "unverified",
        "deployment_health": "reachable_unverified",
        "health_endpoint_confirmed": False,
        "healthy": None,
        "result": "reachable_but_health_unconfirmed",
        "note": f"HTTP {status} did not return the expected HTTP 200 and body 'ok'.",
    }


_FUTURE_TOLERANCE_SECONDS = 300


def _parse_moment(value: Any) -> datetime | None:
    """Accept ``Z`` and offset timestamps; reject naive or malformed ones."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        moment = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        return None
    return moment.astimezone(timezone.utc)


def classify_readiness_artifact(
    payload: Any,
    *,
    now: datetime,
    max_age_seconds: int,
) -> dict[str, Any]:
    """Describe the app-written readiness heartbeat without trusting it blindly."""
    report: dict[str, Any] = {
        "artifact_present": False,
        "artifact_status": "missing",
        "artifact_age_seconds": None,
        "artifact_fresh": False,
        "build_tag": None,
        "build_commit": None,
        "build_service": None,
        "resource_metrics": {},
        "application_status": "missing",
    }
    if not isinstance(payload, Mapping) or not payload:
        return report

    report["artifact_present"] = True
    build_tag = payload.get("build_tag")
    report["build_tag"] = build_tag if isinstance(build_tag, str) else None
    build = payload.get("build")
    if isinstance(build, Mapping):
        commit = build.get("commit")
        service = build.get("service")
        report["build_commit"] = commit if isinstance(commit, str) and commit else None
        report["build_service"] = service if isinstance(service, str) and service else None
    metrics = payload.get("resource_metrics")
    report["resource_metrics"] = dict(metrics) if isinstance(metrics, Mapping) else {}

    status = str(payload.get("status") or "").strip().lower()
    report["artifact_status"] = status if status in ("ready", "startup_error") else "unknown"

    # Age is measured even for artifacts without a readiness status (the runtime
    # error log is one) so the caller can compare the two timestamps.
    moment = _parse_moment(payload.get("generated_at_utc"))
    if moment is None:
        report["application_status"] = "invalid"
        return report

    age = (now - moment).total_seconds()
    report["artifact_age_seconds"] = round(age, 1)
    if age < -_FUTURE_TOLERANCE_SECONDS:
        report["application_status"] = "invalid"
        return report

    report["artifact_fresh"] = age <= max(0, int(max_age_seconds))
    if report["artifact_status"] == "unknown":
        report["application_status"] = "invalid"
    elif status == "startup_error":
        # An old error marker must not fail the verification forever: after a fix
        # ships, nobody may have opened the app yet to record a fresh heartbeat.
        report["application_status"] = "startup_error" if report["artifact_fresh"] else "stale"
    elif report["artifact_fresh"]:
        report["application_status"] = "running"
    else:
        report["application_status"] = "stale"
    return report


def combine_probe_and_readiness(
    http_report: Mapping[str, Any],
    readiness_report: Any,
    runtime_error_report: Any = None,
    *,
    now: datetime,
    max_age_seconds: int,
) -> dict[str, Any]:
    """Reduce HTTP reachability plus the two artifacts to one classification."""
    readiness = classify_readiness_artifact(
        readiness_report, now=now, max_age_seconds=max_age_seconds
    )
    runtime = classify_readiness_artifact(
        runtime_error_report, now=now, max_age_seconds=max_age_seconds
    )

    readiness_age = readiness["artifact_age_seconds"]
    runtime_age = runtime["artifact_age_seconds"]
    runtime_error_newer = bool(
        runtime["artifact_present"]
        and runtime["artifact_fresh"]
        and (
            readiness_age is None
            or (runtime_age is not None and runtime_age < readiness_age)
        )
    )

    def result(health: str, reason: str) -> dict[str, Any]:
        return {
            "deployment_health": health,
            "reason": reason,
            "application_status": readiness["application_status"],
            "artifact_status": readiness["artifact_status"],
            "artifact_age_seconds": readiness_age,
            "artifact_fresh": readiness["artifact_fresh"],
            "build_tag": readiness["build_tag"],
            "build_commit": readiness["build_commit"],
            "build_service": readiness["build_service"],
            "resource_metrics": readiness["resource_metrics"],
            "probe_health": http_report.get("deployment_health"),
            "probe_result": http_report.get("result"),
            "health_endpoint_confirmed": bool(http_report.get("health_endpoint_confirmed")),
            "runtime_error_newer": runtime_error_newer,
            "runtime_error_age_seconds": runtime_age,
        }

    if http_report.get("deployment_reachable") is False:
        return result("unreachable", "The deployment host did not answer the probe.")
    if http_report.get("deployment_health") == "degraded":
        return result(
            "degraded",
            f"The deployment answered with {http_report.get('error') or 'a server error'}.",
        )
    if readiness["application_status"] == "startup_error":
        return result(
            "degraded",
            "The app recorded a startup error in its readiness artifact.",
        )
    if runtime_error_newer:
        return result(
            "degraded",
            "A runtime error was recorded after the last readiness heartbeat.",
        )
    if http_report.get("health_endpoint_confirmed") or readiness["application_status"] == "running":
        return result("running", "The app confirmed a recent successful render.")
    if readiness["application_status"] == "stale" and readiness["artifact_status"] == "startup_error":
        return result(
            "reachable_unverified",
            "The last recorded startup error is older than the freshness window; "
            "the app may have been fixed but has not rendered since.",
        )
    if readiness["application_status"] in ("stale", "missing"):
        return result(
            "reachable_unverified",
            "The host answered but no recent readiness heartbeat exists; "
            "the app may simply have had no session.",
        )
    return result(
        "reachable_unverified",
        "The readiness artifact could not be interpreted, so the app state is unverified.",
    )


def classify_deployed_commit(
    deployed_commit: str | None,
    expected_commit: str | None,
) -> dict[str, Any]:
    """Compare the commit that produced the heartbeat with the expected commit.

    A mismatch is not automatically a fault: Render deploys asynchronously, so
    for a few minutes after a merge the running build is legitimately older than
    the branch head. The caller decides whether the age makes it stale.
    """
    deployed = str(deployed_commit or "").strip().lower()
    expected = str(expected_commit or "").strip().lower()
    if not deployed or not expected:
        return {
            "deployed_commit": deployed or None,
            "expected_commit": expected or None,
            "deployed_commit_matches": None,
            "result": "unknown",
            "note": "The heartbeat or the expected commit is unavailable.",
        }
    matches = expected.startswith(deployed) or deployed.startswith(expected)
    return {
        "deployed_commit": deployed,
        "expected_commit": expected,
        "deployed_commit_matches": matches,
        "result": "match" if matches else "mismatch",
        "note": (
            "The heartbeat names the expected commit."
            if matches
            else "The running build is not the expected commit; a deployment may be pending or failed."
        ),
    }
