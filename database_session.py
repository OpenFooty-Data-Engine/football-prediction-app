"""Hibernation-resilient, bounded PostgreSQL connection manager.

Render Free and Layerbase Free both hibernate independently. This module gives
the application a single bounded connection manager that:

* wakes a hibernated database by retrying connection establishment with
  exponential backoff and jitter instead of giving up after a couple of
  fast linear retries;
* applies connect and statement timeouts so a sleeping or restarting server can
  never hang a page indefinitely;
* recreates stale connections (a broken pool entry is closed, never reused);
* bounds concurrent connections per target, so concurrent Streamlit sessions
  can never blow past Layerbase's 20-connection budget;
* serialises wake attempts per target (single-flight), so the first request to
  touch a sleeping database wakes it and concurrent requests wait briefly
  behind that attempt rather than all hammering the server;
* releases connections promptly through context-manager use;
* never keeps the database awake (no background pings, no keep-alive threads).

``psycopg`` is imported lazily so CI and offline tests that never open a real
connection can import the module without the driver installed.
"""
from __future__ import annotations

import hashlib
import math
import os
import random
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Iterator

DEFAULT_CONNECT_TIMEOUT_SECONDS = float(os.environ.get("OPENFOOTY_DB_CONNECT_TIMEOUT", "8"))
DEFAULT_STATEMENT_TIMEOUT = os.environ.get("OPENFOOTY_DB_STATEMENT_TIMEOUT", "10s")
DEFAULT_WAKE_WINDOW_SECONDS = float(os.environ.get("OPENFOOTY_DB_WAKE_WINDOW", "45"))
DEFAULT_POOL_MAX_CONNECTIONS = int(os.environ.get("OPENFOOTY_DB_POOL_MAX", "4"))
DEFAULT_BACKOFF_BASE_SECONDS = float(os.environ.get("OPENFOOTY_DB_BACKOFF_BASE", "0.25"))
DEFAULT_BACKOFF_CAP_SECONDS = float(os.environ.get("OPENFOOTY_DB_BACKOFF_CAP", "6.0"))


class DatabaseUnavailableError(RuntimeError):
    """The database target is real but could not be reached within the wake window."""


class PoolExhaustedError(RuntimeError):
    """The pool had no free capacity within the acquire deadline."""


def _fingerprint(database_url: str) -> str:
    """Stable fingerprint of a target URL; never holds the credential."""
    return hashlib.sha256(database_url.encode("utf-8")).hexdigest()[:16]


def _backoff_delay(attempt: int, base: float, cap: float) -> float:
    # The exponent is capped so an unusually long retry loop (e.g. a mocked
    # or frozen clock) can never overflow a float.
    exponential = base * (2 ** min(attempt - 1, 40))
    jittered = exponential * (0.5 + random.random())
    return min(cap, jittered)


class _WakeGate:
    """Single-flight wake gate per database target.

    While one thread is trying to wake a hibernated target, every other thread
    waits on this condition instead of opening its own connection attempt, so a
    burst of page loads cannot thrash a waking database.
    """

    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._active = False

    def __enter__(self) -> bool:
        with self._condition:
            if self._active:
                # Someone else is waking it; wait for that attempt to finish.
                self._condition.wait()
                return False
            self._active = True
            return True

    def __exit__(self, *_exc: Any) -> None:
        with self._condition:
            self._active = False
            self._condition.notify_all()


