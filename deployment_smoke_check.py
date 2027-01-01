"""Deployment-time application smoke check.

This checks the deployed entry points' syntax and imports the internal modules
used by the app runtime and the prediction path. It does not authenticate to
the live Streamlit session or exercise database connections.

Without ``--deployment-url`` it says nothing about any host, and the report
records ``deployment_verified: false`` so a passing import check can never be
read as proof that the deployment is healthy. With a URL it probes that host's
Streamlit health endpoint, and it refuses any host other than the production
origin: an obsolete deployment address must fail loudly instead of answering
"ok" for a different app.
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

PRODUCTION_ORIGIN = "https://openfooty-football-prediction-app.onrender.com"
HEALTH_PATH = "/_stcore/health"
BUILD_IDENTITY_PATH = "/app/static/build.json"

# Release verification states. Only ``verified`` may pass.
RELEASE_VERIFIED = "verified"
RELEASE_WRONG_ORIGIN = "wrong_origin"
RELEASE_UNHEALTHY = "unhealthy"
RELEASE_IDENTITY_MISSING = "identity_missing"
RELEASE_IDENTITY_INVALID = "identity_invalid"
RELEASE_COMMIT_MISMATCH = "commit_mismatch"
RELEASE_TIMEOUT = "timeout"

FULL_COMMIT = re.compile(r"^[0-9a-f]{40}$")

# Secondary telemetry. The release decision never reads these values: they are
# published in the workflow summary when a heartbeat exists and reported as
# unavailable when it does not.
READINESS_ARTIFACT_PATH = "reports/deployment_readiness/latest.json"
READINESS_MAX_AGE_MINUTES = 180
READINESS_ARTIFACT_MAX_BYTES = 262_144
RESOURCE_METRIC_KEYS = (
    "rss_mb",
    "max_rss_mb",
    "uptime_seconds",
    "cpu_user_seconds",
    "cpu_system_seconds",
    "python_version",
    "streamlit_version",
    "platform",
    "pid",
)

APP_MODULES = (
    # App runtime path (historical module naming).
    "openfooty_neon_reader",
    "openfooty_neon_cache",
    "openfooty_neon_picker_ui",
    "utc_time",
    "openfooty_contract_drift",
    "openfooty_prediction_gate",
    "openfooty_readiness",
    "openfooty_evidence_snapshot",
    "openfooty_freshness_policy",
    "openfooty_v2_contract",
    "openfooty_v2_compatibility",
    "openfooty_v3_contract",
    "openfooty_v3_compatibility",
    "openfooty_identity_bridge",
    "openfooty_competition_readiness",
    "app_report_persistence",
    "deployment_health_probe",
    "build_info",
    "readiness_artifact",
    # Prediction Lab, stage store and model path.
    "prediction_lab_data",
    "prediction_stage_postgres",
    "database_connection",
    "report_retention",
    "schema_migrations",
    "engine",
    "tvd",
    "prediction_evaluation",
    "prediction_storage",
    "prediction_results",
    "player_availability",
    "statistics_coverage",
    "learning_dataset",
    "learning_experiments",
    "learning_readiness_audit",
    "prediction_stage_store",
    "prediction_history_evaluation",
    "probability_mapping",
    "probability_mapping_ordered",
    "dynamic_state",
    "prediction_policy",
    "prediction_stage_readiness",
    "prediction_evidence_consumer",
    "tactical_indicators",
    "prediction_ml_insights",
)

APP_SYMBOLS = {
    "openfooty_neon_reader": (
        "OpenFootyNeonReadError",
        "load_fixture_catalogue",
        "load_fixture_evidence",
    ),
    "openfooty_neon_cache": ("NeonReadCache", "cached_read", "clear_cache"),
    "openfooty_neon_picker_ui": ("render_openfooty_neon_picker",),
    "utc_time": ("as_utc",),
    "openfooty_contract_drift": ("check_contract_drift",),
    "openfooty_prediction_gate": (
        "assess_openfooty_prediction_action",
        "openfooty_stage_mapping_fitted",
    ),
    "openfooty_readiness": ("assess_openfooty_readiness",),
    "openfooty_evidence_snapshot": ("build_openfooty_evidence_snapshot",),
    "openfooty_freshness_policy": ("load_openfooty_freshness_limits",),
    "readiness_artifact": (
        "record_readiness",
        "build_readiness_payload",
        "collect_resource_metrics",
    ),
    "app_report_persistence": (
        "ledger_signature",
        "upload_report_to_github",
        "upload_fixture_diagnostic_to_github",
        "upload_report_once",
        "upload_reports_once_parallel",
    ),
    "prediction_lab_data": ("load_stage_records",),
    "prediction_stage_postgres": (
        "load_prediction_stages",
        "save_prediction_stage",
        "verify_stage_chain",
    ),
    "database_connection": ("connect", "connection_options"),
    "report_retention": ("prune_report_archives", "select_expired_archives"),
    "schema_migrations": ("ensure_schema", "pending_migrations"),
    "prediction_evaluation": (
        "build_availability_snapshot",
        "build_prediction_record",
        "evaluate_prediction_ledger",
        "merge_prediction_records",
    ),
    "prediction_storage": ("load_prediction_ledger", "save_prediction_records"),
    "prediction_results": (
        "verified_final_score",
        "group_completed_fixture_candidates",
        "automatic_result_check_due",
    ),
    "learning_dataset": ("build_learning_dataset",),
    "learning_experiments": ("run_offline_experiments",),
    "learning_readiness_audit": ("build_learning_readiness_audit",),
}


def deployment_origin(value: str) -> str:
    """The normalised HTTPS origin of a deployment URL, or an empty string."""
    text = str(value or "").strip()
    if not text:
        return ""
    parsed = urlparse(text if "://" in text else f"https://{text}")
    if parsed.scheme != "https" or not parsed.netloc:
        return ""
    return f"https://{parsed.netloc.lower()}"


# A suspended Render service cold-starts in about a minute, so a shorter
# timeout reports a healthy deployment as unreachable.
DEFAULT_PROBE_TIMEOUT_SECONDS = 90


def _open_response(opener, request, timeout):
    """Accept either a callable opener or an ``OpenerDirector``."""
    if hasattr(opener, "open"):
        return opener.open(request, timeout=timeout)
    return opener(request, timeout=timeout)


def probe_deployment(
    url: str, *, timeout: int = DEFAULT_PROBE_TIMEOUT_SECONDS, opener=None
) -> dict:
    """Probe one host's Streamlit health endpoint; never raise."""
    origin = deployment_origin(url)
    if not origin:
        return {
            "check": "deployment:health",
            "status": "fail",
            "error_type": "InvalidDeploymentUrl",
        }
    if origin != PRODUCTION_ORIGIN:
        # Checking a retired or staging address proves nothing about production,
        # so it is a failure rather than a pass for "some host answered".
        return {
            "check": "deployment:health",
            "status": "fail",
            "error_type": "UnexpectedDeploymentHost",
            "checked_origin": origin,
            "expected_origin": PRODUCTION_ORIGIN,
        }
    request = Request(
        f"{origin}{HEALTH_PATH}",
        headers={"User-Agent": "OpenFooty-Deployment-Smoke-Check/1.3"},
    )
    open_url = opener or urlopen
    try:
        with _open_response(open_url, request, timeout) as response:
            status = response.status
            body = response.read(256).decode("utf-8", errors="replace").strip()
    except HTTPError as exc:
        if 300 <= exc.code < 400:
            # A redirect hands the answer to another host, so it proves nothing
            # about this one. Only the hostname is recorded, never the URL.
            location = exc.headers.get("Location", "") if exc.headers else ""
            return {
                "check": "deployment:health",
                "status": "fail",
                "error_type": "RedirectedDeployment",
                "checked_origin": origin,
                "http_status": exc.code,
                "redirect_host": urlparse(location).netloc.lower(),
            }
        status = exc.code
        body = exc.read(256).decode("utf-8", errors="replace").strip()
    except (URLError, TimeoutError, OSError) as exc:
        return {
            "check": "deployment:health",
            "status": "fail",
            "error_type": type(exc).__name__,
            "checked_origin": origin,
        }
    healthy = status == 200 and body.lower() == "ok"
    return {
        "check": "deployment:health",
        "status": "pass" if healthy else "fail",
        "checked_origin": origin,
        "http_status": status,
        **({} if healthy else {"error_type": "UnhealthyDeployment"}),
    }


