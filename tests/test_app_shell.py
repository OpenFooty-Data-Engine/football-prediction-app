"""Rendered-path test for the dashboard shell in app.py."""
from __future__ import annotations

import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app.py"


class AppShellTests(unittest.TestCase):
    def test_shell_renders_status_and_keeps_the_picker(self):
        app = AppTest.from_file(str(APP), default_timeout=60).run()

        self.assertFalse(app.exception)
        captions = [str(item.value) for item in app.caption]
        # Without secrets the data source is unconfigured, which is reported as a
        # warning because the picker is disabled; it is a caption when configured.
        status = [str(item.value) for item in app.warning] + captions
        self.assertTrue(
            any(text.startswith("Data source:") for text in status),
            status,
        )
        self.assertTrue(any("Deployment build" in caption for caption in captions))
        self.assertGreaterEqual(len(app.expander), 2)

    def test_shell_explains_what_each_surface_does(self):
        app = AppTest.from_file(str(APP), default_timeout=60).run()

        body = " ".join(str(item.value) for item in app.markdown)
        self.assertIn("Fixtures", body)
        self.assertIn("Prediction Lab", body)
        self.assertIn("no provider collection", body)


if __name__ == "__main__":
    unittest.main()
