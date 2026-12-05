"""Tests for safe retry-context ingestion by the read-only Lineup QA runner."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.agent_roles import lineup_qa_runner


class LineupQARetryContextTests(unittest.TestCase):
    def test_reads_context_only_from_runner_temp(self):
        with tempfile.TemporaryDirectory() as temp:
            runner_temp = Path(temp) / "runner"
            runner_temp.mkdir()
            context = runner_temp / "previous-failure.txt"
            context.write_text("ModuleNotFoundError from previous attempt", encoding="utf-8")
            with patch.dict(os.environ, {
                "RUNNER_TEMP": str(runner_temp),
                "AGENT_RETRY_CONTEXT_PATH": str(context),
            }):
                value = lineup_qa_runner.read_retry_context()
        self.assertIn("ModuleNotFoundError", value)

    def test_ignores_context_path_outside_runner_temp(self):
        with tempfile.TemporaryDirectory() as temp:
            runner_temp = Path(temp) / "runner"
            runner_temp.mkdir()
            outside = Path(temp) / "outside.txt"
            outside.write_text("untrusted path", encoding="utf-8")
            with patch.dict(os.environ, {
                "RUNNER_TEMP": str(runner_temp),
                "AGENT_RETRY_CONTEXT_PATH": str(outside),
            }):
                value = lineup_qa_runner.read_retry_context()
        self.assertEqual(value, "")

    def test_empty_path_returns_empty_context(self):
        with patch.dict(os.environ, {"AGENT_RETRY_CONTEXT_PATH": ""}, clear=False):
            self.assertEqual(lineup_qa_runner.read_retry_context(), "")


if __name__ == "__main__":
    unittest.main()