class _RejectRedirect(HTTPRedirectHandler):
    """A redirect is a different host answering, so it is never followed.

    urllib follows redirects by default, which would let any host that replies
    with a 3xx decide what the verifier ends up reading.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _default_opener():
    return build_opener(_RejectRedirect())


def resolve_expected_origin(configured: str | None = None) -> str:
    """The one production origin, or a failure.

    The origin is not configurable per run: an unexpected value means the check
    is aimed somewhere other than production, and a check of another host cannot
    establish anything about production.
    """
    origin = deployment_origin(configured or "") if configured else PRODUCTION_ORIGIN
    if not origin:
        raise ValueError("InvalidDeploymentUrl")
    if origin != PRODUCTION_ORIGIN:
        raise ValueError("UnexpectedDeploymentHost")
    return origin


def full_commit(value: str) -> str:
    """A complete 40-character commit, or an empty string.

    A short SHA cannot distinguish two commits, so it is not an identity.
    """
    text = str(value or "").strip().lower()
    return text if FULL_COMMIT.match(text) else ""


def compare_commits(expected: str, deployed: str) -> str:
    """``match``, ``mismatch`` or ``unknown`` for two full commits."""
    expected_commit = full_commit(expected)
    deployed_commit = full_commit(deployed)
    if not expected_commit or not deployed_commit:
        return "unknown"
    return "match" if expected_commit == deployed_commit else "mismatch"


def probe_build_identity(
    origin: str,
    *,
    timeout: int = DEFAULT_PROBE_TIMEOUT_SECONDS,
    opener=None,
) -> dict:
    """Read the published build document; never raise.

    Only the documented keys are returned. A document that carries anything
    else is rejected rather than partially trusted, because an unexpected key is
    how configuration would leak into a public endpoint.
    """
    request = Request(
        f"{origin}{BUILD_IDENTITY_PATH}",
        headers={"User-Agent": "OpenFooty-Deployment-Smoke-Check/1.4"},
    )
    open_url = opener or _default_opener()
    try:
        with _open_response(open_url, request, timeout) as response:
            status = response.status
            body = response.read(4096)
    except HTTPError as exc:
        return {
            "status": "absent",
            "error_type": "BuildIdentityUnavailable",
            "http_status": exc.code,
        }
    except (URLError, TimeoutError, OSError) as exc:
        return {"status": "absent", "error_type": type(exc).__name__}
    if status != 200:
        return {
            "status": "absent",
            "error_type": "BuildIdentityUnavailable",
            "http_status": status,
        }
    try:
        document = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        # Streamlit answers an unpublished static path with the application
        # shell, so a non-JSON 200 means the document is not published here — not
        # that a corrupt document was found.
        return {"status": "absent", "error_type": "BuildIdentityNotPublished"}
    if not isinstance(document, dict):
        return {"status": "invalid", "error_type": "MalformedBuildIdentity"}
    try:
        from build_info import PUBLIC_IDENTITY_KEYS
    except Exception:  # noqa: BLE001 - identity keys are a local detail
        PUBLIC_IDENTITY_KEYS = frozenset()
    unexpected = set(document) - set(PUBLIC_IDENTITY_KEYS)
    if unexpected:
        return {
            "status": "invalid",
            "error_type": "UnexpectedBuildIdentityField",
            "field_count": len(unexpected),
        }
    if not full_commit(document.get("commit", "")):
        return {"status": "invalid", "error_type": "MissingBuildCommit"}
    return {
        "status": "present",
        "commit": full_commit(document.get("commit", "")),
        "built_at_utc": str(document.get("built_at_utc") or ""),
        "python": str(document.get("python") or ""),
        "environment": str(document.get("environment") or ""),
    }


def load_readiness_artifact(path: str | Path) -> tuple[dict | None, str]:
    """Read the published heartbeat without trusting it.

    Returns ``(payload, reason)``. ``reason`` is empty when a payload was read
    and names the failure otherwise, so the summary can say why telemetry is
    unavailable instead of showing an empty block.
    """
    try:
        artifact = Path(str(path))
    except (TypeError, ValueError):
        return None, "unreadable"
    if not str(path or "").strip():
        return None, "not_configured"
    try:
        if artifact.stat().st_size > READINESS_ARTIFACT_MAX_BYTES:
            return None, "oversized"
        raw = artifact.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None, "not_published"
    except (OSError, UnicodeDecodeError):
        return None, "unreadable"
    try:
        payload = json.loads(raw)
    except ValueError:
        return None, "malformed"
    if not isinstance(payload, dict) or not payload:
        return None, "malformed"
    return payload, ""


def summarize_resource_metrics(
    payload: dict | None,
    *,
    reason: str = "",
    now: datetime | None = None,
    max_age_minutes: float = READINESS_MAX_AGE_MINUTES,
    source: str = READINESS_ARTIFACT_PATH,
) -> dict:
    """Describe the heartbeat's resource metrics. Never affects the release."""
    from deployment_health_probe import classify_readiness_artifact

    report: dict = {
        "source": source,
        "available": False,
        "reason": reason or "not_published",
        "message": "",
        "metrics": {},
        "missing_metrics": list(RESOURCE_METRIC_KEYS),
        "artifact_age_seconds": None,
        "artifact_stale": False,
        "build_tag": None,
        "build_commit": None,
        # Stated explicitly so no reader can mistake telemetry for a gate.
        "affects_release_verification": False,
    }
    if reason:
        report["message"] = {
            "not_configured": "no readiness artifact path was given",
            "not_published": "no readiness heartbeat has been published",
            "unreadable": "the readiness heartbeat could not be read",
            "malformed": "the readiness heartbeat is not a usable document",
            "oversized": "the readiness heartbeat is larger than this check accepts",
        }.get(reason, "the readiness heartbeat is unavailable")
        return report

    classified = classify_readiness_artifact(
        payload,
        now=now or datetime.now(UTC),
        max_age_seconds=int(float(max_age_minutes) * 60),
    )
    metrics = classified.get("resource_metrics") or {}
    report["metrics"] = {
        key: metrics[key] for key in RESOURCE_METRIC_KEYS if key in metrics
    }
    report["missing_metrics"] = [
        key for key in RESOURCE_METRIC_KEYS if key not in report["metrics"]
    ]
    report["artifact_age_seconds"] = classified.get("artifact_age_seconds")
    report["artifact_stale"] = not classified.get("artifact_fresh", False)
    report["build_tag"] = classified.get("build_tag")
    report["build_commit"] = classified.get("build_commit")
    report["available"] = bool(report["metrics"])
    if report["available"]:
        report["reason"] = "published"
        report["message"] = "from the last published readiness heartbeat; " + (
            "stale, so it describes an earlier process"
            if report["artifact_stale"]
            else "fresh"
        )
    else:
        report["reason"] = "no_metrics"
        report["message"] = "the readiness heartbeat carries no resource metrics"
    return report


