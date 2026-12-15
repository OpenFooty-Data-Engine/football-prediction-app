# Report retention

The application commits generated reports to `reports/` through the GitHub
contents API. Only diagnostic runtime logs are pruned. Audit, evaluation and
integrity reports are evidence and keep their full history.

## Runtime logs

- Location: `reports/streamlit_runtime_logs/archive/<timestamp>.json`
- Policy: keep the **50** newest archives.
- Enforcement: after each successful upload, the app deletes at most **10**
  older archives (`report_retention.prune_report_archives`). Pruning failures
  are ignored so a retention error never hides the original exception.
- Filenames are UTC timestamps, so lexical order is chronological order.

The cap drains gradually: ten deletions per error event. A large backlog needs
one manual run.

## Manual drain

Dry-run first; it lists what would be deleted and changes nothing:

```bash
python scripts/prune_runtime_logs.py --keep 50
```

Apply it, raising the per-run limit to clear a backlog in one pass:

```bash
GITHUB_REPORT_TOKEN=... python scripts/prune_runtime_logs.py \
  --keep 50 --max-deletions 500 --apply
```

The token needs write access to repository contents. `GITHUB_REPORT_TOKEN` is
preferred; `GITHUB_TOKEN` is accepted as a fallback.

## Not pruned

Everything else under `reports/` is retained deliberately:

- `reports/<report>/latest.json` and other mutable snapshots
- audit and evaluation archives, which are cited as evidence in the Layer 6–8
  audit and the prediction runbook

The existing ~133 MB of committed reports stays until the owner decides
otherwise. This policy stops growth; it does not rewrite history.
