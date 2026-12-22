"""Tests for Neon prediction-ledger persistence."""
import sys
import types
import unittest

import prediction_storage as storage
from prediction_storage import (
    _clean_record,
    plan_duplicate_supersessions,
    save_prediction_records,
    load_prediction_ledger,
    supersede_ledger_rows,
)


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.result = None
        self.rows_result = []

    def execute(self, query, params=None):
        normalized = " ".join(query.split())
        self.connection.execute_calls.append(normalized)
        if normalized.startswith("SELECT record_id, payload FROM prediction_ledger"):
            if params is None:
                self.rows_result = list(self.connection.rows.items())
            else:
                wanted = set(params[0])
                self.rows_result = [
                    (record_id, payload)
                    for record_id, payload in self.connection.rows.items()
                    if record_id in wanted
                ]
        elif normalized.startswith("INSERT INTO prediction_ledger"):
            record_id, payload = params
            self.connection.rows[record_id] = payload.obj
        elif normalized.startswith("SELECT COUNT(*)"):
            self.result = len(self.connection.rows)
        else:
            self.result = None

    def executemany(self, query, params_seq):
        self.connection.executemany_calls += 1
        normalized = " ".join(query.split())
        self.connection.execute_calls.append(normalized)
        for record_id, payload in params_seq:
            self.connection.rows[record_id] = payload.obj

    def fetchone(self):
        if isinstance(self.result, int):
            return (self.result,)
        return (self.result,) if self.result is not None else None

    def fetchall(self):
        return list(self.rows_result)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class FakeConnection:
    def __init__(self):
        self.rows = {}
        self.execute_calls = []
        self.executemany_calls = 0

    def cursor(self):
        return FakeCursor(self)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _install_fake_database(monkeypatch):
    fake_connection = FakeConnection()
    fake_psycopg = types.ModuleType("psycopg")
    fake_psycopg.connect = lambda *args, **kwargs: fake_connection
    fake_json = types.ModuleType("psycopg.types.json")

    class FakeJsonb:
        def __init__(self, obj):
            self.obj = obj

    fake_json.Jsonb = FakeJsonb
    fake_types = types.ModuleType("psycopg.types")
    fake_types.json = fake_json
    monkeypatch.setitem(sys.modules, "psycopg", fake_psycopg)
    monkeypatch.setitem(sys.modules, "psycopg.types", fake_types)
    monkeypatch.setitem(sys.modules, "psycopg.types.json", fake_json)
    monkeypatch.setattr(storage, "psycopg", fake_psycopg)
    monkeypatch.setattr(storage, "Jsonb", FakeJsonb)
    return fake_connection


def test_clean_record_requires_stable_id():
    try:
        _clean_record({"home_team": "Brighton"})
    except ValueError as exc:
        assert "record_id" in str(exc)
    else:
        raise AssertionError("Expected missing record_id to be rejected")


def test_clean_record_normalizes_values():
    record = _clean_record({"record_id": "abc", "goals": 2})
    assert record == {"record_id": "abc", "goals": 2}


def test_database_upsert_deduplicates_and_preserves_known_values(monkeypatch):
    fake_connection = _install_fake_database(monkeypatch)

    original = {
        "record_id": "fixture-1",
        "home_team": "Brighton",
        "actual_home_goals": 2,
        "actual_away_goals": 1,
    }
    assert save_prediction_records("postgresql://example", [original]) == 1

    partial_update = {
        "record_id": "fixture-1",
        "home_team": "Brighton",
        "actual_home_goals": "",
        "actual_away_goals": "",
    }
    assert save_prediction_records("postgresql://example", [partial_update]) == 1
    stored = fake_connection.rows["fixture-1"]
    assert stored["actual_home_goals"] == 2
    assert stored["actual_away_goals"] == 1
    assert stored["home_team"] == "Brighton"


def test_multiple_records_use_one_batch_read_and_one_batch_write(monkeypatch):
    fake_connection = _install_fake_database(monkeypatch)
    records = [
        {"record_id": f"fixture-{index}", "home_team": f"Team {index}"}
        for index in range(25)
    ]

    assert save_prediction_records("postgresql://example", records) == 25

    assert fake_connection.executemany_calls == 1
    assert sum(
        query.startswith("SELECT record_id, payload FROM prediction_ledger")
        for query in fake_connection.execute_calls
    ) == 1
    assert len(fake_connection.rows) == 25


