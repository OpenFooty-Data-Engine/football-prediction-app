"""Regression tests for safe no-op publication handling."""
import base64
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from scripts.cloud_agent import publish_pr, auto_merge_pr


class PublisherNoOpTests(unittest.TestCase):
    def test_identical_proposal_does_not_create_branch_or_pull_request(self):
        with tempfile.TemporaryDirectory() as directory:
            previous = Path.cwd()
            try:
                os.chdir(directory)
                Path("agent-patch.json").write_text(json.dumps({
                    "target_repository": "football-prediction-app",
                    "access_mode": "test_only",
                    "summary": "unchanged test",
                    "changes": [{
                        "repo": "football-prediction-app",
                        "path": "test_example.py",
                        "content": "same content\n",
                    }],
                }), encoding="utf-8")
                output = Path(directory) / "github-output.txt"
                env = {
                    "GH_AGENT_TOKEN": "test-token",
                    "TARGET_REPOSITORY": "app",
                    "ACCESS_MODE": "test_only",
                    "AGENT_TASK": "No-op publisher regression fixture",
                    "AGENT_TARGET_FILES": "test_example.py",
                    "GITHUB_RUN_ID": "12345",
                    "GITHUB_OUTPUT": str(output),
                }
                response = {
                    "type": "file",
                    "encoding": "base64",
                    "content": base64.b64encode(b"same content\n").decode("ascii"),
                    "sha": "a" * 40,
                }
                with patch.dict(os.environ, env, clear=False), patch.object(
                    publish_pr, "request", return_value=response
                ) as request_mock:
                    publish_pr.main()
                self.assertEqual(output.read_text(encoding="utf-8"), "pr_number=0\n")
                request_mock.assert_called_once()
                self.assertIn("/contents/test_example.py?ref=main", request_mock.call_args.args[2])
            finally:
                os.chdir(previous)

    def test_merge_stage_treats_no_op_sentinel_as_successful_skip(self):
        with patch.dict(os.environ, {"PR_NUMBER": "0"}, clear=False):
            output = StringIO()
            with redirect_stdout(output):
                auto_merge_pr.main()
        self.assertIn("merge stage skipped", output.getvalue())


if __name__ == "__main__":
    unittest.main()