class DatabasePool:
    """A bounded pool of lazy connections to one database target.

    Connections are opened on demand and returned by ``acquire()``; a borrowed
    connection that breaks is closed rather than returned so the pool never
    hands out a stale object. No background keep-alive is performed.
    """

    def __init__(
        self,
        database_url: str,
        *,
        read_only: bool = True,
        connect_timeout: float = DEFAULT_CONNECT_TIMEOUT_SECONDS,
        statement_timeout: str = DEFAULT_STATEMENT_TIMEOUT,
        wake_window: float = DEFAULT_WAKE_WINDOW_SECONDS,
        pool_max: int = DEFAULT_POOL_MAX_CONNECTIONS,
        backoff_base: float = DEFAULT_BACKOFF_BASE_SECONDS,
        backoff_cap: float = DEFAULT_BACKOFF_CAP_SECONDS,
        connector: Any | None = None,
        sleep=time.sleep,
    ) -> None:
        if not isinstance(database_url, str) or not database_url.strip():
            raise ValueError("database_url is required.")
        self._url = database_url
        self._read_only = read_only
        self._connect_timeout = connect_timeout
        self._statement_timeout = statement_timeout
        self._wake_window = max(1.0, float(wake_window))
        self._pool_max = max(1, int(pool_max))
        self._backoff_base = max(0.01, float(backoff_base))
        self._backoff_cap = max(self._backoff_base, float(backoff_cap))
        self._connector = connector
        self._sleep = sleep
        self._fingerprint = _fingerprint(database_url)
        self._idle: list[Any] = []
        self._active = 0
        self._lock = threading.RLock()
        self._condition = threading.Condition(self._lock)
        self._wake_gate = _WakeGate()
        self._closed = False

    # --- public API ---------------------------------------------------------

    @property
    def fingerprint(self) -> str:
        return self._fingerprint

    @property
    def read_only(self) -> bool:
        return self._read_only

    @contextmanager
    def acquire(self, *, acquire_timeout: float | None = None) -> Iterator[Any]:
        """Borrow one connection; guaranteed release even on exceptions."""
        connection = self._acquire(acquire_timeout=acquire_timeout)
        try:
            yield connection
        finally:
            self._release(connection)

    def close_all(self) -> None:
        with self._lock:
            self._closed = True
            for connection in self._idle:
                self._quiet_close(connection)
            self._idle.clear()
            self._condition.notify_all()

    def status(self) -> dict[str, Any]:
        """Live pool state; never includes credentials or connection objects."""
        with self._lock:
            return {
                "target": self._fingerprint,
                "read_only": self._read_only,
                "active": self._active,
                "idle": len(self._idle),
                "pool_max": self._pool_max,
                "closed": self._closed,
            }

    # --- internals ----------------------------------------------------------

    def _acquire(self, *, acquire_timeout: float | None) -> Any:
        deadline = None
        if acquire_timeout is not None:
            deadline = time.monotonic() + acquire_timeout
        while True:
            with self._condition:
                if self._closed:
                    raise DatabaseUnavailableError("The database pool has been shut down.")
                if self._idle:
                    connection = self._idle.pop()
                    if self._valid(connection):
                        self._active += 1
                        return connection
                    self._quiet_close(connection)
                elif self._active >= self._pool_max:
                    # all capacity in use: wait for a release
                    self._condition.wait(
                        timeout=_remainder(deadline, time.monotonic())
                        if deadline is not None
                        else 0.5
                    )
                    if deadline is not None and time.monotonic() >= deadline:
                        raise PoolExhaustedError(
                            f"Pool busy ({self._active} active of {self._pool_max})."
                        )
                    continue
            connection = self._open_connection()
            with self._lock:
                self._active += 1
            return connection

    def _release(self, connection: Any) -> None:
        try:
            broken = connection.closed
        except Exception:
            broken = True
        with self._lock:
            if self._closed or broken:
                self._quiet_close(connection)
            else:
                self._idle.append(connection)
            self._active = max(0, self._active - 1)
            self._condition.notify_all()

    def _valid(self, connection: Any) -> bool:
        """Revalidate a pooled connection before it is handed out.

        A quiet connection that the server terminated during hibernation dies on
        a ``SELECT 1`` ping and is closed here so the caller receives a fresh
        connection instead of a severed one. This is the pool's only per-acquire
        round trip; there is no background keep-alive anywhere in the module.
        """
        try:
            if connection.closed:
                return False
            connection.execute("SELECT 1")
            return True
        except Exception:
            self._quiet_close(connection)
            return False

    def _open_connection(self) -> Any:
        """Open one connection, waking a hibernated target with retries."""
        import psycopg  # lazily so offline import does not need the driver

        open_connection = self._connector or psycopg.connect
        options = {
            "connect_timeout": max(
                2,
                min(
                    int(math.floor(self._connect_timeout)),
                    int(math.floor(self._wake_window / 3.0)),
                ),
            )
        }
        deadline = time.monotonic() + self._wake_window
        with self._wake_gate as first:
            # The first caller holds the wake gate while it retries, so
            # concurrent callers wait at __enter__ instead of opening their own
            # connection attempts against a still-sleeping target.
            return self._retry_open(open_connection, options, deadline)

    def _retry_open(self, open_connection: Any, options: dict[str, Any], deadline: float) -> Any:
        attempt = 0
        last_error: Exception | None = None
        while True:
            attempt += 1
            try:
                connection = open_connection(self._url, **options)
            except Exception as error:  # noqa: BLE001 - connect errors are transient
                last_error = error
                if time.monotonic() >= deadline:
                    raise DatabaseUnavailableError(
                        f"Could not reach database within {self._wake_window:g}s "
                        f"({attempt} attempts; {type(last_error).__name__})."
                    ) from last_error
                self._sleep(_backoff_delay(attempt, self._backoff_base, self._backoff_cap))
                continue
            self._apply_session_settings(connection)
            return connection

    def _apply_session_settings(self, connection: Any) -> None:
        """Apply read-only and statement timeout to the live connection.

        Serverless poolers reject session settings as startup options, so both
        are applied to the established connection instead.
        """
        try:
            if self._read_only:
                connection.read_only = True
            connection.execute(f"SET statement_timeout = '{self._statement_timeout}'")
        except Exception:
            self._quiet_close(connection)
            raise

    @staticmethod
    def _quiet_close(connection: Any) -> None:
        try:
            connection.close()
        except Exception:
            pass


