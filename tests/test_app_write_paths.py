"""The deployed app must not be able to mutate the Prediction Lab schema.

The production role ``openfooty_prediction_app`` holds INSERT, UPDATE and DELETE
on every Prediction Lab table, because the writer scripts share the credential.
The app itself only reads, so the guarantees that matter are structural: no UI
module reaches a write entry point, and every read opens a read-only
transaction.
"""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

WRITE_ENTRY_POINTS = (
    "save_prediction_records",
    "supersede_ledger_rows",
    "save_prediction_stage",
    "save_stage_record",
    "apply_schema_migrations",
)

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


def _main_guard_index(lines: list[str]) -> int:
    for index, line in enumerate(lines):
        if "__main__" in line and "__name__" in line:
            return index
    return len(lines)


def _runtime_call_sites(source: str, name: str) -> list[str]:
    """Calls of ``name`` outside its own definition and its CLI block."""
    lines = source.splitlines()
    guard = _main_guard_index(lines)
    sites = []
    for index, line in enumerate(lines):
        if f"{name}(" not in line or index > guard:
            continue
        stripped = line.strip()
        if stripped.startswith((f"def {name}(", f"async def {name}(")):
            continue
        if stripped.startswith((f"{name} =", f"{name}: ")):
            continue
        sites.append(stripped)
    return sites


class WritePathTests(unittest.TestCase):
    def test_no_ui_module_calls_a_write_entry_point(self):
        for relative in UI_SURFACE:
            source = (ROOT / relative).read_text(encoding="utf-8")
            for name in WRITE_ENTRY_POINTS:
                self.assertEqual(
                    _runtime_call_sites(source, name),
                    [],
                    msg=f"{relative} calls {name}(); the deployed app is read-only",
                )

    def test_writers_are_only_reached_from_scripts_or_tests(self):
        callers = set()
        for path in ROOT.rglob("*.py"):
            relative = path.relative_to(ROOT).as_posix()
            if relative.startswith((".git", "tests/")):
                continue
            source = path.read_text(encoding="utf-8", errors="ignore")
            for name in WRITE_ENTRY_POINTS:
                # A writer calling another writer in the same module is the
                # storage layer doing its job; the rule is about other callers.
                if f"def {name}(" in source:
                    continue
                if _runtime_call_sites(source, name):
                    callers.add(relative)
        allowed = {relative for relative in callers if relative.startswith("scripts/")}
        self.assertEqual(callers - allowed, set(), "writers must live in scripts/")

    def test_the_read_paths_the_ui_uses_are_read_only(self):
        storage_source = (ROOT / "prediction_storage.py").read_text(encoding="utf-8")
        stage_source = (ROOT / "prediction_stage_postgres.py").read_text(encoding="utf-8")
        reader_source = (ROOT / "openfooty_neon_reader.py").read_text(encoding="utf-8")

        self.assertIn("_read_connect", storage_source)
        self.assertIn("read_only=True", stage_source)
        self.assertIn("read_only=True", reader_source)


if __name__ == "__main__":
    unittest.main()
