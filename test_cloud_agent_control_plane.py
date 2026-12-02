"""Offline tests for the cloud-agent command and merge allowlists."""
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parent

def load_script(name, relative):
    path = ROOT / relative
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

parser = load_script("cloud_agent_parse_trigger", "scripts/cloud_agent/parse_trigger.py")
merge = load_script("cloud_agent_auto_merge", "scripts/cloud_agent/auto_merge_pr.py")

class CloudAgentControlPlaneTests(unittest.TestCase):
    def test_owner_command_accepts_only_fixed_command_shape(self):
        self.assertEqual(
            parser.parse_owner_command("/cloud-agent run app test_sample.py"),
            ("app", "test_sample.py"),
        )
        self.assertEqual(
            parser.parse_owner_command("/cloud-agent run engine tests/test_sample.py"),
            ("engine", "tests/test_sample.py"),
        )

    def test_owner_command_rejects_arbitrary_task_text(self):
        with self.assertRaises(ValueError):
            parser.parse_owner_command("/cloud-agent run app test_sample.py please change app.py")
        with self.assertRaises(ValueError):
            parser.parse_owner_command("cloud-agent run app test_sample.py")

    def test_trigger_path_allowlist_accepts_python_tests(self):
        self.assertTrue(parser.safe_target("test_sample.py"))
        self.assertTrue(parser.safe_target("tests/test_sample.py"))
        self.assertTrue(merge.safe_path("tests/test_sample.py"))

    def test_trigger_path_allowlist_rejects_production_and_traversal(self):
        for path in ("app.py", "engine.py", "../test_sample.py", "tests/../../app.py",
                     ".github/workflows/test_sample.py", "scripts/cloud_agent/test_sample.py"):
            with self.subTest(path=path):
                self.assertFalse(parser.safe_target(path))
                self.assertFalse(merge.safe_path(path))

if __name__ == "__main__":
    unittest.main()
