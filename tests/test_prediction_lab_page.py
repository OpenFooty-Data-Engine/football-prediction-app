"""Boot test for the Prediction Lab page without database credentials."""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock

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
        # An unconfigured database makes the whole page meaningless, so the page
        # states it as a warning rather than a passing note.
        messages = [str(item.value) for item in app.warning] + [
            str(item.value) for item in app.info
        ]
        self.assertTrue(
            any("PostgreSQL" in message and "DATABASE_URL" in message for message in messages),
            msg="The page did not explain that history needs DATABASE_URL.",
        )

        # The local file must be named as a local file, not as production history.
        captions = [str(item.value) for item in app.caption]
        self.assertTrue(any("local SQLite file" in caption for caption in captions))
        self.assertTrue(
            any("ledger evaluation is unavailable" in message.lower() for message in messages),
            msg="The page did not make the missing ledger evaluation explicit.",
        )

    def test_performance_figures_carry_their_sample_and_period(self):
        app = AppTest.from_file(str(PAGE)).run(timeout=60)

        captions = " ".join(str(item.value) for item in app.caption)
        self.assertIn("Held-out validation", captions)
        # Provenance must survive a reader who only looks at the tiles: a page
        # headed "Performance dashboard" showed "Accuracy 46.15%" beside
        # "Verified unique fixtures 0" and was read as measured performance.
        labels = [str(item.label) for item in app.metric]
        self.assertIn("Validation accuracy", labels)
        self.assertNotIn("Accuracy", labels)
        self.assertIn("39 matches", captions)
        self.assertIn("2026-11-27 to 2026-12-13", captions)
        self.assertIn("not live prediction performance", captions)

    def test_page_has_no_free_text_path_inputs_or_provider_snapshot_default(self):
        source = PAGE.read_text(encoding="utf-8")

        self.assertNotIn("st.text_input", source)
        self.assertNotIn("espn" + "_snapshot", source)
        app = AppTest.from_file(str(PAGE)).run(timeout=60)
        self.assertEqual(len(app.sidebar.text_input), 0)


class PredictionLabCacheTests(unittest.TestCase):
    """A rerun must not re-query the ledger; the refresh button must."""

    def test_render_readonly_environment_url_survives_missing_streamlit_secrets(self):
        import os

        with mock.patch.dict(
            os.environ,
            {"OPENFOOTY_PREDICTION_DATABASE_URL": "postgresql://readonly:secret@db.example.com/app"},
            clear=False,
        ), mock.patch(
            "prediction_lab_data.load_stage_records", return_value=[]
        ), mock.patch("prediction_lab_data.ledger_evaluation", return_value={}):
            app = AppTest.from_file(str(PAGE)).run(timeout=60)

        self.assertEqual(len(app.exception), 0)
        captions = " ".join(str(item.value) for item in app.sidebar.caption)
        self.assertIn("Forecast stages: PostgreSQL", captions)
        messages = " ".join(
            str(item.value)
            for item in list(app.error) + list(app.warning) + list(app.info)
        )
        self.assertNotIn("No database is configured", messages)

    def _run(self, app):
        return app.run(timeout=60)

    def test_the_sidebar_does_not_present_the_sqlite_fallback_as_the_stage_store(self):
        # The sidebar used to name data/prediction-stages.sqlite3 in every state,
        # which reads as "stages live in a local file" even though
        # load_stage_records reads PostgreSQL whenever a database is configured.
        with mock.patch(
            "prediction_lab_data.load_stage_records", return_value=[]
        ), mock.patch("prediction_lab_data.ledger_evaluation", return_value={}):
            app = AppTest.from_file(str(PAGE))
            app.secrets["OPENFOOTY_PREDICTION_DATABASE_URL"] = "postgresql://user:secret@db.example.com:5432/app"
            self._run(app)

        captions = " ".join(str(item.value) for item in app.sidebar.caption)
        self.assertIn("Forecast stages: PostgreSQL", captions)
        self.assertNotIn("Stage store: data/", captions)

    def test_reads_are_cached_between_reruns(self):
        calls = []

        def records(*args, **kwargs):
            calls.append("records")
            return []

        def ledger(*args, **kwargs):
            calls.append("ledger")
            return {"records_total": 0}

        with mock.patch(
            "prediction_lab_data.load_stage_records", side_effect=records
        ), mock.patch("prediction_lab_data.ledger_evaluation", side_effect=ledger):
            app = AppTest.from_file(str(PAGE))
            app.secrets["OPENFOOTY_PREDICTION_DATABASE_URL"] = "postgresql://user:secret@db.example.com:5432/app"
            self._run(app)
            self._run(app)

        self.assertEqual(calls.count("records"), 1)
        self.assertEqual(calls.count("ledger"), 1)

    def test_the_refresh_button_drops_the_cache(self):
        calls = []

        def records(*args, **kwargs):
            calls.append("records")
            return []

        with mock.patch("prediction_lab_data.load_stage_records", side_effect=records):
            app = AppTest.from_file(str(PAGE))
            app.secrets["OPENFOOTY_PREDICTION_DATABASE_URL"] = "postgresql://user:secret@db.example.com:5432/app"
            self._run(app)
            self._run(app)
            self.assertEqual(calls.count("records"), 1)

            app.sidebar.button[0].click().run(timeout=60)

        self.assertEqual(calls.count("records"), 2)


class PredictionLabErrorDisplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("page2_error_test", PAGE)
        module = importlib.util.module_from_spec(spec)
        sys.modules["page2_error_test"] = module
        spec.loader.exec_module(module)
        cls.page = module

    def test_only_the_error_class_is_shown(self):
        error = RuntimeError("password=hunter2 host=db.internal connection refused")

        shown = self.page.safe_error(error)

        self.assertEqual(shown, "RuntimeError")
        self.assertNotIn("hunter2", shown)

    def test_the_page_never_interpolates_a_raw_error_message(self):
        source = PAGE.read_text(encoding="utf-8")

        self.assertNotIn('f"{type(error).__name__}: {error}"', source)

    def test_a_mapping_failure_never_renders_the_raw_message(self):
        with mock.patch(
            "prediction_lab_data.mapping_summary",
            side_effect=RuntimeError("password=hunter2 host=db.internal"),
        ):
            app = AppTest.from_file(str(PAGE)).run(timeout=60)

        self.assertEqual(len(app.exception), 0)
        errors = " ".join(str(item.value) for item in app.error)
        captions = " ".join(str(item.value) for item in app.caption)
        self.assertIn("RuntimeError", errors)
        self.assertNotIn("hunter2", errors)
        self.assertNotIn("db.internal", errors)
        self.assertIn("withheld", captions)


if __name__ == "__main__":
    unittest.main()
