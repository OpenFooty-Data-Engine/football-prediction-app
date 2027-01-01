"""Tests for ordered schema migrations and their runner."""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path
from unittest import mock

import psycopg

from schema_migrations import (
    MIGRATIONS,
    PREDICTION_LEDGER_DDL,
    PREDICTION_STAGES_DDL,
    ensure_schema,
    pending_migrations,
)


class FakeCursor:
    def __init__(self, applied=()):
        self.applied = list(applied)
        self.executions = []
        self._select = False

    def execute(self, sql, params=None):
        self.executions.append((sql, params))
        self._select = sql.lstrip().upper().startswith("SELECT")

    def fetchall(self):
        return [(version,) for version in self.applied] if self._select else []

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


class FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor

    def cursor(self):
        return self._cursor

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


class PendingMigrationTests(unittest.TestCase):
    def test_migrations_are_ordered_and_unique(self):
        versions = [migration.version for migration in MIGRATIONS]

        self.assertEqual(versions, sorted(set(versions)))

    def test_pending_skips_recorded_versions(self):
        pending = pending_migrations({1})

        self.assertEqual(
            [m.version for m in pending],
            [m.version for m in MIGRATIONS if m.version != 1],
        )

    def test_pending_accepts_string_versions(self):
        pending = pending_migrations({str(m.version) for m in MIGRATIONS})

        self.assertEqual(pending, [])


class EnsureSchemaTests(unittest.TestCase):
    def test_applies_everything_when_nothing_is_recorded(self):
        cursor = FakeCursor()

        applied = ensure_schema(cursor)

        self.assertEqual(applied, [migration.version for migration in MIGRATIONS])
        statements = [sql for sql, _ in cursor.executions]
        self.assertIn(PREDICTION_LEDGER_DDL, statements)
        self.assertIn(PREDICTION_STAGES_DDL, statements)
        self.assertLess(
            statements.index(PREDICTION_LEDGER_DDL),
            statements.index(PREDICTION_STAGES_DDL),
        )

    def test_records_each_version_in_order(self):
        cursor = FakeCursor()

        ensure_schema(cursor)

        inserts = [params for sql, params in cursor.executions if "INSERT INTO schema_migrations" in sql]
        self.assertEqual(
            inserts,
            [(migration.version, migration.name) for migration in MIGRATIONS],
        )

    def test_skips_migrations_that_are_already_recorded(self):
        cursor = FakeCursor(applied=(1,))

        applied = ensure_schema(cursor)

        self.assertEqual(
            applied,
            [migration.version for migration in MIGRATIONS if migration.version != 1],
        )
        statements = [sql for sql, _ in cursor.executions]
        self.assertNotIn(PREDICTION_LEDGER_DDL, statements)
        self.assertIn(PREDICTION_STAGES_DDL, statements)

    def test_is_idempotent_when_everything_is_recorded(self):
        cursor = FakeCursor(applied={migration.version for migration in MIGRATIONS})

        self.assertEqual(ensure_schema(cursor), [])
        self.assertEqual(
            [sql for sql, _ in cursor.executions if sql.lstrip().startswith("CREATE TABLE IF NOT EXISTS prediction_")],
            [],
        )


def _load_runner():
    path = Path(__file__).parents[1] / "scripts" / "apply_schema_migrations.py"
    spec = importlib.util.spec_from_file_location("apply_schema_migrations", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class MigrationRunnerTests(unittest.TestCase):
    def test_requires_a_database_url(self):
        runner = _load_runner()

        with mock.patch.dict("os.environ", {}, clear=True):
            self.assertEqual(runner.main([]), 2)

    def test_dry_run_lists_pending_without_writing(self):
        runner = _load_runner()
        cursor = FakeCursor()

        with mock.patch.object(
            runner, "connect_database", return_value=FakeConnection(cursor)
        ):
            self.assertEqual(runner.main(["--database-url", "postgresql://db/app"]), 0)

        statements = [sql for sql, _ in cursor.executions]
        self.assertEqual(len(statements), 1)
        self.assertTrue(statements[0].lstrip().upper().startswith("SELECT"))

    def test_missing_table_means_nothing_has_run(self):
        runner = _load_runner()
        cursor = FakeCursor()

        def explode(sql, params=None):
            raise psycopg.errors.UndefinedTable("relation does not exist")

        cursor.execute = explode
        with mock.patch.object(
            runner, "connect_database", return_value=FakeConnection(cursor)
        ):
            self.assertEqual(runner.read_applied_versions("postgresql://db/app"), set())

    def test_apply_takes_the_advisory_lock_before_migrating(self):
        runner = _load_runner()
        cursor = FakeCursor()

        with mock.patch.object(
            runner, "connect_database", return_value=FakeConnection(cursor)
        ):
            self.assertEqual(
                runner.main(["--database-url", "postgresql://db/app", "--apply"]), 0
            )

        statements = [sql for sql, _ in cursor.executions]
        lock_index = next(
            index for index, sql in enumerate(statements) if "pg_advisory_xact_lock" in sql
        )
        first_migration = next(
            index
            for index, sql in enumerate(statements)
            if sql.lstrip().startswith("CREATE TABLE IF NOT EXISTS prediction_")
        )
        self.assertLess(lock_index, first_migration)

    def test_apply_reports_applied_versions(self):
        runner = _load_runner()
        cursor = FakeCursor()

        with mock.patch.object(
            runner, "connect_database", return_value=FakeConnection(cursor)
        ):
            self.assertEqual(runner.main(["--database-url", "postgresql://db/app", "--apply"]), 0)

        inserts = [params for sql, params in cursor.executions if "INSERT INTO schema_migrations" in sql]
        self.assertEqual(len(inserts), len(MIGRATIONS))


    def test_refuses_to_fall_back_to_operational_database_url(self):
        """A missing Lab URL must not silently target the operational DATABASE_URL."""
        runner = _load_runner()

        with mock.patch.dict(
            "os.environ",
            {"DATABASE_URL": "postgresql://operational/openfooty", "OPENFOOTY_PREDICTION_DATABASE_URL": ""},
            clear=True,
        ):
            with mock.patch.object(runner, "connect_database", wraps=runner.connect_database) as connect:
                self.assertEqual(runner.main([]), 2)
                connect.assert_not_called()

    def test_uses_explicit_lab_url_when_database_url_is_also_set(self):
        """DATABASE_URL present and Lab URL present -> the Lab URL wins."""
        runner = _load_runner()
        cursor = FakeCursor()

        with mock.patch.dict(
            "os.environ",
            {
                "OPENFOOTY_PREDICTION_DATABASE_URL": "postgresql://lab/prediction",
                "DATABASE_URL": "postgresql://operational/openfooty",
            },
            clear=True,
        ):
            with mock.patch.object(
                runner, "connect_database", return_value=FakeConnection(cursor)
            ) as connect:
                self.assertEqual(runner.main([]), 0)

        self.assertEqual(connect.call_args.args[0], "postgresql://lab/prediction")
        self.assertNotEqual(connect.call_args.args[0], "postgresql://operational/openfooty")


if __name__ == "__main__":
    unittest.main()
