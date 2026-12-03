# Three-role runtime: review and evidence stages

- **Engineering:** the existing `.github/workflows/cloud-ai-agent-pr-only.yml` remains the bounded proposal/PR path; its existing merge gate remains authoritative.
- **Independent auditor:** a separate workflow will inspect PR metadata and patches through read-only GitHub API access, emitting a report artifact. It must not execute PR code, write repository files, approve, or merge.
- **Evidence review:** a separate workflow will run after the auditor and post one SHA-deduplicated decision packet mentioning the repository owner. It can comment for notification but cannot approve, merge, or change repository contents.

## Trust boundaries

- Auditor permissions: contents, pull requests, and checks read-only. No Cloudflare, database, provider, or private-engine secrets.
- Evidence-review permissions: read-only inspection plus issue-comment permission only. No repository-content write, approval, or merge permission.
- The auditor must check out its trusted script from the PR base SHA, never execute code from the PR head, and inspect the diff through the API.
- The evidence packet must bind to the exact PR head SHA. A new SHA requires a new packet.

These are deterministic policy/evidence checks, not a claim of human-level semantic review. Sensitive paths and possible credential patterns are flagged for specialist review. Notifications are GitHub PR comments; no email, SMS, or external push channel is configured. No fixture collection, provider calls, database writes, predictions, or training occur.