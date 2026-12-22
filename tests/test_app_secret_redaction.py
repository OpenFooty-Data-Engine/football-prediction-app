"""Runtime traces must not leak secrets, including those inside TOML sections."""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock

import streamlit

ROOT = Path(__file__).resolve().parent.parent


class RedactionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("app_redaction_test", ROOT / "app.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules["app_redaction_test"] = module
        spec.loader.exec_module(module)
        cls.app = module

    def test_leaf_values_are_collected_through_sections_and_lists(self):
        tree = {
            "GITHUB_REPORT_TOKEN": "top-level-token",
            "neon": {
                "database_url": "postgresql://user:pw@host/db",
                "nested": [{"api_key": "nested-key"}],
            },
            "enabled": True,
        }

        values = self.app._secret_values(tree)

        self.assertIn("top-level-token", values)
        self.assertIn("postgresql://user:pw@host/db", values)
        self.assertIn("nested-key", values)
        self.assertNotIn("True", values, "a boolean is config, not a secret")

    def test_section_secret_is_redacted_from_a_traceback(self):
        secrets = {"neon": {"database_url": "section-secret-9f3a"}}
        trace = 'File "x.py", line 1\n  RuntimeError: connect failed for section-secret-9f3a'

        with mock.patch.object(streamlit, "secrets", secrets):
            redacted = self.app._redact_runtime_trace(trace)

        self.assertNotIn("section-secret-9f3a", redacted)
        self.assertIn("[REDACTED]", redacted)

    def test_top_level_secret_is_still_redacted(self):
        with mock.patch.object(streamlit, "secrets", {"OPENFOOTY_APP_READONLY_DATABASE_URL": "top-secret-123"}):
            redacted = self.app._redact_runtime_trace("failed with top-secret-123")

        self.assertNotIn("top-secret-123", redacted)

    def test_a_boolean_secret_does_not_mangle_the_trace(self):
        with mock.patch.object(streamlit, "secrets", {"FLAG": True}):
            redacted = self.app._redact_runtime_trace("ValueError: valid=True")

        self.assertIn("valid=True", redacted)

    def test_pattern_redaction_still_applies(self):
        with mock.patch.object(streamlit, "secrets", {}):
            redacted = self.app._redact_runtime_trace(
                "postgresql://user:hunter2@db.internal:5432/app"
            )

        self.assertNotIn("hunter2", redacted)


if __name__ == "__main__":
    unittest.main()
