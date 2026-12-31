# Hibernation & Reconnection Test Report

- **Type:** **LOCAL test report.** All runs use mocked connections or a
  throwaway Docker Postgres container. **Nothing here is a live Render or
  Layerbase deployment verification.**
- **Date:** 2026-12-31
- **Subjects:** `database_session.DatabasePool` and the
  `database_connection.pooled_connect` / `pooled_probe` wrappers.

## 1. Approach

Two layers, as the guidelines require:

1. **Offline unit tests** (`tests/test_database_session.py`, mocked):
   - hibernation wake (first N connects fail, then one succeeds);
   - connect timeout / retry / bounded wake window;
   - stale-connection recovery (a severed idle connection is pinged, closed and
     recreated);
   - per-target single-flight wake gate (concurrent callers never overlap
     connection attempts);
   - bounded pool capacity (an extra borrower times out instead of opening an
     unbounded connection) and prompt release;
   - unavailable vs empty: `probe_database`/`pooled_probe` classify
     unreachable, while an empty relation returns 0 rows;
   - app startup imports the module without opening any connection
     (no DB access at import time);
   - pool state never exposes the URL/credential.
2. **A real local lab** (`scripts/local/hibernation_reconnection_lab.py`) that
   starts a disposable Docker Postgres (15-alpine), stops it (simulated
   hibernation), restarts it (simulated wake), and asserts the manager recovers
   **without restarting the application process**.

## 2. Results — mocked offline tests

`python -m pytest tests/test_database_session.py -q`

```
15 passed in 3.28s
```

The full application suite also passes with the module present:
`1929 passed, 4 skipped, 482 subtests passed` (Python 3.13), coverage **84%**
(floor 82%).

## 3. Results — local reconnection lab (real Postgres stop/start)

Machine: sandbox, Docker daemon, `postgres:15-alpine` on localhost:55432.
Three sequential runs (unit: ms).

| Event | Run 1 | Run 2 | Run 3 | Meaning |
| --- | --- | --- | --- | --- |
| `baseline_connected` (rows=1) | 8.7 | 9.3 | 9.8 | warmed canonical-style read works |
| `hibernation_detected_as_unavailable` | 3116 ms | 3112 ms | 3087 ms | server stopped → surfaced as **unavailable** after the bounded 3 s wake window (not as empty data) |
| `reconnected_without_app_restart` | 111 ms | 97 ms | 162 ms | server restarted → pool retried internally (`caller_sleep_attempts=0`) and read rows=1 without an app restart |
| `empty_dataset_reads_as_zero_rows` | 0 | 0 | 0 | existing-but-empty relation reads as **0 rows**, distinct from unavailable |

Interpretation (local, fast server):

- A sleeping database is never presented as an empty dataset: connection
  failures surface as `DatabaseUnavailableError` within the configured wake
  window.
- Reconnection after a server restart is handled **inside the pool** (retry +
  backoff + revalidation); the caller did not have to implement its own retry
  loop.
- Because these are local experiments, the absolute timings (~0.1 s local
  server boot) must not be generalised to Layerbase Free (which can take longer
  to wake); the mechanism, not the wall-clock numbers, is the evidence.
- Idempotent retry safety followed from the immutable, `ON CONFLICT`-keyed
  stages/ledger writers (unchanged in this phase) — verified by the full suite
  and by `prediction_stage_postgres`/`prediction_storage` invariants.

## 4. Coverage of the requirements asked of this phase

| Requirement | Verification |
| --- | --- |
| Automatic wake-on-connect | mocked retry test + lab `reconnected_without_app_restart` |
| Connect/statement timeouts | `connection_options` + `SET statement_timeout` applied post-connect |
| Retry with exponential backoff + jitter | `_backoff_delay` + mocked test |
| Recreate stale connections | ping-on-acquire + `test_stale_pooled_connection_is_revalidated_and_recreated` |
| Handle DB restarts / temporary unavailability | lab stop/start; `DatabaseUnavailableError` |
| Bounded connection pools | pool_max test + `status()` (idle=1 after release) |
| Prompt release | context-manager release → connection reused (created count stable) |
| Respect Layerbase 20-connection budget | pool_max default 4 + global budget; single-flight wake |
| No permanent keep-alive | module has no background ping/threads; revalidation only on acquire |
| App startup independent of DB availability | module import opens no connection; pages connect lazily |
| Distinguish unavailable vs empty | `probe_database`/`pooled_probe` + lab `empty_dataset_reads_as_zero_rows` |
| Recover without restarting the app | lab restart phase |

## 5. Honest limitations

- No live Render/Layerbase wake was exercised (no credentials, no external
  access). Live wiring of the pools to the reader paths and a soak remain
  **operator steps** (`OPERATOR_APPROVAL_LIST.md`).