def _remainder(deadline: float | None, now: float) -> float:
    if deadline is None:
        return 0.5
    return max(0.1, deadline - now)


# Shared process-wide pools keyed by target fingerprint.
_POOLS: dict[str, DatabasePool] = {}
_POOLS_LOCK = threading.Lock()


def get_pool(database_url: str, **overrides: Any) -> DatabasePool:
    """Return the shared process-wide pool for ``database_url``."""
    key = _fingerprint(database_url)
    with _POOLS_LOCK:
        pool = _POOLS.get(key)
        if pool is None:
            pool = DatabasePool(database_url, **overrides)
            _POOLS[key] = pool
        return pool


@contextmanager
def acquire_database(database_url: str, *, read_only: bool = True, **overrides: Any) -> Iterator[Any]:
    """Context-managed access to a shared pool.

    Usage::

        with acquire_database(url, read_only=True) as connection:
            connection.execute("SELECT 1")
    """
    pool = get_pool(database_url, read_only=read_only, **overrides)
    with pool.acquire() as connection:
        yield connection


def reset_pools() -> None:
    """Close every pool and clear module state (tests call this)."""
    with _POOLS_LOCK:
        for pool in _POOLS.values():
            pool.close_all()
        _POOLS.clear()


@dataclass(frozen=True)
class DatabaseState:
    """Classify a database probe without exposing credentials."""

    reachable: bool
    state: str  # connected | unavailable | not_configured
    detail: str = ""


def probe_database(pool: DatabasePool, *, probe_sql: str = "SELECT 1") -> DatabaseState:
    """Distinguish a reachable database from an unreachable one.

    A structural "empty" decision belongs to the caller's query (0 rows vs
    connection failure); this probe only establishes reachability.
    """
    try:
        with pool.acquire() as connection:
            with connection.cursor() as cursor:
                cursor.execute(probe_sql)
                cursor.fetchone()
        return DatabaseState(True, "connected")
    except Exception as error:  # noqa: BLE001 - classify any probe failure
        return DatabaseState(False, "unavailable", type(error).__name__)


def state_labels() -> dict[str, str]:
    """Human labels for the rendering states pages show the user."""
    return {
        "starting": "Application starting.",
        "waking": "Database waking; retrying the connection.",
        "connected": "Database connected.",
        "unavailable": "Database temporarily unavailable.",
        "stale": "Data is stale; the last successful refresh is older than the policy window.",
        "processing": "Processing.",
        "processing_completed": "Processing completed.",
        "processing_failed": "Processing failed.",
    }