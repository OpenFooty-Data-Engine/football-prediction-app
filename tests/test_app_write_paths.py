"""The deployed app must not be able to mutate the Prediction Lab database.

The production role ``openfooty_prediction_app`` holds INSERT, UPDATE and DELETE
on every Prediction Lab table, because the writer scripts share the credential.
The app itself only reads, so the guarantees that matter are:

* every write entry point named here exists, so the ban is never vacuous;
* no UI-surface module imports or calls one;
* the writers send their statements to the URL they are given;
* reads open a read-only transaction and issue no DDL;
* migrations belong to `scripts/apply_schema_migrations.py`, not to startup.
"""
from __future__ import annotations

import ast
import importlib
import sys
import unittest
from pathlib import Path
from unittest import mock

import prediction_stage_postgres
import prediction_storage
import schema_migrations

ROOT = Path(__file__).resolve().parents[1]

# (module, attribute) for every real writer, resolved by import so a rename
# breaks this file instead of silently emptying the invariant.
WRITE_ENTRY_POINTS = (
    ("prediction_storage", "save_prediction_records"),
    ("prediction_storage", "supersede_ledger_rows"),
    ("prediction_stage_postgres", "save_prediction_stage"),
    ("prediction_stage_store", "save_prediction_stage"),
    ("schema_migrations", "ensure_schema"),
)

WRITER_MODULES = {
    "prediction_storage",
    "prediction_stage_postgres",
    "prediction_stage_store",
    "schema_migrations",
}

# What a render of the app can reach. The storage modules are excluded because
# they are where the writers are defined: the rule for them is the read-only
# transaction, not the absence of a definition.
UI_SURFACE = (
    "app.py",
    "pages/2_Prediction_Lab.py",
    "pages/3_OpenFooty_Data.py",
    "openfooty_neon_picker_ui.py",
    "prediction_lab_data.py",
    "openfooty_neon_reader.py",
    "prediction_evaluation.py",
)

MIGRATION_RUNNER = "scripts/apply_schema_migrations.py"

WRITE_SQL = ("INSERT", "UPDATE", "DELETE", "CREATE", "ALTER", "DROP", "TRUNCATE")


def _tree(relative: str) -> ast.Module:
    return ast.parse((ROOT / relative).read_text(encoding="utf-8"), filename=relative)


def _imported_names(tree: ast.Module) -> set[tuple[str, str]]:
    """Every ``(module, name)`` pair a file imports, alias-aware."""
    pairs: set[tuple[str, str]] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                pairs.add((node.module, alias.name))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                pairs.add((alias.name, ""))
    return pairs


def _called_names(tree: ast.Module) -> set[tuple[str, str]]:
    """Every ``(receiver, attribute)`` a file calls; ``receiver`` is '' for a bare name."""
    calls: set[tuple[str, str]] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        function = node.func
        if isinstance(function, ast.Name):
            calls.add(("", function.id))
        elif isinstance(function, ast.Attribute):
            calls.add(("", function.attr))
            if isinstance(function.value, ast.Name):
                calls.add((function.value.id, function.attr))
    return calls


class _Cursor:
    def __init__(self, log):
        self.log = log
        self.rows: list[tuple] = []
        self.count = 0

    def execute(self, sql, params=None):
        self.log.append((" ".join(str(sql).split()), params))
        self.rows = []
        return self

    def executemany(self, sql, seq_of_params):
        self.log.append((" ".join(str(sql).split()), list(seq_of_params)))
        return self

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return (self.count,)

    def close(self):
        return None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _RecordingConnection:
    """A connection that records the statements a caller issues."""

    def __init__(self):
        self.statements: list[tuple[str, object]] = []

    def cursor(self):
        return _Cursor(self.statements)

    def commit(self):
        return None

    def rollback(self):
        return None

    def close(self):
        return None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def executed(self) -> str:
        return " | ".join(statement for statement, _params in self.statements)

    def statements_starting_with(self, keyword: str) -> list[str]:
        return [
            statement
            for statement, _params in self.statements
            if statement.upper().startswith(keyword.upper())
        ]