def resource_metrics_markdown(metrics: dict) -> str:
    """The workflow summary block. Unavailable telemetry is said plainly."""
    lines = ["\n### Resource metrics\n"]
    if metrics.get("available"):
        labels = {
            "rss_mb": "RSS (MB)",
            "max_rss_mb": "Peak RSS (MB)",
            "uptime_seconds": "Uptime (s)",
            "cpu_user_seconds": "CPU user (s)",
            "cpu_system_seconds": "CPU system (s)",
            "python_version": "Python",
            "streamlit_version": "Streamlit",
            "platform": "Platform",
            "pid": "PID",
        }
        for key in RESOURCE_METRIC_KEYS:
            if key in metrics["metrics"]:
                lines.append(f"- {labels[key]}: `{metrics['metrics'][key]}`\n")
        if metrics.get("missing_metrics"):
            lines.append(
                "- Not reported by this heartbeat: "
                + ", ".join(f"`{key}`" for key in metrics["missing_metrics"])
                + "\n"
            )
        if metrics.get("build_commit"):
            lines.append(f"- Heartbeat build: `{metrics['build_commit']}`\n")
        if metrics.get("artifact_age_seconds") is not None:
            lines.append(
                f"- Heartbeat age: `{metrics['artifact_age_seconds']}` s"
                f" (stale: `{str(bool(metrics.get('artifact_stale'))).lower()}`)\n"
            )
    else:
        lines.append(
            f"- Unavailable: {metrics.get('message') or 'no readiness heartbeat'}"
            f" (`{metrics.get('reason')}`)\n"
        )
    lines.append(
        "\n> Resource metrics are secondary telemetry. They never turn an "
        "unverified release into a pass, and a missing heartbeat is reported "
        "here as unavailable rather than treated as a successful deployment.\n"
    )
    return "".join(lines)


