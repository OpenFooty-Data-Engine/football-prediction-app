"""Phone-first layout: nothing on a 390-pixel screen may be clipped or cut off.

The measurements behind these assertions come from a headless browser at
390x844 against the deployed app: the homepage navigation label rendered 409
pixels of text inside a 318-pixel box, a six-row ``st.table`` rendered 529
pixels wide inside a 358-pixel one, so its last two columns could not be reached
at all, and the five tab labels rendered 375 pixels wide inside 358. A static
table cannot scroll; a dataframe can.
"""
from __future__ import annotations

import copy
import json
import re
import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

import prediction_evidence_consumer as consumer
from prediction_evidence_consumer import consume_prediction_evidence_package

ROOT = Path(__file__).resolve().parents[1]
LAB_PAGE = ROOT / "views" / "2_Prediction_Lab.py"
DATA_PAGE = ROOT / "views" / "3_OpenFooty_Data.py"
PAGES = tuple(sorted((ROOT / "views").glob("*.py")))
PACKAGE = ROOT / "tests" / "fixtures" / "prediction_evidence_package_v1.json"

# st.page_link renders its label at roughly 7.6 pixels per character, so a label
# longer than this overflows the 318-pixel navigation container.
MAX_NAV_LABEL_CHARACTERS = 40
# The five tab labels share one row that overflowed by 17 pixels at 390 pixels.
# The labels measured 47 characters then and 42 after the rename.
MAX_TAB_LABEL_CHARACTERS = 45


def _stored_record(*, approved: bool = False) -> dict:
    """The stored stage record the layout tests render.

    The fixture fails closed until Engine approves the V1 model-input contract, so
    a blocked record carries no component scores. ``approved`` supplies the
    readiness block the engine will emit after approval and reseals the package,
    which is the state in which the Lab fills every grid.
    """
    package = json.loads(PACKAGE.read_text(encoding="utf-8"))
    if approved:
        package = copy.deepcopy(package)
        package["readiness"] = {**package.get("readiness", {}), "status": "FULL"}
        package["response_v2"]["prediction_action_ready"] = True
        package["response_v2"]["model_readiness"] = {
            "status": "approved",
            "approved_evidence_ref": "engine-approval://v1-input-contract",
            "blockers": [],
        }
        body = {key: value for key, value in package.items() if key != "package_sha256"}
        package["package_sha256"] = consumer._canonical_sha256(body)
    return consume_prediction_evidence_package(
        package, stage="early", predicted_at_utc="2026-12-01T00:00:00Z"
    )


def _lab_with_a_stored_stage(*, approved: bool = False) -> AppTest:
    with mock.patch(
        "prediction_lab_data.load_stage_records",
        return_value=[_stored_record(approved=approved)],
    ), mock.patch("prediction_lab_data.ledger_evaluation", return_value={}):
        return AppTest.from_file(str(LAB_PAGE)).run(timeout=120)


class DenseGridTests(unittest.TestCase):
    def test_no_page_renders_a_static_table(self):
        for page in PAGES:
            self.assertNotIn(
                "st.table(",
                page.read_text(encoding="utf-8"),
                msg=f"{page.name} still renders a static table that clips on a phone.",
            )

    def test_the_lab_grids_scroll_inside_the_viewport(self):
        app = _lab_with_a_stored_stage(approved=True)

        self.assertEqual(len(app.exception), 0)
        self.assertEqual(
            len(app.table),
            0,
            msg="The Prediction Lab renders a static HTML table again.",
        )
        # Component scores, probability changes, chain health and provenance.
        self.assertGreaterEqual(len(app.dataframe), 4)

    def test_a_blocked_forecast_keeps_its_grids_and_names_the_blocker(self):
        # The fixture really is blocked until Engine approves the V1 input
        # contract. That record carries no component scores, so a grid legitimately
        # disappears; it must say why rather than vanish.
        app = _lab_with_a_stored_stage()

        self.assertEqual(len(app.exception), 0)
        self.assertEqual(len(app.table), 0)
        self.assertGreaterEqual(len(app.dataframe), 3)
        self.assertTrue(
            any(
                "MODEL_INPUT_CONTRACT_NOT_APPROVED" in str(error.value)
                for error in app.error
            ),
            msg="A blocked forecast must name the blocker on the page.",
        )


class NavigationTests(unittest.TestCase):
    def test_navigation_labels_fit_a_phone(self):
        # The sidebar labels are declared once, in navigation_registry, and app.py
        # builds the navigation from it. Each label has to fit the 318-pixel
        # sidebar container at 390 pixels.
        import navigation_registry

        titles = [page.title for page in navigation_registry.PAGES]
        self.assertGreaterEqual(len(titles), 7, titles)
        for label in titles:
            self.assertLessEqual(
                len(label),
                MAX_NAV_LABEL_CHARACTERS,
                msg=f"The navigation label {label!r} is clipped on a 390-pixel screen.",
            )
        source = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("from navigation_registry import PAGES", source)
        self.assertIn("st.navigation(navigation(), expanded=True).run()", source)

    def test_the_dashboard_reaches_every_destination(self):
        dashboard = (ROOT / "views" / "0_Dashboard.py").read_text(encoding="utf-8")
        for path in (
            "/Upcoming_Fixtures",
            "/Prediction_Lab",
            "/OpenFooty_Data",
            "/Prediction_History",
            "/Model_Performance",
            "/System_Information",
        ):
            self.assertIn(path, dashboard, f"the dashboard does not reach {path}")


class TabLabelTests(unittest.TestCase):
    def test_lab_tab_labels_fit_a_phone(self):
        # The labels are one constant so the budget is checkable without a store
        # to render: an empty Lab stops before its tabs, and the measurement must
        # not depend on data being present.
        import ui_predictions

        labels = list(ui_predictions.LAB_TABS)

        self.assertEqual(len(labels), 3, labels)
        self.assertLessEqual(
            sum(len(label) for label in labels),
            MAX_TAB_LABEL_CHARACTERS,
            msg=f"The tab labels {labels} overflow the tab bar at 390 pixels.",
        )
        self.assertIn(
            "st.tabs(list(LAB_TABS))",
            (ROOT / "views" / "2_Prediction_Lab.py").read_text(encoding="utf-8"),
            "the page must render the labels that were measured",
        )


if __name__ == "__main__":
    unittest.main()
