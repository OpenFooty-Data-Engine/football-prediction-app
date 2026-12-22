# Report retention

> **Historical record.** This document predates the OpenFooty-only cutover and
> still refers to retired providers (`free_fixture`). It is kept for the design
> rationale and audit trail, not as current guidance. Current architecture:
> `docs/OPENFOOTY_ONLY_DATA_ARCHITECTURE.md`; current contract:
> `docs/PREDICTION_LEDGER_CONTRACT.md` and `AGENTS.md`.

## Current policy (2026-12)

Every family except `report_retention.EVIDENCE_REPORTS` is a rolling window:
keep the 50 newest archives, delete at most 10 per upload. The evidence tuple
holds `competition_readiness`, `fixture_history` and `fixture_history_diagnostics`,
whose archives are records rather than logs.

Pruning removes a file from the working tree, not from history: the deleted
archive remains readable in the commit that added it. That is why the cap can
be applied broadly without losing evidence permanently.

Draining a backlog built up before this policy:

```bash
python scripts/prune_runtime_logs.py --report prediction_performance --keep 50
GITHUB_REPORT_TOKEN=... python scripts/prune_runtime_logs.py \
  --report prediction_performance --keep 50 --max-deletions 600 --apply
```

The two sections below describe the earlier per-family policies.

The application and the audit scripts commit generated reports to `reports/`.
Two kinds of archive grow without bound, and each has a policy.

## Runtime logs — pruned automatically

- Location: `reports/streamlit_runtime_logs/archive/<timestamp>.json`
- Policy: keep the **50** newest archives.
- Enforcement: after each successful upload, the app deletes at most **10**
  older archives (`report_retention.prune_report_archives`). Pruning failures
  are ignored so a retention error never hides the original exception.
- Filenames are UTC timestamps, so lexical order is chronological order.

The cap drains gradually: ten deletions per error event. A large backlog needs
one manual run:

```bash
python scripts/prune_runtime_logs.py --keep 50          # dry run, lists only
GITHUB_REPORT_TOKEN=... python scripts/prune_runtime_logs.py \
  --keep 50 --max-deletions 500 --apply
```

The token needs write access to repository contents. `GITHUB_REPORT_TOKEN` is
preferred; `GITHUB_TOKEN` is accepted as a fallback.

## Retained crosswalk audit archives (historical) — pruned by commit

- Location: `reports/free_fixture_crosswalk_audit/archive/<timestamp>.json`
- Policy: keep the **20** newest archives plus `latest.json`, which is a copy
  of the newest archive.
- Each archive is roughly 0.6 MB, so the directory reaches tens of megabytes
  after a few dozen runs.

No new crosswalk archives are generated. The cap was applied on 2026-12-15:
144 archives became 20, and `reports/` went from 133 MB to 59 MB.

Prune with a normal git commit so the deletion is reviewable:

```bash
python - <<'PY'
from pathlib import Path
import subprocess
arch = sorted(Path("reports/free_fixture_crosswalk_audit/archive").glob("*.json"))
subprocess.run(["git", "rm", "-q", "--"] + [str(p) for p in arch[:-20]], check=True)
PY
```

Do not use `scripts/prune_runtime_logs.py` for this. The contents API creates
one commit per deleted file, which is fine for ten log files and wrong for a
hundred archives.

## What pruning does and does not do

Deleting from `HEAD` shrinks checkouts, tarballs and build times. It does not
shrink `.git`, because the blobs remain in history. The repository pack is
small (about 9 MB) because these JSON files compress well, so the visible cost
is the working tree, not clone bandwidth.

Full reclamation needs a history rewrite (`git filter-repo`) and a coordinated
force-push. That is a separate decision and has not been done.

## Not pruned

These are retained deliberately:

- `reports/<report>/latest.json` and other mutable snapshots
- audit and evaluation archives other than the crosswalk directory above, which
  are cited as evidence in the Layer 6–8 audit and the prediction runbook
