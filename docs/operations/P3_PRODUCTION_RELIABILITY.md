# P3 — Production reliability and observability

P3 is about the football product staying trustworthy after code has passed tests. It does not change model weights, provider selection, fixture scope, predictions, or production data.

## Current controls

- `.github/workflows/tests.yml` runs compile, unit, and application import/smoke checks on pushes and pull requests.
- `.github/workflows/streamlit-deployment-verification.yml` checks the deployed Streamlit endpoint after successful main-branch Python tests and on manual dispatch.
- The deployment verification workflow now also runs every six hours, so production drift is checked even when no code is pushed.
- `.github/workflows/project-progress-monitor.yml` samples workflow and PR status every 30 minutes and publishes only material changes.
- Engine readiness reports are archived as GitHub Actions artifacts and in the diagnostics archive branch.

A protected Streamlit route is reported as reachable-but-unverified, not as proof that an authenticated user session or the prediction workflow works.

## P3 workstreams and acceptance gates

### P3.1 — Deployment and service health
- Keep scheduled and post-deployment reachability checks.
- Distinguish healthy endpoint responses from authentication-protected responses, server errors, and timeouts.
- Preserve timestamp, endpoint, classification, and run URL in the Actions summary.
- Gate: repeated scheduled checks produce a traceable status history; outages fail visibly and recoveries are observable.

### P3.2 — Football data-pipeline monitoring
- Add explicit checks for upcoming-fixture discovery freshness, provider success/failure rates, quota/rate-limit responses, and source-level record counts.
- Keep provider failures separate; one provider's failure must not be hidden by another provider's success.
- Detect missing or stale fixture/statistics inputs without imputing data.
- Gate: each collection cycle records per-provider status, freshness, counts, and failure reason; stale or missing critical inputs block prediction readiness.

### P3.3 — Prediction and model regression monitoring
- Run deterministic offline regression fixtures for prediction outputs and input contracts.
- Track calibration metrics (including Brier score) only when settled outcomes and sufficient sample sizes exist.
- Compare model versions and report drift; do not auto-change model weights.
- Gate: every model change has reproducible regression evidence and a post-match evaluation path.

### P3.4 — Recovery and operational evidence
- Persist run identifiers, checkpoints, timestamps, and failure causes for collection and prediction jobs.
- Resume only from validated checkpoints; retries must be bounded and idempotent.
- Archive machine-readable reports and human-readable summaries for failed and successful runs.
- Gate: interrupted jobs can resume safely without duplicate fixtures, duplicate predictions, or false-success reports.

### P3.5 — Cost and latency guardrails
- Measure provider request counts, retry counts, workflow duration, and agent/model usage where available.
- Set alert thresholds only after collecting a baseline; do not invent budgets or silently reduce data coverage.
- Gate: slowdowns, retry storms, and quota exhaustion are visible before they compromise collection or prediction.

## Operating rules

1. A green workflow is evidence only for the checks it actually ran.
2. A reachable web host is not proof that fixture discovery, database access, or prediction generation works.
3. Provider-specific failures remain visible; no silent fallback may convert missing evidence into success.
4. Failed runs retain logs and reports, then retry only within explicit limits.
5. No production data, credentials, model weights, or prediction history are modified by health checks.
6. P3 completion requires an independent review of the monitoring evidence and a documented recovery drill.
