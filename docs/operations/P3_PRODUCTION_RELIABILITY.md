# P3 Production Reliability and Operational Plan

## Overview
This operational plan defines the production reliability standards, monitoring cadences, and verification boundaries for the football prediction application and its scheduled health monitors.

## Monitoring Cadence and Schedules
- **Cadence:** The Streamlit deployment verification workflow runs on a 30-minute schedule (`*/30 * * * *`), via manual `workflow_dispatch`, and upon successful completion of Python test workflows on the main branch.
- **Bounded Retries:** The deployment probe performs up to 18 retry attempts with 20-second backoff intervals per execution run, preventing infinite loops while ensuring transient network blips do not cause false deployment alerts.

## Security and Authentication Boundaries
- Auth-protected routes and authentication redirects (such as Streamlit auth walls) are explicitly classified as `protected_reachable`. They are never misreported as unauthenticated healthy endpoints.
- The probe inspects HTTP status codes and response bodies without following redirects, ensuring integrity and security conformance.
- No secrets, credentials, or sensitive operational data are exposed in workflow logs or step summaries.

## Operational Verification
- Every run publishes a structured GitHub step summary with the release state, the expected and deployed commits, the deployed interpreter and the health result. The `running` / `degraded` / `reachable_unverified` / `unreachable` classifier described below belongs to the optional heartbeat path and no longer decides the workflow.

## Readiness artifact and resource metrics

The app writes `reports/deployment_readiness/latest.json`, plus a timestamped copy under `reports/deployment_readiness/archive/`, through the same `GITHUB_REPORT_TOKEN` path it already uses for runtime logs.

- `status: "ready"` is written after a page renders completely. The timestamp is floored to a 30-minute bucket, `upload_report_once` dedups within a session, and the app skips the write when the published heartbeat is already fresh, so ordinary Streamlit reruns do not each create a commit.
- `status: "startup_error"` is written on the startup-error path and carries the same redacted traceback that goes to `reports/streamlit_runtime_logs`. It is never bucketed, so an error marker is always newer than the last heartbeat.

Each artifact carries `build_tag` and `resource_metrics`: `rss_mb`, `max_rss_mb`, `cpu_user_seconds`, `cpu_system_seconds`, `uptime_seconds`, `pid`, `python_version`, `streamlit_version` and `platform`. The metrics come from the standard library (`/proc/self/status`, `resource.getrusage`); when a reader is unavailable the field is `null` rather than an error. No football data, prediction record or secret is written.

`report_retention.py` prunes this archive under the same keep-50 / prune-10 policy as the runtime logs: `python scripts/prune_runtime_logs.py --report deployment_readiness`.

## Deployment classifications

> **Superseded for the verification workflow.** The workflow now decides with `deployment_smoke_check.verify_release`, which is fail-closed: only `verified` (health answered and production serves the expected full commit) passes. `reachable_unverified` is not a passing state there. The classifier below remains available for the optional readiness heartbeat and describes the artifact path, not the current release decision. See `docs/DEPLOYMENT_AUTOMATION.md`.

The classifier combines the unauthenticated HTTP probe with both artifacts and reports exactly one classification.

| Classification | Meaning | Exit code |
|---|---|---|
| `running` | A fresh `ready` heartbeat, or a confirmed `200 ok` health endpoint, with no newer runtime error | 0 |
| `degraded` | HTTP 5xx, a *fresh* `startup_error` artifact, or a runtime error newer than the heartbeat | 1 |
| `reachable_unverified` | The host answered but no fresh heartbeat exists, or the artifact could not be read | 0, with an explicit note in the summary |
| `unreachable` | The host did not answer after 18 attempts | 1 |

`READINESS_MAX_AGE_MINUTES` is a repository variable (default `180`). The verification workflow now uses it only to label the resource-metrics block fresh or stale; it no longer decides whether the deployment passes.

A `startup_error` marker expires with the same window. While it is fresh it reports `degraded`; once it is older than the window it reports `reachable_unverified`, because a fix may have shipped without anyone opening the app to record a new heartbeat. Otherwise a single historical crash would fail every run until a visitor arrived.

Every artifact carries `build_tag` from `build_info.py`, which is also the value the app renders as its deployment caption. The probe surfaces it and the step summary prints it, so a heartbeat can be tied to the build that produced it.

## Freshness caveat

The Streamlit script only executes when a session connects, so a heartbeat proves the app rendered successfully at that moment, not continuous liveness. A deployment with no recent visitors therefore reports `reachable_unverified` rather than failing, which is deliberate: silence is not evidence of a crash.

Two blind spots remain, and this work does not close them. A syntax error in `app.py` itself prevents the app from starting before any artifact can be written, and a missing or expired `GITHUB_REPORT_TOKEN` stops all artifact writes. An unauthenticated probe cannot distinguish either case from an idle app.
