"""Tests for the read-only Neon credential check."""
from __future__ import annotations

import importlib.util
import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).parents[1] / "scripts" / "check_neon_readonly.py"
SPEC = importlib.util.spec_from_file_location("check_neon_readonly", SCRIPT)
check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check)


class CheckNeonReadonlyTests(unittest.TestCase):
    def test_a_missing_url_is_reported_without_a_traceback(self):
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            code = check.main([])

        self.assertEqual(code, 2)
        self.assertIn("OPENFOOTY_APP_READONLY_DATABASE_URL", stderr.getvalue())

    def test_an_auth_failure_names_the_role_and_hides_the_password(self):
        url = "postgresql://someone:sup3r-secret@host/db"
        error = RuntimeError(
            'connection failed: ERROR:  password authentication failed for user "someone"'
        )

        stdout = io.StringIO()
        with mock.patch.object(check, "_connect", side_effect=error):
            with redirect_stdout(stdout):
                code = check.run(url)

        output = stdout.getvalue()
        self.assertEqual(code, 2)
        self.assertIn("CONNECT: FAILED", output)
        self.assertIn("authentication failed", output)
        self.assertNotIn("sup3r-secret", output)
        self.assertNotIn("postgresql://", output)

    def test_the_script_embeds_no_credential(self):
        source = SCRIPT.read_text(encoding="utf-8")

        self.assertNotIn("npg_", source)
        self.assertNotIn("channel_binding=", source)
        self.assertNotIn("neon.tech", source)


if __name__ == "__main__":
    unittest.main()
