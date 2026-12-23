"""Phone-first layout: nothing on a 390-pixel screen may be clipped or cut off.

The measurements behind these assertions come from a headless browser at
390x844 against the deployed app: the homepage navigation label rendered 409
pixels of text inside a 318-pixel box, a six-row ``st.table`` rendered 529
pixels wide inside a 358-pixel one, so its last two columns could not be reached
at all, and the five tab labels rendered 375 pixels wide inside 358. A static
table cannot scroll; a dataframe can.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

from prediction_evidence_consumer import consume_prediction_evidence_package

ROOT = Path(__file__).resolve().parents[1]
LAB_PAGE = ROOT / "pages" / "2_Prediction_Lab.py"
DATA_PAGE = ROOT / "pages" / "3_OpenFooty_Data.py"
PACKAGE = ROOT / "tests" / "fixtures" / "prediction_evidence_package_v1.json"

# st.page_link renders its label at roughly 7.6 pixels per character, so a label
# longer than this overflows the 318-pixel navigation container.
MAX_NAV_LABEL_CHARACTERS = 40
# The five tab labels share one row that overflowed by 17 pixels at 390 pixels.
# The labels measured 47 characters then and 42 after the rename.
MAX_TAB_LABEL_CHARACTERS = 45


def _stored_record() -> dict:
    package = json.loads(PACKAGE.read_text(encoding="utf-8"))
    return consume_prediction_evidence_package(
        package, stage="early", predicted_at_utc="2026-12-01T00:00:00Z"
    )


def _lab_with_a_stored_stage() -> AppTest:
    with mock.patch(
        "prediction_lab_data.load_stage_records", return_value=[_stored_record()]
    ), mock.patch("prediction_lab_data.ledger_evaluation", return_value={}):
        return AppTest.from_file(str(LAB_PAGE)).run(timeout=120)


class DenseGridTests(unittest.TestCase):
    def test_no_page_renders_a_static_table(self):
        for page in (LAB_PAGE, DATA_PAGE):
            self.assertNotIn(
                "st.table(",
                page.read_text(encoding="utf-8"),
                msg=f"{page.name} still renders a static table that clips on a phone.",
            )

    def test_the_lab_grids_scroll_inside_the_viewport(self):
        app = _lab_with_a_stored_stage()

        self.assertEqual(len(app.exception), 0)
        self.assertEqual(
            len(app.table),
            0,
            msg="The Prediction Lab renders a static HTML table again.",
        )
        # Component scores, chain health and provenance. A fourth grid, probability
        # changes, needs an approved model-input contract: the V1 package in
        # tests/fixtures fails closed until then, so the page must show the blocker
        # rather than silently dropping the grid.
        self.assertGreaterEqual(len(app.dataframe), 3)
        self.assertTrue(
            any(
                "MODEL_INPUT_CONTRACT_NOT_APPROVED" in str(error.value)
                for error in app.error
            ),
            msg="A blocked forecast must name the blocker on the page.",
        )


class NavigationTests(unittest.TestCase):
    def test_home_navigation_labels_fit_a_phone(self):
        app = AppTest.from_file(str(ROOT / "app.py")).run(timeout=60)

        labels = [str(link.value) for link in app.get("page_link")]

        self.assertTrue(labels, msg="The homepage lost its page links.")
        for label in labels:
            self.assertLessEqual(
                len(label),
                MAX_NAV_LABEL_CHARACTERS,
                msg=f"The navigation label {label!r} is clipped on a 390-pixel screen.",
            )


class TabLabelTests(unittest.TestCase):
    def test_lab_tab_labels_fit_a_phone(self):
        app = AppTest.from_file(str(LAB_PAGE)).run(timeout=60)

        self.assertEqual(len(app.exception), 0)
        labels = [str(tab.label).strip() for tab in app.tabs]
        self.assertTrue(labels)
        self.assertLessEqual(
            sum(len(label) for label in labels),
            MAX_TAB_LABEL_CHARACTERS,
            msg=f"The tab labels {labels} overflow the tab bar at 390 pixels.",
        )


if __name__ == "__main__":
    unittest.main()