def _decide_release(
    expected_commit: str,
    *,
    origin: str | None = None,
    max_wait_seconds: float = 600,
    interval_seconds: float = 30,
    health_probe=None,
    identity_probe=None,
    sleep=time.sleep,
    clock=lambda: datetime.now(UTC),
) -> dict:
    """Decide whether production is serving the expected commit.

    A reachable host running an older commit is a failed release, so every
    outcome other than ``verified`` is a failure. Nothing here retries past the
    window: a deploy that never lands must end in a failure, not in a pass.
    """
    expected = full_commit(expected_commit)
    if not expected:
        return {
            "state": RELEASE_IDENTITY_INVALID,
            "error_type": "MalformedExpectedCommit",
            "expected_commit": str(expected_commit or ""),
        }
    try:
        target = resolve_expected_origin(origin)
    except ValueError as error:
        return {"state": RELEASE_WRONG_ORIGIN, "error_type": str(error)}

    probe_health = health_probe or (
        lambda url: probe_deployment(url, opener=opener_for_health())
    )
    probe_identity = identity_probe or probe_build_identity

    started = clock()
    deadline = started.timestamp() + max_wait_seconds
    observations = []
    last = {}
    while True:
        observed_at = clock().isoformat()
        health = probe_health(target)
        if health.get("status") != "pass":
            last = {
                "state": RELEASE_WRONG_ORIGIN
                if health.get("error_type")
                in {
                    "UnexpectedDeploymentHost",
                    "InvalidDeploymentUrl",
                    "RedirectedDeployment",
                }
                else RELEASE_UNHEALTHY,
                "error_type": health.get("error_type"),
                "http_status": health.get("http_status"),
            }
        else:
            identity = probe_identity(target)
            if identity.get("status") == "absent":
                last = {
                    "state": RELEASE_IDENTITY_MISSING,
                    "error_type": identity.get("error_type"),
                    "http_status": identity.get("http_status"),
                }
            elif identity.get("status") != "present":
                last = {
                    "state": RELEASE_IDENTITY_INVALID,
                    "error_type": identity.get("error_type"),
                }
            else:
                observed_commit = identity.get("commit", "")
                comparison = compare_commits(expected, observed_commit)
                if comparison == "match":
                    return {
                        "state": RELEASE_VERIFIED,
                        "expected_commit": expected,
                        "deployed_commit": observed_commit,
                        "built_at_utc": identity.get("built_at_utc"),
                        "python": identity.get("python"),
                        "environment": identity.get("environment"),
                        "waited_seconds": round(
                            clock().timestamp() - started.timestamp()
                        ),
                        "observations": observations,
                    }
                last = {
                    "state": RELEASE_COMMIT_MISMATCH
                    if comparison == "mismatch"
                    else RELEASE_IDENTITY_INVALID,
                    "error_type": "DeployedCommitMismatch"
                    if comparison == "mismatch"
                    else "UnusableDeployedCommit",
                    "deployed_commit": observed_commit,
                }
        observations.append({"observed_at_utc": observed_at, **last})
        if clock().timestamp() >= deadline:
            return {
                "state": RELEASE_TIMEOUT
                if last["state"] == RELEASE_COMMIT_MISMATCH
                else last["state"],
                "expected_commit": expected,
                "last": last,
                "waited_seconds": round(clock().timestamp() - started.timestamp()),
                "observations": observations,
            }
        sleep(interval_seconds)


