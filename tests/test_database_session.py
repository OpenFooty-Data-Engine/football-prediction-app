"""Offline tests for the hibernation-resilient database session manager.

Every test is mocked: no real database is contacted. The stop/start
reconnection behaviour against a real server is covered by the separate local
reconnection lab whose report lives in docs/remediation (labelled as local
tests, never as live production verification).
"""
from __future__ import annotations

import threading
import time
import unittest

from database_session import (
    DatabasePool,
    DatabaseUnavailableError,
    PoolExhaustedError,
    _WakeGate,
    acquire_database,
    probe_database,
    reset_pools,
)

URL = "postgresql://user:secret@db.example.com:5432/app"


class _FakeCursor:
    def __init__(self) -> None:
        self.rows: list[tuple] = [(1,)]

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def execute(self, _sql, _params=None):
        return None

    def fetchone(self):
        return self.rows[0]


class _FakeConnection:
    def __init__(self) -> None:
        self.closed = False
        self.read_only = False
        self.executed: list[str] = []

    def execute(self, sql, params=None):
        self.executed.append(sql)
        return None

    def cursor(self):
        return _FakeCursor()

    def close(self):
        self.closed = True


class DatabasePoolTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_pools()

    def tearDown(self) -> None:
        reset_pools()

    def _pool(self, **kwargs):
        connector = kwargs.pop("connector", lambda url, **opts: _FakeConnection())
        sleep = kwargs.pop("sleep", lambda _delay: None)
        return DatabasePool(URL, connector=connector, sleep=sleep, **kwargs)

    def test_connect_retries_until_the_database_wakes(self):
        """Hibernation wake: first connects fail, then one succeeds."""
        attempts = {"count": 0}

        def connector(url, **opts):
            attempts["count"] += 1
            if attempts["count"] <= 3:
                raise ConnectionError("server closed the connection unexpectedly")
            return _FakeConnection()

        pool = self._pool(connector=connector, wake_window=30, backoff_base=0.01, backoff_cap=0.02)
        with pool.acquire() as connection:
            self.assertFalse(connection.closed)
        self.assertEqual(attempts["count"], 4)

    def test_unavailable_after_the_wake_window_expires(self):
        def connector(url, **opts):
            raise ConnectionError("server is asleep")

        pool = self._pool(connector=connector, wake_window=0.05, backoff_base=0.001, backoff_cap=0.001)
        with self.assertRaises(DatabaseUnavailableError):
            with pool.acquire():
                pass

    def test_read_only_and_statement_timeout_are_applied(self):
        captured = []

        def connector(url, **opts):
            connection = _FakeConnection()
            captured.append(connection)
            return connection

        pool = self._pool(connector=connector, read_only=True, statement_timeout="10s")
        with pool.acquire() as connection:
            self.assertTrue(connection.read_only)
            self.assertIn("SET statement_timeout = '10s'", connection.executed)

    def test_released_connection_is_reused_not_reopened(self):
        created = []

        def connector(url, **opts):
            connection = _FakeConnection()
            created.append(connection)
            return connection

        pool = self._pool(connector=connector)
        with pool.acquire() as first:
            pass
        with pool.acquire() as second:
            self.assertIs(first, second)
            self.assertEqual(len(created), 1)

    def test_stale_pooled_connection_is_revalidated_and_recreated(self):
        """A connection the server terminated while idle is never handed out."""
        created = []

        def connector(url, **opts):
            connection = _FakeConnection()
            created.append(connection)
            return connection

        pool = self._pool(connector=connector)
        with pool.acquire() as first:
            pass

        def severed_execute(self, sql, params=None):
            if sql == "SELECT 1":
                raise RuntimeError("server closed the connection unexpectedly")
            return None

        first.execute = severed_execute.__get__(first)  # type: ignore[method-assign]

        with pool.acquire() as second:
            self.assertIsNot(first, second)
            self.assertEqual(len(created), 2)

    def test_broken_connection_is_not_reused(self):
        created = []

        def connector(url, **opts):
            connection = _FakeConnection()
            created.append(connection)
            return connection

        pool = self._pool(connector=connector)
        with pool.acquire() as first:
            first.closed = True
        with pool.acquire() as second:
            self.assertIsNot(first, second)
            self.assertEqual(len(created), 2)

    def test_pool_capacity_is_bounded(self):
        connector_calls = {"count": 0}

        def connector(url, **opts):
            connector_calls["count"] += 1
            return _FakeConnection()

        pool = self._pool(connector=connector, pool_max=1)
        with pool.acquire():
            # Second concurrent borrower must time out rather than open an
            # unbounded connection.
            with self.assertRaises(PoolExhaustedError):
                with pool.acquire(acquire_timeout=0.05):
                    pass
            self.assertEqual(connector_calls["count"], 1)
        with pool.acquire():
            pass
        self.assertEqual(connector_calls["count"], 1)

    def test_closed_pool_refuses_new_acquisitions(self):
        pool = self._pool()
        pool.close_all()
        with self.assertRaises(DatabaseUnavailableError):
            with pool.acquire():
                pass

    def test_acquire_database_context_manager(self):
        cols = []

        def connector(url, **opts):
            connection = _FakeConnection()
            cols.append(connection)
            return connection

        with acquire_database(URL, read_only=True, connector=connector) as connection:
            self.assertEqual(connection.read_only, True)

    def test_probe_connected_versus_unavailable(self):
        connected = probe_database(self._pool())
        self.assertTrue(connected.reachable)
        self.assertEqual(connected.state, "connected")

        def broken(url, **opts):
            raise ConnectionError("asleep")

        failed = probe_database(self._pool(connector=broken, wake_window=0.05, backoff_base=0.001))
        self.assertFalse(failed.reachable)
        self.assertEqual(failed.state, "unavailable")

    # --- single-flight wake gate -------------------------------------------

    def test_wake_gate_serialises_wake_attempts(self):
        gate = _WakeGate()
        entered = []

        first = gate.__enter__()
        self.assertTrue(first)
        entered.append("first")

        holder_done = threading.Event()
        second_result = {}

        def second_wait():
            second_result["value"] = gate.__enter__()  # blocks while first is active
            entered.append("second")

        thread = threading.Thread(target=second_wait)
        thread.start()
        time.sleep(0.05)
        self.assertEqual(entered, ["first"], "second thread must wait at the gate")

        gate.__exit__(None, None, None)
        thread.join(timeout=2)
        self.assertFalse(second_result["value"])
        self.assertEqual(entered, ["first", "second"])

    def test_wake_gate_single_flight_limits_connection_attempts(self):
        """While a target is sleeping, only one connection attempt is in flight."""
        in_flight = {"value": 0, "max": 0, "calls": 0}
        lock = threading.Lock()

        def connector(url, **opts):
            with lock:
                in_flight["value"] += 1
                in_flight["calls"] += 1
                in_flight["max"] = max(in_flight["max"], in_flight["value"])
            try:
                # The target sleeps for the first five attempts, then wakes.
                if in_flight["calls"] <= 5:
                    raise ConnectionError("server is asleep")
                return _FakeConnection()
            finally:
                with lock:
                    in_flight["value"] -= 1

        pool = self._pool(connector=connector, pool_max=4, backoff_base=0.001, backoff_cap=0.002)
        errors = []

        def worker():
            try:
                with pool.acquire():
                    pass
            except Exception as error:  # noqa: BLE001
                errors.append(error)

        threads = [threading.Thread(target=worker) for _ in range(3)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        self.assertEqual(errors, [], f"acquisition failed: {errors}")
        # The first caller retries alone (5 failures + 1 success) while the
        # siblings wait at the wake gate; each sibling then opens its own
        # connection after the target is awake. Attempts never overlap.
        self.assertEqual(in_flight["max"], 1, "wake attempts must never overlap")
        self.assertEqual(in_flight["calls"], 6, "one wake (5 failures + success); siblings reuse the connection")

    def test_status_never_exposes_the_url_or_credential(self):
        pool = self._pool()
        with pool.acquire():
            pass
        status = pool.status()
        self.assertEqual(status["target"], pool.fingerprint)
        self.assertNotIn("secret", repr(status))
        self.assertNotIn(URL, repr(status))


class PooledConnectWrapperTests(unittest.TestCase):
    """The ``database_connection`` convenience entry points stay thin and safe."""

    def setUp(self) -> None:
        reset_pools()

    def tearDown(self) -> None:
        reset_pools()

    def test_pooled_connect_returns_a_context_managed_connection(self):
        from database_connection import pooled_connect

        created = []

        def connector(url, **opts):
            connection = _FakeConnection()
            created.append(connection)
            return connection

        with pooled_connect(
            URL,
            connector=connector,
            wake_window=30,
            backoff_base=0.01,
            backoff_cap=0.02,
        ) as connection:
            self.assertTrue(connection.read_only)
        self.assertEqual(len(created), 1)

    def test_pooled_probe_reports_unreachable_without_exposing_credentials(self):
        from database_connection import pooled_probe

        def connector(url, **opts):
            raise ConnectionError("server is asleep")

        state = pooled_probe(URL, connector=connector, wake_window=0.05, backoff_base=0.001,
                             backoff_cap=0.001)
        self.assertFalse(state.reachable)
        self.assertEqual(state.state, "unavailable")
        self.assertNotIn("secret", repr(state))


if __name__ == "__main__":
    unittest.main()