class WriteEntryPointTests(unittest.TestCase):
    def test_every_listed_write_entry_point_exists(self):
        # The review found two names that existed nowhere, which made the ban
        # vacuous. Resolve each one by import so that cannot recur.
        for module_name, attribute in WRITE_ENTRY_POINTS:
            module = importlib.import_module(module_name)
            entry_point = getattr(module, attribute, None)
            self.assertTrue(
                callable(entry_point),
                f"{module_name}.{attribute} does not exist; the write-path ban is vacuous",
            )

    def test_the_listed_set_matches_the_writers_the_scripts_use(self):
        used = set()
        for relative in ("scripts/run_prediction_stage.py", "scripts/backfill_ledger_duplicates.py"):
            used |= {
                pair
                for pair in _imported_names(_tree(relative))
                if pair[0] in WRITER_MODULES and pair[1] in {name for _m, name in WRITE_ENTRY_POINTS}
            }
        self.assertEqual(
            used,
            {
                ("prediction_storage", "supersede_ledger_rows"),
                ("prediction_stage_postgres", "save_prediction_stage"),
                ("prediction_stage_store", "save_prediction_stage"),
            },
            "the scripts must still exercise the writers this file pins",
        )


class UiSurfaceTests(unittest.TestCase):
    def test_no_ui_module_imports_or_calls_a_writer(self):
        writer_names = {name for _module, name in WRITE_ENTRY_POINTS}
        for relative in UI_SURFACE:
            tree = _tree(relative)
            imported = _imported_names(tree)
            called = _called_names(tree)
            for module_name, attribute in WRITE_ENTRY_POINTS:
                self.assertNotIn(
                    (module_name, attribute),
                    imported,
                    f"{relative} imports {module_name}.{attribute}",
                )
                self.assertNotIn(
                    ("", attribute),
                    called,
                    f"{relative} calls {attribute}()",
                )
            for receiver in WRITER_MODULES:
                for _receiver, attribute in called:
                    if attribute in writer_names:
                        self.assertNotEqual(
                            _receiver,
                            receiver,
                            f"{relative} calls {receiver}.{attribute}()",
                        )

    def test_the_scan_actually_sees_the_ui_code(self):
        # A scanner that reads nothing passes everything, so prove it resolves
        # the readers the pages genuinely use.
        imported = set()
        for relative in UI_SURFACE:
            imported |= _imported_names(_tree(relative))

        self.assertIn(("prediction_storage", "load_prediction_ledger"), imported)
        self.assertIn(("prediction_stage_postgres", "load_prediction_stages"), imported)