def test_empty_save_keeps_existing_count(monkeypatch):
    fake_connection = _install_fake_database(monkeypatch)
    fake_connection.rows["existing"] = {"record_id": "existing"}

    assert save_prediction_records("postgresql://example", []) == 1
    assert fake_connection.executemany_calls == 0


def test_duplicate_ids_in_same_batch_merge_sequentially(monkeypatch):
    fake_connection = _install_fake_database(monkeypatch)
    records = [
        {"record_id": "same", "home_team": "Brighton", "actual_home_goals": 2},
        {"record_id": "same", "away_team": "Fulham", "actual_away_goals": 1},
        {"record_id": "same", "actual_home_goals": ""},
    ]

    assert save_prediction_records("postgresql://example", records) == 1

    stored = fake_connection.rows["same"]
    assert stored["home_team"] == "Brighton"
    assert stored["away_team"] == "Fulham"
    assert stored["actual_home_goals"] == 2
    assert stored["actual_away_goals"] == 1
    assert fake_connection.executemany_calls == 1


def _forecast(record_id, *, stage="early", predicted="2026-12-01T00:00:00Z", kickoff="2026-12-05T20:00:00Z", **overrides):
    record = {
        "record_id": record_id,
        "fixture_id": "fixture-1",
        "stage": stage,
        "predicted_at": predicted,
        "kickoff_at": kickoff,
        "model_home_win": 50,
        "model_draw": 25,
        "model_away_win": 25,
    }
    record.update(overrides)
    return record


def test_duplicate_fixture_stage_requires_supersede_link(monkeypatch):
    fake_connection = _install_fake_database(monkeypatch)
    first = _forecast("first")
    assert save_prediction_records("postgresql://example", [first]) == 1

    with __import__("pytest").raises(ValueError, match="supersedes_record_id"):
        save_prediction_records("postgresql://example", [_forecast("second", predicted="2026-12-02T00:00:00Z")])
    assert set(fake_connection.rows) == {"first"}


def test_existing_forecast_without_record_id_fails_closed(monkeypatch):
    fake_connection = _install_fake_database(monkeypatch)
    fake_connection.rows["broken"] = {
        "record_id": "",
        "fixture_id": "fixture-1",
        "stage": "early",
        "predicted_at": "2026-12-01T00:00:00Z",
        "kickoff_at": "2026-12-05T20:00:00Z",
    }
    with __import__("pytest").raises(ValueError, match="missing its record_id"):
        save_prediction_records("postgresql://example", [_forecast("second")])


def test_valid_supersede_chain_is_accepted(monkeypatch):
    fake_connection = _install_fake_database(monkeypatch)
    first = _forecast("first")
    assert save_prediction_records("postgresql://example", [first]) == 1

    second = _forecast(
        "second",
        predicted="2026-12-02T00:00:00Z",
        supersedes_record_id="first",
    )
    assert save_prediction_records("postgresql://example", [second]) == 2
    assert fake_connection.rows["second"]["supersedes_record_id"] == "first"


def test_forecast_with_naive_kickoff_is_rejected(monkeypatch):
    _install_fake_database(monkeypatch)
    with __import__("pytest").raises(ValueError, match="timezone-aware kickoff_at"):
        save_prediction_records(
            "postgresql://example",
            [_forecast("naive", kickoff="2026-12-05 20:00:00")],
        )


def test_forecast_with_missing_prediction_timestamp_is_rejected(monkeypatch):
    _install_fake_database(monkeypatch)
    with __import__("pytest").raises(ValueError, match="timezone-aware predicted_at"):
        save_prediction_records(
            "postgresql://example",
            [_forecast("missing-predicted", predicted="")],
        )


def test_forecast_with_naive_prediction_timestamp_is_rejected(monkeypatch):
    _install_fake_database(monkeypatch)
    with __import__("pytest").raises(ValueError, match="timezone-aware predicted_at"):
        save_prediction_records(
            "postgresql://example",
            [_forecast("naive-predicted", predicted="2026-12-01 00:00:00")],
        )


def test_post_kickoff_forecast_is_rejected_without_exception(monkeypatch):
    _install_fake_database(monkeypatch)
    with __import__("pytest").raises(ValueError, match="post_kickoff_exception"):
        save_prediction_records(
            "postgresql://example",
            [_forecast("late", predicted="2026-12-05T20:00:00Z")],
        )


