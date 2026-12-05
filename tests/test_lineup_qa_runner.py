"""Tests for safe retry-context ingestion by the read-only Lineup QA runner."""
import io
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


    def test_all_provider_quotas_emit_markers_for_retry_suppression(self):
        stderr = io.StringIO()
        with patch.dict(os.environ, {
            "CLOUDFLARE_ACCOUNT_ID": "account-one",
            "CLOUDFLARE_API_TOKEN": "token-one",
            "CLOUDFLARE_ACCOUNT_ID2": "account-two",
            "CLOUDFLARE_API_TOKEN2": "token-two",
        }), patch.object(lineup_qa_runner.core, "MODELS", ["test-model"]), patch.object(
            lineup_qa_runner.core, "request_model",
            side_effect=[lineup_qa_runner.core.QuotaError("quota"),
                         lineup_qa_runner.core.QuotaError("quota")],
        ), patch("sys.stderr", stderr):
            with self.assertRaises(lineup_qa_runner.core.QuotaError):
                lineup_qa_runner.infer({"messages": []})
        self.assertIn("CLOUDFLARE_ACCOUNT_QUOTA_EXHAUSTED", stderr.getvalue())
        self.assertIn("CLOUDFLARE_MANUAL_DIAGNOSIS_REQUIRED", stderr.getvalue())

    def test_empty_path_returns_empty_context(self):
        with patch.dict(os.environ, {"AGENT_RETRY_CONTEXT_PATH": ""}, clear=False):
            self.assertEqual(lineup_qa_runner.read_retry_context(), "")


if __name__ == "__main__":
    unittest.main()
