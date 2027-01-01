#!/usr/bin/env python3
"""Local hibernation/reconnection lab for the database session manager.

This lab simulates Layerbase Free hibernation with a throwaway Docker Postgres
container: it stops the container (server unreachable), restarts it (server
waking), and verifies the pool recovers *without restarting the application*.
It never touches the live Layerbase database. Results are printed as JSON lines
so docs/remediation can quote exact timings.

Requirements: docker (daemon running), psycopg installed. Not used by CI.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from database_session import DatabasePool, DatabaseUnavailableError  # noqa: E402

IMAGE = "postgres:15-alpine"
CONTAINER = "openfooty-hibernation-lab"
PORT = "55432"
URL = f"postgresql://postgres:postgres@localhost:{PORT}/appdb"

# Sub-second backoff so a locally booting Postgres is caught quickly while the
# wake window still exercises the retry path (the live Layerbase targets are
# slower and use the documented defaults).
POOL_KWARGS = {
    "connect_timeout": 2,
    "wake_window": 30.0,
    "pool_max": 4,
    "backoff_base": 0.1,
    "backoff_cap": 1.0,
}
# A short-wake pool proves a target that stays down is surfaced as "unavailable"
# within a bounded time instead of hanging a page.
DOWN_POOL_KWARGS = {
    "connect_timeout": 1,
    "wake_window": 3.0,
    "pool_max": 1,
    "backoff_base": 0.05,
    "backoff_cap": 0.2,
}


def sh(*args, check: bool = True) -> subprocess.CompletedProcess:
    result = subprocess.run(list(args), capture_output=True, text=True)
    if check and result.returncode != 0:
        raise RuntimeError(f"{args[0]} failed: {result.stderr}\n{result.stdout}")
    return result


def emit(event: str, **fields) -> None:
    print(json.dumps({"event": event, **fields}, sort_keys=True), flush=True)


def read_rows(pool: DatabasePool, sql: str = "SELECT count(*) FROM sandbox_items"):
    with pool.acquire() as connection:
        with connection.cursor() as cursor:
            cursor.execute(sql)
            return cursor.fetchone()[0]


def main() -> int:
    sh("sudo", "docker", "rm", "-f", CONTAINER, check=False)
    sh(
        "sudo", "docker", "run", "-d", "--name", CONTAINER,
        "-e", "POSTGRES_PASSWORD=postgres",
        "-e", "POSTGRES_DB=appdb",
        "-p", f"{PORT}:5432",
        IMAGE,
    )

    # Warm up until Postgres accepts connections.
    warm = DatabasePool(URL, read_only=True, **POOL_KWARGS)
    deadline = time.monotonic() + 60
    while True:
        try:
            with warm.acquire():
                pass
            break
        except Exception:  # noqa: BLE001 - server is still booting
            if time.monotonic() >= deadline:
                print("fatal: postgres never became ready", file=sys.stderr)
                return 1
            time.sleep(0.3)
    # Seed tiny tables so reads return a real row count. Seeding uses a plain
    # read-write postgres connection, not the read-only pool under test.
    import psycopg

    with psycopg.connect(URL) as connection:
        with connection.cursor() as cursor:
            cursor.execute("CREATE TABLE IF NOT EXISTS sandbox_items (id int PRIMARY KEY)")
            cursor.execute("INSERT INTO sandbox_items (id) VALUES (1) ON CONFLICT DO NOTHING")
            cursor.execute("CREATE TABLE IF NOT EXISTS empty_probe (id int)")
    warm.close_all()
    emit("container_ready", container=CONTAINER, port=PORT)

    pool = DatabasePool(URL, read_only=True, **POOL_KWARGS)

    # P1 baseline: connected, small query.
    t0 = time.monotonic()
    count = read_rows(pool)
    emit("baseline_connected", rows=count, elapsed_ms=round((time.monotonic() - t0) * 1000, 1))

    # P2 hibernation: stop the container. A fresh acquire must fail as
    # "unavailable" (not present as empty data) within a bounded wake window.
    sh("sudo", "docker", "stop", CONTAINER)
    time.sleep(1)
    down_pool = DatabasePool(URL, read_only=True, **DOWN_POOL_KWARGS)
    t0 = time.monotonic()
    try:
        read_rows(down_pool)
        emit("unexpected_success_while_down", elapsed_ms=round((time.monotonic() - t0) * 1000, 1))
        return 1
    except DatabaseUnavailableError as error:
        emit(
            "hibernation_detected_as_unavailable",
            error_class=type(error).__name__,
            failed_after_ms=round((time.monotonic() - t0) * 1000, 1),
        )
    finally:
        down_pool.close_all()

    # P3 reconnection: restart the container WITHOUT restarting the app. The
    # pool must retry through the server's boot window and recover.
    sh("sudo", "docker", "start", CONTAINER)
    t0 = time.monotonic()
    recovered_rows = None
    recovered = False
    attempts = 0
    while time.monotonic() - t0 < 60:
        try:
            recovered_rows = read_rows(pool)
            recovered = True
            break
        except (DatabaseUnavailableError, Exception):  # noqa: BLE001
            attempts += 1
            time.sleep(0.25)
    if not recovered:
        print("fatal: pool did not recover after container restart", file=sys.stderr)
        return 1
    emit(
        "reconnected_without_app_restart",
        rows=recovered_rows,
        elapsed_ms=round((time.monotonic() - t0) * 1000, 1),
        caller_sleep_attempts=attempts,
    )

    # P4 empty vs unavailable: an existing-but-empty relation reads as 0 rows,
    # which pages must NOT report as "database unavailable".
    zero = read_rows(pool, "SELECT count(*) FROM empty_probe")
    emit("empty_dataset_reads_as_zero_rows", rows=zero)

    # P5 pool state after the session settles.
    emit("pool_status", **pool.status())

    pool.close_all()
    sh("sudo", "docker", "rm", "-f", CONTAINER, check=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())