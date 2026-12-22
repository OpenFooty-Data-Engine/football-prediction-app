"""Guard the CI contract: the Python tests workflow runs the full suite."""
from __future__ import annotations

import unittest
from pathlib import Path

WORKFLOW = (
    Path(__file__).resolve().parent.parent / ".github" / "workflows" / "tests.yml"
)


class PythonTestsWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_ci_installs_the_development_requirements(self):
        self.assertIn("pip install -r requirements-dev.txt", self.text)

    def test_ci_runs_the_full_pytest_suite(self):
        # `unittest discover` skipped the module-level test functions, so the
        # workflow must invoke pytest, which collects both styles.
        self.assertIn("-m pytest -q", self.text)
        self.assertNotIn("python -m unittest discover", self.text)
        # The suite runs under coverage so the floor is measured on the same run
        # that decides pass or fail.
        self.assertIn("--fail-under=", self.text)

    def test_ci_keeps_the_compile_and_smoke_checks(self):
        self.assertIn("python -m compileall -q .", self.text)
        self.assertIn("python deployment_smoke_check.py", self.text)

    def test_ci_stays_read_only(self):
        self.assertIn("permissions:\n  contents: read", self.text)


if __name__ == "__main__":
    unittest.main()
