# Security policy

## Supported version

The `main` branch and the Streamlit Cloud deployment built from it are the only
supported versions. Fixes land on `main`.

## Reporting a vulnerability

Use GitHub private vulnerability reporting: open the **Security** tab of this
repository and choose **Report a vulnerability**. If that option is unavailable,
open a regular issue that asks the maintainers for a private channel and do not
include exploit details in it.

Please do not open a public issue that contains credentials, personal data,
database contents or a working exploit.

## What to report

- Credential exposure: `GITHUB_REPORT_TOKEN`,
  `OPENFOOTY_APP_READONLY_DATABASE_URL`, `DATABASE_URL`,
  `PROVIDER_DATABASE_URL` or any Streamlit secret.
- Access to prediction, provider or audit data that should not be reachable.
- Injection or request-forgery paths in the Streamlit app.
- Weaknesses in the redaction applied to runtime traces before upload.
- CI workflows that could be made to run untrusted code with repository secrets.

## Controls already in place

- No credentials in the repository; configuration comes from Streamlit Secrets
  and GitHub Actions secrets.
- Runtime tracebacks are redacted for secrets, bearer tokens and database URLs
  before upload.
- Database connections go through `database_connection.connect`, which retries
  transient failures and requires TLS for remote hosts, including keyword DSNs.
- Streamlit runs with CORS and XSRF protection enabled
  (`.streamlit/config.toml`).
- CI runs with `contents: read`, plus Dependabot and `pip-audit` dependency
  scanning.
- The prediction ledger and forecast stages are append-only: records are keyed
  by stable IDs and rewrites are rejected.
- Diagnostic runtime logs are pruned to the 50 newest archives
  (`docs/REPORT_RETENTION.md`).

## Out of scope

- Reports under `reports/` are generated artifacts; they contain no credentials
  by design, but treat them as public.
- The read-only Neon picker does not execute models or write to the ledger.
