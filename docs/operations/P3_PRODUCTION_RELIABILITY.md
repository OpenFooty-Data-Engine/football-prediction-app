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
- Every run publishes structured GitHub step summaries detailing the exact classification (`healthy` or `protected_reachable`), endpoint URL, HTTP status code, and final verification outcome.
