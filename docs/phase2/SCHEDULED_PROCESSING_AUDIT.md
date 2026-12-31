# Scheduled processing audit (WS3)

Inventory of every scheduled GitHub Actions workflow in this repository and how
it relates to hibernation, collection, and prediction processing. No workflow
keeps the app or database permanently awake.

## 1. Inventory

| Workflow | Trigger | Bounded? | Hibernation impact |
| --- | --- | --- | --- |
| `tests.yml` | push / pull_request (+ schedule) | CI job, isolated runner, 20-min timeout | none (ephemeral runner) |
| `streamlit-deployment-verification.yml` | schedule | job-pair that boots the app on a SaaS runner and checks deployment; no constant ping | runs on demand, exits |
| `security-scan.yml` | schedule | short-lived scan | none |
| `prediction-ledger-integrity-monitor.yml` | schedule | read-only integrity job against the Lab ledger (bounded) | runs on demand, exits |
| `project-progress-monitor.yml` | schedule | reports committed artefacts | none |
| `autonomous-development.yml` | schedule | development driver | none |
| `cloud-ai-agent-pr-only.yml`, `cloud-agent-auto-retry.yml` | schedule | infra agents | none |
| `scheduled-prediction-jobs.yml` (this PR) | `workflow_dispatch`, schedule **disabled** | bounded prediction-suite job; **opt-in** | none while off |

## 2. Conclusions

1. No scheduler pings the Render app or the database repeatedly. Every
   scheduled item is a discrete GitHub Actions job that starts, does short
   bounded work, and exits. None prevents hibernation.
2. Scheduled prediction processing can therefore be re-added **opt-in** and
   event-driven without changing the no-keep-alive architecture. This PR adds
   `scheduled-prediction-jobs.yml` in exactly that shape: it must be enabled
   explicitly (workflow dispatch) and every run is bounded by a job timeout and
   works against the Prediction Lab store only.
3. The engine's collection continues to rely on its own scheduled workers plus
   on-demand collection (engine side), which are independent of the app's
   hibernation.

## 3. Recommendation

Keep scheduled prediction jobs opt-in until the operator has provisioned the
Lab store and role. Then enable a low-frequency `schedule` and point the job at
`OPENFOOTY_PREDICTION_DATABASE_URL` (a secret), never at the canonical read-only
or owner URLs.