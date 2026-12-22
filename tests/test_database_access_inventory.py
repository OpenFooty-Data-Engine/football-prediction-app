"""The database access inventory must stay true to the code.

A grant proposal is only useful if the operations it counts are the operations
the repository performs. These checks fail when the code grows an operation the
inventory does not describe.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "PREDICTION_LAB_DATABASE_ACCESS.md"

PREDICTION_LAB_TABLES = (
    "prediction_ledger",
    "prediction_stages",
    "schema_migrations",
    "tipmaster_benchmark_records",
    "upcoming_fixture_staging",
)

# Tables with no code path. A reference appearing here means the inventory, and
# therefore the grant proposal, is out of date.
UNUSED_TABLES = ("tipmaster_benchmark_records", "upcoming_fixture_staging")


def _source_files():
    for path in ROOT.rglob("*"):
        if not path.is_file() or path.suffix not in {".py", ".sql"}:
            continue
        relative = path.relative_to(ROOT).as_posix()
        if relative.startswith(("tests/", ".git/", "docs/")):
            continue
        yield relative, path.read_text(encoding="utf-8", errors="ignore")


class InventoryTests(unittest.TestCase):
    def test_the_document_covers_every_table(self):
        text = DOC.read_text(encoding="utf-8")

        for table in PREDICTION_LAB_TABLES:
            self.assertIn(table, text, f"{table} is missing from the inventory")

    def test_no_destructive_statement_exists(self):
        # SQL statements here start a line inside a string literal; prose such as
        # "what retention would delete from an archive" does not.
        pattern = re.compile(
            r"^\s*(DELETE\s+FROM|TRUNCATE\s+TABLE|DROP\s+TABLE)\b",
            re.IGNORECASE | re.MULTILINE,
        )

        offenders = [
            f"{relative}: {pattern.search(source).group(0)}"
            for relative, source in _source_files()
            if pattern.search(source)
        ]

        self.assertEqual(offenders, [], "a destructive statement needs a grant review")

    def test_the_unused_tables_are_still_unused(self):
        for table in UNUSED_TABLES:
            for relative, source in _source_files():
                self.assertNotIn(
                    table,
                    source,
                    f"{relative} now references {table}; update the grant proposal",
                )

    def test_the_ledger_writes_only_from_scripts(self):
        callers = []
        for relative, source in _source_files():
            if (
                "def save_prediction_records(" in source
                or "def save_prediction_stage(" in source
            ):
                continue
            if "save_prediction_records(" in source or "save_prediction_stage(" in source:
                callers.append(relative)

        self.assertTrue(callers, "the ledger writers should still exist")
        for relative in callers:
            self.assertTrue(
                relative.startswith("scripts/") or relative == "prediction_stage_store.py",
                f"{relative} writes Prediction Lab rows outside scripts/",
            )


if __name__ == "__main__":
    unittest.main()