def verify_release(
    expected_commit: str,
    *,
    origin: str | None = None,
    max_wait_seconds: float = 600,
    interval_seconds: float = 30,
    health_probe=None,
    identity_probe=None,
    sleep=time.sleep,
    clock=lambda: datetime.now(UTC),
    readiness_artifact_path: str | Path = READINESS_ARTIFACT_PATH,
    readiness_max_age_minutes: float = READINESS_MAX_AGE_MINUTES,
    now: datetime | None = None,
) -> dict:
    """Decide whether production is serving the expected commit.

    Only ``verified`` passes, and telemetry never changes that: the resource
    metrics block is attached for reporting, so a missing heartbeat leaves the
    decision exactly as it would be without one.
    """
    payload, reason = load_readiness_artifact(readiness_artifact_path)
    telemetry = summarize_resource_metrics(
        payload,
        reason=reason,
        now=now,
        max_age_minutes=readiness_max_age_minutes,
        source=str(readiness_artifact_path),
    )
    decision = _decide_release(
        expected_commit,
        origin=origin,
        max_wait_seconds=max_wait_seconds,
        interval_seconds=interval_seconds,
        health_probe=health_probe,
        identity_probe=identity_probe,
        sleep=sleep,
        clock=clock,
    )
    return decision | {"resource_metrics": telemetry}


