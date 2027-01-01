# Hibernation and connection resilience (WS3, app side)

Render Free spins the app down after inactivity and Layerbase may drop a cold
PostgreSQL connection. The app must recover from every combination without
constant keep-alives, paid infrastructure, or a local filesystem state.

## 1. Principles

- The app **boots with zero database handshakes**; nothing connects at import
  time. All connection work is lazy, on first use. If every DB setting is
  absent the app still renders pages; reads report the empty/unconfigured
  state.
- **Empty is not unavailable.** A reachable database with no rows reads as
  empty (`ABSENT` for an uncreated store, or a normal 0-row read). An
  unreachable database reads as `UNAVAILABLE`. The two are distinguished by
  `prediction_storage.ledger_store_state` /
  `database_connection.read_connection_state` and by tests in
  `tests/test_hibernation_boot.py`.
- **Independent pools.** The canonical read pool and the Prediction Lab pool
  are separate bounded pools (`database_session`); a failure of one cannot
  wedge the other.
- **No keep-alives.** Nothing pings a database periodically. Layerbase and
  Render each wake on demand.
- **Locks are bounded.** The wake-gate is single-flight and time-boxed with
  exponential backoff + jitter; pool size is bounded (default 4) and stays
  inside Layerbase's 20-connection budget.

## 2. Layerbase cold-start and Render spin-down matrix

| Layerbase | Render | Result |
| --- | --- | --- |
| warm | asleep | `app` boots locally (no connect); first render wakes nothing remote; pool acquires on demand. |
| asleep | awake | `acquire()` hits a cold target; the wake-gate single-flight retries with backoff+jitter until the `wake_window`; stale pooled connections are revalidated (`SELECT 1`) and recreated on acquire. |
| asleep | asleep | independent recovery: Render boots with no DB handshake; first DB call triggers the same bounded wake retry. |
| up | up | normal pooled reads. |
| down | up | distinct `unavailable` reads; the app does not spin endless retries (window-bounded) and never renders "empty" for an outage. |
| restarting | up | any dead pooled connection is discarded on acquire (revalidation), never handed out. |

The DB `down` case is surfaced as `UNAVAILABLE` with an operator-facing
message; the empty case is surfaced as `ABSENT`/0-rows. Consumers branch on
state, never on row count alone.

## 3. Pools and retries (current values)

- `DatabasePool` default size 4, `connect_timeout` 15, `statement_timeout` 30,
  `read_only=True`.
- `wake_window` open with single-flight retry: retries with backoff + jitter
  for the configured window, then reports `unavailable`.
- Revalidation query `SELECT 1` with a short timeout on every acquire against a
  previously used connection; a failure discards the connection instead of
  handing it out.

## 4. Operator expectations

- **Do not install a keep-alive.** A scheduler that pokes the app every few
  minutes defeats Render's Free spin-down and is unnecessary.
- Do not give the app the `DATABASE_URL` owner; use
  `OPENFOOTY_APP_READONLY_DATABASE_URL` (WS1 environment matrix).
- Keep the pool default unless you prove a busier workload; Layerbase's shared
  pool budget is 20 connections in the standard deployment.
- Monitor `unavailable` vs `empty` in logs: they mean different things and the
  code keeps them separate.

## 5. Test coverage

- `tests/test_hibernation_boot.py` — unconfigured reads are empty and never
  reach the network; `UNCONFIGURED`/`ABSENT`/`UNAVAILABLE`/`PRESENT` are
  distinct; all key modules import with no DB settings; a probe failure reports
  `unavailable` without exposing credentials.
- Existing Phase 1: `tests/test_database_session.py` (wake-gate, revalidation,
  bounded pool, per-target pools); `tests/test_credential_safety.py`.