class WriterRoutingTests(unittest.TestCase):
    def setUp(self):
        schema_migrations.forget_ensured_schemas()

    def tearDown(self):
        schema_migrations.forget_ensured_schemas()

    def test_the_ledger_writer_uses_the_database_it_is_given(self):
        connection = _RecordingConnection()
        seen = []

        def connect(url):
            seen.append(url)
            return connection

        with mock.patch.object(prediction_storage, "_connect", connect):
            with mock.patch.object(prediction_storage, "Jsonb", lambda value: value):
                prediction_storage.save_prediction_records("postgresql://lab/ledger", [])

        self.assertEqual(seen, ["postgresql://lab/ledger"])
        self.assertIn("CREATE TABLE IF NOT EXISTS prediction_ledger", connection.executed())

    def test_the_ledger_reader_is_read_only_and_issues_no_ddl(self):
        connection = _RecordingConnection()
        seen = []

        def connect(url, **kwargs):
            seen.append((url, kwargs))
            return connection

        with mock.patch.object(prediction_storage, "connect_database", connect):
            records = prediction_storage.load_prediction_ledger("postgresql://canonical/db")

        self.assertEqual(records, [])
        self.assertEqual([url for url, _options in seen], ["postgresql://canonical/db"])
        self.assertIs(seen[0][1].get("read_only"), True, "a read must open a read-only transaction")
        self.assertEqual(len(connection.statements_starting_with("SELECT")), 1)
        for keyword in WRITE_SQL:
            self.assertEqual(
                connection.statements_starting_with(keyword),
                [],
                "a read must not issue " + keyword,
            )

    def test_the_stage_writer_uses_the_database_it_is_given(self):
        connection = _RecordingConnection()
        seen = []
        record = {
            "fixture_id": "fx-1",
            "stage": "early",
            "predicted_at_utc": "2026-01-01T10:00:00+00:00",
            "kickoff_at_utc": "2026-01-02T15:00:00+00:00",
            "model_version": "v1",
            "mapping_id": "mapping-v1",
            "mapping_sha256": "0" * 64,
            "feature_schema_version": "v1",
            "evidence_ids": ["evidence-1"],
            "status": "active",
            "record_sha256": "0" * 64,
        }

        def connect(url):
            seen.append(url)
            return connection

        with mock.patch.object(prediction_stage_postgres, "validate_stage_record", lambda value: "d" * 64):
            prediction_stage_postgres.save_prediction_stage(
                "postgresql://lab/stages", record, connect=connect
            )

        self.assertEqual(seen, ["postgresql://lab/stages"])
        created = " ".join(connection.statements_starting_with("CREATE")).upper()
        self.assertIn("CREATE TABLE IF NOT EXISTS PREDICTION_STAGES", created)
        self.assertEqual(len(connection.statements_starting_with("INSERT")), 1)

    def test_the_stage_reader_is_read_only(self):
        connection = _RecordingConnection()
        seen = []

        def connect(url, **kwargs):
            seen.append((url, kwargs))
            return connection

        # The default connector is what the page uses, so patch that: an injected
        # connector would hide whether the module asks for a read-only session.
        with mock.patch.object(prediction_stage_postgres, "connect_database", connect):
            prediction_stage_postgres.load_prediction_stages("postgresql://canonical/db")

        self.assertEqual([url for url, _options in seen], ["postgresql://canonical/db"])
        self.assertIs(seen[0][1].get("read_only"), True, "stage reads must be read-only")
        self.assertEqual(connection.statements_starting_with("CREATE"), [])


class MigrationSeparationTests(unittest.TestCase):
    def test_no_application_module_imports_the_migration_runner(self):
        for relative in UI_SURFACE:
            imported = _imported_names(_tree(relative))
            self.assertNotIn(("schema_migrations", "ensure_schema"), imported, relative)
            self.assertNotIn(("scripts.apply_schema_migrations", ""), imported, relative)

    def test_only_the_migration_script_calls_ensure_schema(self):
        callers = []
        for path in ROOT.rglob("*.py"):
            relative = path.relative_to(ROOT).as_posix()
            if relative.startswith((".git", "tests/")) or relative == "schema_migrations.py":
                continue
            if ("schema_migrations", "ensure_schema") in _called_names(_tree(relative)):
                callers.append(relative)
            elif (relative.endswith("apply_schema_migrations.py")
                  and ("", "ensure_schema") in _called_names(_tree(relative))):
                callers.append(relative)

        self.assertEqual(sorted(set(callers)), [MIGRATION_RUNNER])

    def test_the_migration_script_is_a_separate_entry_point(self):
        tree = _tree(MIGRATION_RUNNER)
        functions = {
            node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
        }
        self.assertIn("main", functions)

        for module_name in ("prediction_storage", "prediction_stage_postgres"):
            module = importlib.import_module(module_name)
            self.assertFalse(
                hasattr(module, "apply_schema_migrations"),
                f"{module_name} must not expose the migration runner",
            )

    def test_importing_the_read_paths_runs_no_migration(self):
        for name in ("prediction_lab_data", "prediction_storage", "prediction_stage_postgres"):
            sys.modules.pop(name, None)
        with mock.patch.object(
            schema_migrations, "ensure_schema", side_effect=AssertionError("startup ran migrations")
        ):
            for name in ("prediction_lab_data", "prediction_storage", "prediction_stage_postgres"):
                importlib.import_module(name)

        self.assertTrue(sys.modules.get("prediction_lab_data"))


if __name__ == "__main__":
    unittest.main()
