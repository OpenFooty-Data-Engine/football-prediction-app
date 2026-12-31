"""WS2: the canonical database must never carry the Lab's prediction stores.

The separation script is read-only and prints (does not run) the operator DDL
that removes the empty legacy co-located tables. These tests keep the DDL and
the script honest.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import unittest
from pathlib import Path

import prediction_lab_data as lab

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "prediction_lab" / "verify_separation.py"


def _load_script_module():
    spec = importlib.util.spec_from_file_location("verify_separation", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SeparationScriptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = _load_script_module()

    def test_legacy_targets_are_public_only(self):
        self.assertEqual(
            self.module.LEGACY_LEDGER,
            "public.prediction_ledger",
        )
        self.assertEqual(self.module.LEGACY_STAGES, "public.prediction_stages")

    def test_engine_ledger_is_never_touched(self):
        for statement in self.module.RECOMMENDED_DROP_DDL:
            self.assertNotIn("openfooty", statement)
        self.assertEqual(len(self.module.RECOMMENDED_DROP_DDL), 3)
        self.assertEqual(
            {stmt.split('"')[-2] for stmt in self.module.RECOMMENDED_DROP_DDL},
            {"schema_migrations", "prediction_ledger", "prediction_stages"},
        )

    def test_script_rejects_operation_flags(self):
        result = run_script(["--apply"])
        self.assertEqual(result.returncode, 2)
        self.assertIn("read-only", result.stdout + result.stderr)

    def test_drop_ddl_printed_mentions_exact_tables(self):
        stdout = run_script(["--help"]).stdout
        self.assertIn("prediction_ledger", stdout)
        self.assertIn("prediction_stages", stdout)


class LabSourceTests(unittest.TestCase):
    def test_legacy_secret_named_for_separation_traceability(self):
        source = lab.connection_source(
            ("OPENFOOTY_PREDICTION_DATABASE_URL (environment)", ""),
            ("DATABASE_URL (secrets)", "postgresql://legacy/lab"),
        )
        self.assertEqual(source, "DATABASE_URL (secrets)")


def run_script(arguments):
    return __import__("subprocess").run(
        [
            __import__("sys").executable,
            str(SCRIPT),
            *arguments,
            "--canonical-url",
            "postgresql://x:x@h/x",
            "--lab-url",
            "postgresql://x:x@h/x",
        ],
        capture_output=True,
        text=True,
    )


if __name__ == "__main__":
    unittest.main()