def test_duplicate_planner_keeps_latest_forecast():
    records = [
        _forecast("early", predicted="2026-12-01T00:00:00Z"),
        _forecast("later", predicted="2026-12-02T00:00:00Z"),
    ]
    assert plan_duplicate_supersessions(records) == {"early": "later"}

def test_supersede_ledger_rows_marks_without_deleting(monkeypatch):
    fake_connection = _install_fake_database(monkeypatch)
    assert save_prediction_records("postgresql://example", [_forecast("old")]) == 1
    assert supersede_ledger_rows(
        "postgresql://example",
        {"old": "new"},
        superseded_at_utc="2026-12-06T00:00:00Z",
    ) == 1
    assert set(fake_connection.rows) == {"old"}
    assert fake_connection.rows["old"]["superseded_by_record_id"] == "new"


def test_ledger_read_does_not_attempt_schema_creation(monkeypatch):
    fake_connection = _install_fake_database(monkeypatch)
    fake_connection.rows["saved"] = {"record_id": "saved"}

    # The read returns what is stored; what it must not do is create the table.
    assert load_prediction_ledger("postgresql://example") == [{"record_id": "saved"}]
    assert fake_connection.execute_calls == [
        "SELECT record_id, payload FROM prediction_ledger ORDER BY created_at ASC, record_id ASC"
    ]


class LedgerStoreStateTests(unittest.TestCase):
    """An absent ledger must not be reported as an empty one."""

    class _Cursor:
        def __init__(self, row, executed):
            self._row = row
            self.executed = executed

        def execute(self, sql, params=None):
            self.executed.append(sql)

        def fetchone(self):
            return self._row

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    class _Connection:
        def __init__(self, row, executed):
            self._cursor = LedgerStoreStateTests._Cursor(row, executed)

        def cursor(self):
            return self._cursor

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def _state(self, row):
        executed = []
        state = storage.ledger_store_state(
            "postgresql://example",
            connect_fn=lambda url: LedgerStoreStateTests._Connection(row, executed),
        )
        return state, executed

    def test_a_present_table_is_reported_as_present(self):
        state, executed = self._state((True,))

        self.assertEqual(state["state"], "present")
        self.assertTrue(state["present"])
        self.assertIn("to_regclass('prediction_ledger')", executed[0])

    def test_an_absent_table_is_reported_as_absent(self):
        state, _ = self._state((False,))

        self.assertEqual(state["state"], "absent")
        self.assertFalse(state["present"])

    def test_the_probe_never_reads_or_creates_the_table(self):
        _, executed = self._state((True,))

        self.assertEqual(len(executed), 1)
        self.assertNotIn("SELECT record_id", executed[0])
        self.assertNotIn("CREATE", executed[0].upper())

    def test_an_unconfigured_database_needs_no_connection(self):
        state = storage.ledger_store_state(
            "", connect_fn=lambda url: self.fail("must not connect")
        )

        self.assertEqual(state["state"], "unconfigured")

    def test_a_failed_probe_is_unavailable_not_absent(self):
        import psycopg

        def explode(url):
            raise psycopg.OperationalError("connection refused")

        state = storage.ledger_store_state("postgresql://example", connect_fn=explode)

        self.assertEqual(state["state"], "unavailable")
        self.assertEqual(state["error_type"], "OperationalError")
        self.assertFalse(state["present"])


def test_ledger_reads_run_in_a_read_only_transaction(monkeypatch):
    """The deployed role holds write grants, so a render must not be able to write."""
    fake_connection = _install_fake_database(monkeypatch)

    load_prediction_ledger("postgresql://example")

    assert fake_connection.read_only is True


def test_the_store_state_probe_runs_in_a_read_only_transaction(monkeypatch):
    fake_connection = _install_fake_database(monkeypatch)

    storage.ledger_store_state("postgresql://example")

    assert fake_connection.read_only is True


def test_writes_keep_a_read_write_transaction(monkeypatch):
    fake_connection = _install_fake_database(monkeypatch)

    save_prediction_records("postgresql://example", [{"record_id": "fixture-1"}])

    assert getattr(fake_connection, "read_only", False) is False
