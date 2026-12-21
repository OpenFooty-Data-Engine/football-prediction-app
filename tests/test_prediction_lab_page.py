"""Boot test for the Prediction Lab page without database credentials."""
from __future__ import annotations

import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

PAGE = Path(__file__).parents[1] / "pages" / "2_Prediction_Lab.py"


class PredictionLabPageTests(unittest.TestCase):
    def test_page_renders_and_names_the_postgres_requirement(self):
        app = AppTest.from_file(str(PAGE)).run(timeout=60)

        self.assertEqual(
            len(app.exception),
            0,
            msg="The Prediction Lab raised an uncaught exception without DATABASE_URL.",
        )
        messages = [str(item.value) for item in app.info]
        self.assertTrue(
            any("PostgreSQL" in message and "DATABASE_URL" in message for message in messages),
            msg="The page did not explain that history needs DATABASE_URL.",
        )
        captions = [str(item.value) for item in app.caption]
        self.assertTrue(any("SQLite fallback" in caption for caption in captions))
        self.assertTrue(
            any("SQLite fallback" in message for message in messages),
            msg="The page did not identify the local SQLite fallback.",
        )
        self.assertTrue(
            any("Ledger evaluation is unavailable" in message for message in messages),
            msg="The page did not make the missing ledger evaluation explicit.",
        )

    def test_page_has_no_free_text_path_inputs_or_provider_snapshot_default(self):
        source = PAGE.read_text(encoding="utf-8")

        self.assertNotIn("st.text_input", source)
        self.assertNotIn("espn" + "_snapshot", source)
        app = AppTest.from_file(str(PAGE)).run(timeout=60)
        self.assertEqual(len(app.sidebar.text_input), 0)


if __name__ == "__main__":
    unittest.main()
