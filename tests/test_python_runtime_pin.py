"""The deployed Python version must be the one CI tests."""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIN = ROOT / ".python-version"
TESTS_WORKFLOW = ROOT / ".github" / "workflows" / "tests.yml"

SUPPORTED = {"3.11", "3.12", "3.13", "3.14"}


class RuntimePinTests(unittest.TestCase):
    def setUp(self):
        self.pin_text = PIN.read_text(encoding="utf-8").strip()
        self.workflow = TESTS_WORKFLOW.read_text(encoding="utf-8")

    def test_the_deployment_interpreter_is_pinned(self):
        self.assertTrue(PIN.exists(), msg="The host has no Python version pin.")
        self.assertRegex(self.pin_text, r"^3\.\d+(\.\d+)?$")
        self.assertIn(self.pin_text.split(".")[0] + "." + self.pin_text.split(".")[1], SUPPORTED)

    def test_ci_installs_the_pinned_runtime(self):
        # The pin governs the host, so CI must install that same file; a second
        # hard-coded version is exactly how production drifted onto an untested
        # interpreter while CI stayed on 3.11.
        self.assertIn("python-version-file: .python-version", self.workflow)

    def test_the_required_check_keeps_its_name(self):
        # Branch protection requires this exact check, so the job name is part of
        # the contract and must not be renamed by a version change.
        self.assertIn("name: Python 3.11 checks", self.workflow)
        self.assertIn('python-version: "3.11"', self.workflow)

    def test_the_suite_runs_on_the_pinned_runtime(self):
        runtime_job = self.workflow.split("name: Python runtime checks", 1)
        self.assertEqual(len(runtime_job), 2, msg="The pinned-runtime job is missing.")
        self.assertIn("python -m pytest -q", runtime_job[1])
        self.assertIn("python deployment_smoke_check.py", runtime_job[1])


if __name__ == "__main__":
    unittest.main()