def opener_for_health():
    return _default_opener()


def _environment_float(name: str, default: float) -> float:
    """Read a numeric default. An empty or malformed value means the default.

    A workflow exports a variable as an empty string when the repository
    variable is unset, so a blank value must not crash the verifier.
    """
    raw = str(os.environ.get(name, "")).strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _report_metrics(arguments) -> dict:
    payload, reason = load_readiness_artifact(arguments.readiness_artifact)
    return summarize_resource_metrics(
        payload,
        reason=reason,
        max_age_minutes=arguments.max_readiness_age_minutes,
        source=str(arguments.readiness_artifact),
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--deployment-url",
        default=os.environ.get("OPENFOOTY_DEPLOYMENT_URL", ""),
        help=(
            "Probe this deployment's health endpoint. Only the production origin "
            "is accepted."
        ),
    )
    parser.add_argument(
        "--expected-commit",
        default=os.environ.get("OPENFOOTY_EXPECTED_COMMIT", ""),
        help=(
            "The release being verified. When given, the check fails unless the "
            "host serves exactly this commit."
        ),
    )
    parser.add_argument(
        "--max-wait-seconds",
        type=float,
        default=_environment_float("OPENFOOTY_RELEASE_WAIT_SECONDS", 600.0),
        help="How long a deploy may take before the release is a failure.",
    )
    parser.add_argument(
        "--interval-seconds",
        type=float,
        default=_environment_float("OPENFOOTY_RELEASE_INTERVAL_SECONDS", 30.0),
        help="Delay between release observations.",
    )
    parser.add_argument(
        "--readiness-artifact",
        default=READINESS_ARTIFACT_PATH,
        help=(
            "Published readiness heartbeat to read resource metrics from. "
            "Telemetry only: it never changes the release decision."
        ),
    )
    parser.add_argument(
        "--max-readiness-age-minutes",
        type=float,
        default=_environment_float(
            "READINESS_MAX_AGE_MINUTES", float(READINESS_MAX_AGE_MINUTES)
        ),
        help="How old the heartbeat may be and still count as fresh telemetry.",
    )
    parser.add_argument(
        "--metrics-summary",
        default="",
        help=(
            "Append the resource-metrics block to this file (typically "
            "GITHUB_STEP_SUMMARY) and exit without probing anything."
        ),
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    arguments = build_parser().parse_args(argv)

    if arguments.metrics_summary:
        payload, reason = load_readiness_artifact(arguments.readiness_artifact)
        metrics = summarize_resource_metrics(
            payload,
            reason=reason,
            max_age_minutes=arguments.max_readiness_age_minutes,
            source=str(arguments.readiness_artifact),
        )
        Path(arguments.metrics_summary).open("a", encoding="utf-8").write(
            resource_metrics_markdown(metrics)
        )
        print(json.dumps(metrics, indent=2))
        return 0
    checks = []
    app_path = Path(__file__).with_name("app.py")
    try:
        source = app_path.read_text(encoding="utf-8")
        compile(source, str(app_path), "exec")
        checks.append({"id": "app_entrypoint_syntax", "status": "pass"})
    except Exception as exc:  # noqa: BLE001
        checks.append(
            {
                "id": "app_entrypoint_syntax",
                "status": "fail",
                "error_type": type(exc).__name__,
                "line": getattr(exc, "lineno", None),
            }
        )

    for module_name in APP_MODULES:
        try:
            importlib.import_module(module_name)
            checks.append({"id": f"import:{module_name}", "status": "pass"})
        except Exception as exc:  # noqa: BLE001
            # Do not print exception messages: third-party errors can contain
            # connection details or credential-bearing URLs.
            checks.append(
                {
                    "id": f"import:{module_name}",
                    "status": "fail",
                    "error_type": type(exc).__name__,
                }
            )

    for module_name, symbol_names in APP_SYMBOLS.items():
        try:
            module = importlib.import_module(module_name)
            for symbol_name in symbol_names:
                status = (
                    "pass" if callable(getattr(module, symbol_name, None)) else "fail"
                )
                check = {"id": f"symbol:{module_name}.{symbol_name}", "status": status}
                if status == "fail":
                    check["error_type"] = "MissingOrNonCallableSymbol"
                checks.append(check)
        except Exception as exc:  # noqa: BLE001
            checks.append(
                {
                    "id": f"symbols:{module_name}",
                    "status": "fail",
                    "error_type": type(exc).__name__,
                }
            )

    readonly_url = str(
        os.environ.get("OPENFOOTY_APP_READONLY_DATABASE_URL") or ""
    ).strip()
    if readonly_url:
        try:
            from openfooty_contract_drift import check_contract_drift

            drift = check_contract_drift(readonly_url)
            checks.append(
                {
                    "id": "openfooty_contract_drift",
                    "status": "pass" if drift["status"] in {"pass", "warn"} else "fail",
                    "drift_status": drift["status"],
                }
            )
        except Exception as exc:  # noqa: BLE001
            checks.append(
                {
                    "id": "openfooty_contract_drift",
                    "status": "fail",
                    "error_type": type(exc).__name__,
                }
            )

    requested_url = str(arguments.deployment_url or "").strip()
    deployment_probe = None
    if requested_url:
        deployment_probe = probe_deployment(requested_url)
        checks.append(
            {key: value for key, value in deployment_probe.items() if key != "check"}
            | {"id": deployment_probe["check"]}
        )

    expected_commit = str(arguments.expected_commit or "").strip()
    release = None
    if requested_url or expected_commit:
        release = (
            verify_release(
                expected_commit,
                origin=requested_url or None,
                max_wait_seconds=arguments.max_wait_seconds,
                interval_seconds=arguments.interval_seconds,
                readiness_artifact_path=arguments.readiness_artifact,
                readiness_max_age_minutes=arguments.max_readiness_age_minutes,
            )
            if expected_commit
            else {
                "state": RELEASE_IDENTITY_MISSING,
                "error_type": "NoExpectedCommit",
            }
        )

    failed = [check for check in checks if check["status"] == "fail"]
    # Health is only verified when a host was actually probed and answered; a
    # verified release implies the health probe passed on the way.
    release_verified = bool(release and release.get("state") == RELEASE_VERIFIED)
    deployment_verified = release_verified or bool(
        deployment_probe and deployment_probe["status"] == "pass"
    )
    report = {
        "operation": "application_code_smoke_check",
        "checked_at_utc": datetime.now(UTC).isoformat(),
        "status": "fail" if failed else "pass",
        "checks_passed": len(checks) - len(failed),
        "checks_failed": len(failed),
        "deployment_url": requested_url or None,
        "deployment_verified": deployment_verified,
        "expected_commit": expected_commit or None,
        "release_verified": release_verified,
        "release": release,
        "resource_metrics": (release or {}).get("resource_metrics")
        or _report_metrics(arguments),
        "checks": checks,
        "scope": (
            "Entry-point syntax and imports of app.py, the app runtime and the "
            "prediction path. Does not authenticate to the live Streamlit session "
            "or test database connectivity. A passing import check is not evidence "
            "that any deployment is healthy: read deployment_verified for that, "
            "and release_verified together with the release block for the deployed "
            "commit."
        ),
    }
    print(json.dumps(report, indent=2))
    # A release check fails closed: a verified release is the only pass.
    if release is not None and not release_verified:
        return 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
