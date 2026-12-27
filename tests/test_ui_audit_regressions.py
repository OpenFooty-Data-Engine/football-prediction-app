"""Regression tests for the UI and usability audit (docs/UI_USABILITY_AUDIT_2026-12-15.md).

One class per audit item, so a failure names the defect it re-opened. The
catalogue used here is fabricated: no production row, credential or network call.
"""
from __future__ import annotations

import os
import re
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

import openfooty_neon_picker_ui as picker
import prediction_lab_data
import prediction_lab_view as view
import ui_shared

ROOT = Path(__file__).resolve().parents[1]
LAB_DATABASE_VARIABLES = (
    "OPENFOOTY_PREDICTION_DATABASE_URL",
    "OPENFOOTY_APP_READONLY_DATABASE_URL",
    "DATABASE_URL",
)
LAB = ROOT / "pages" / "2_Prediction_Lab.py"
DATA = ROOT / "pages" / "3_OpenFooty_Data.py"
HOME = ROOT / "app.py"
DASHBOARD = ROOT / "pages" / "0_Dashboard.py"
FIXTURES = ROOT / "pages" / "1_Upcoming_Fixtures.py"
HISTORY = ROOT / "pages" / "4_Prediction_History.py"
PERFORMANCE = ROOT / "pages" / "5_Model_Performance.py"
SYSTEM = ROOT / "pages" / "6_System_Information.py"
PAGES = (DASHBOARD, FIXTURES, LAB, DATA, HISTORY, PERFORMANCE, SYSTEM)
SECRET = "OPENFOOTY_APP_READONLY_DATABASE_URL"
PASSWORD = "sup3rs3cretvalue"
DATABASE = f"postgresql://openfooty_app_runtime:{PASSWORD}@db.example.com:5432/openfooty"

# Kick-offs are relative to "now" at import time so the shared 7-day window puts
# FUTURE inside it and LATER outside it, whatever day the suite runs on.
def _kickoff_utc(days: int) -> str:
    return (datetime.now(UTC) + timedelta(days=days)).isoformat(
        timespec="seconds"
    ).replace("+00:00", "Z")


FUTURE = {
    "fixture_id": "aaaa1111-0000-0000-0000-000000000001",
    "home_team": "Home FC",
    "away_team": "Away FC",
    "kickoff_utc": _kickoff_utc(3),
    "competition_name": "Example League",
    "season_name": "2030",
    "lifecycle_status": "scheduled",
    "core_input_status": "core_inputs_present",
    "team_statistic_count": 2,
    "player_statistic_count": 0,
    "home_tactical_profile_present": True,
    "away_tactical_profile_present": False,
}
PAST_SCHEDULED = {
    **FUTURE,
    "fixture_id": "bbbb2222-0000-0000-0000-000000000002",
    "home_team": "Past FC",
    "away_team": "Scheduled FC",
    "kickoff_utc": _kickoff_utc(-5),
    "core_input_status": "core_inputs_missing",
}
FUTURE_COMPLETED = {
    **FUTURE,
    "fixture_id": "cccc3333-0000-0000-0000-000000000003",
    "home_team": "Done FC",
    "away_team": "Later FC",
    "lifecycle_status": "completed",
}
LATER = {
    **FUTURE,
    "fixture_id": "ffff6666-0000-0000-0000-000000000006",
    "home_team": "After FC",
    "away_team": "Window FC",
    "kickoff_utc": _kickoff_utc(10),
}
NO_COMPETITION = {
    **FUTURE,
    "fixture_id": "dddd4444-0000-0000-0000-000000000004",
    "competition_name": None,
}
UNDATED = {
    **FUTURE,
    "fixture_id": "eeee5555-0000-0000-0000-000000000005",
    "kickoff_utc": None,
}


def _fixture_selectbox(app):
    return next(item for item in app.selectbox if item.label == "Fixture")


def _page_text(app) -> str:
    parts = []
    for collection in (app.error, app.warning, app.info, app.caption, app.markdown):
        parts.extend(str(item.value) for item in collection)
    return " ".join(parts)


class _FakeStreamlit:
    """Enough of the Streamlit surface to render one evidence panel."""

    def __init__(self):
        self.secrets = {}
        self.session_state = {}
        self.subheaders = []
        self.markdowns = []
        self.writes = []
        self.dataframes = []
        self.jsons = []
        self.info_messages = []
        self.tab_labels = []
        self._expander_depth = 0
        self.json_outside_expander = 0

    def expander(self, *args, **kwargs):
        return _ExpanderContext(self)

    def caption(self, value):
        pass

    def info(self, value):
        self.info_messages.append(str(value))

    def warning(self, value):
        pass

    def error(self, value):
        pass

    def subheader(self, value):
        self.subheaders.append(str(value))

    def write(self, value):
        self.writes.append(str(value))

    def markdown(self, value):
        self.markdowns.append(str(value))

    def dataframe(self, value, **kwargs):
        self.dataframes.append(value)

    def json(self, value):
        self.jsons.append(value)
        if self._expander_depth == 0:
            self.json_outside_expander += 1

    def tabs(self, labels):
        self.tab_labels.append(list(labels))
        return [_PlainContext(self) for _ in labels]


class _ExpanderContext:
    """A container that counts as an expander; a tab must not."""

    def __init__(self, st):
        self.st = st

    def __enter__(self):
        self.st._expander_depth += 1
        return self.st

    def __exit__(self, exc_type, exc, traceback):
        self.st._expander_depth -= 1
        return False


class _PlainContext:
    def __init__(self, st):
        self.st = st

    def __enter__(self):
        return self.st

    def __exit__(self, exc_type, exc, traceback):
        return False


class EvidenceTabBudgetTests(unittest.TestCase):
    """A1: the five evidence tabs must fit a 390-pixel phone."""

    LABEL_BUDGET = 42

    def test_the_evidence_tab_labels_fit_the_narrowest_container(self):
        st = _FakeStreamlit()
        picker.render_fixture_evidence(
            st, {"fixture": {"home_team": "Home", "away_team": "Away"}}
        )

        labels = st.tab_labels[0]
        self.assertEqual(len(labels), 5)
        self.assertLessEqual(
            sum(len(label) for label in labels),
            self.LABEL_BUDGET,
            labels,
        )

class RawCodeDisplayTests(unittest.TestCase):
    """A5: a stored code never reaches a reader, and the row keeps the fact."""

    def test_the_catalogue_table_humanises_stored_codes(self):
        rows = picker.fixture_display_rows([FUTURE, PAST_SCHEDULED])

        self.assertEqual(rows[0]["Core inputs"], "core inputs present")
        self.assertEqual(rows[1]["Core inputs"], "core inputs missing")
        self.assertEqual(rows[0]["Lifecycle"], "scheduled")
        for row in rows:
            for value in row.values():
                if isinstance(value, str):
                    self.assertNotIn("_", value, row)

    def test_the_data_rows_still_carry_the_stored_codes(self):
        # Filters and tests read the fact; only the rendered row is humanised.
        rows = picker.fixture_table_rows([FUTURE])

        self.assertEqual(rows[0]["Core inputs"], "core_inputs_present")
        self.assertFalse(rows[0]["Away profile"])

    def test_a_missing_status_is_named_instead_of_blank(self):
        rows = picker.fixture_display_rows([{**FUTURE, "core_input_status": None, "lifecycle_status": None}])

        self.assertEqual(rows[0]["Core inputs"], "unknown")
        self.assertEqual(rows[0]["Lifecycle"], "unknown")

    def test_booleans_render_as_words(self):
        rows = picker.fixture_display_rows([FUTURE])

        self.assertEqual(rows[0]["Home profile"], "Yes")
        self.assertEqual(rows[0]["Away profile"], "No")

    def test_the_readiness_filter_offers_readable_phrases(self):
        self.assertEqual(
            picker.readiness_options([FUTURE, PAST_SCHEDULED]),
            ["core inputs missing", "core inputs present"],
        )


class SharedBuilderTests(unittest.TestCase):
    """A9: the Data page uses the shared catalogue builders."""

    def test_the_data_page_does_not_rebuild_the_catalogue_table(self):
        source = DATA.read_text(encoding="utf-8")

        self.assertIn("fixture_display_rows", source)
        self.assertIn("fixture_label", source)
        self.assertNotIn('"Kickoff UTC": row.get', source)
        self.assertNotIn('"Home": row.get("home_team")', source)

    def test_the_data_page_does_not_hardcode_the_period_options(self):
        source = DATA.read_text(encoding="utf-8")

        self.assertIn("PERIODS", source)
        self.assertNotIn('["All fixtures", "Upcoming", "Completed"]', source)

    def test_the_data_page_warns_when_the_catalogue_is_capped(self):
        source = DATA.read_text(encoding="utf-8")

        self.assertIn("catalogue_is_truncated", source)
        self.assertIn("CATALOGUE_LIMIT", source)


class SectionHeadingTests(unittest.TestCase):
    """A18: sections are headings, not bold paragraphs."""

    def test_the_evidence_panel_uses_subheaders(self):
        st = _FakeStreamlit()
        picker.render_fixture_evidence(
            st, {"fixture": {"home_team": "Home", "away_team": "Away"}}
        )

        self.assertIn("Readiness preflight", st.subheaders)
        self.assertIn("Tactical assessments", st.subheaders)
        self.assertFalse([text for text in st.markdowns if text.startswith("**")])

    def test_the_performance_page_has_no_bold_paragraph_headings(self):
        # A18 follows the sections: the performance headings moved to Model
        # Performance when the Lab was narrowed to one fixture. Asserted on the
        # rendered page, which is stronger than grepping the source for a call.
        source = PERFORMANCE.read_text(encoding="utf-8")
        self.assertNotRegex(source, r'st\.write\("\*\*[^*]+\*\*"\)')

        ledger = {
            "records_total": 40,
            "evaluation_sample_assessment": {"verified_unique_fixtures": 40, "status": "ok"},
            "model": {"accuracy_pct": 50.0, "multiclass_brier": 0.6, "log_loss": 1.0},
            "model_metrics_by_competition": {"League": {"matches": 10}},
            "error_attribution": {"categories": [{"category": "draw", "count": 2}]},
            "top_outcome_calibration": {"bins": [{"bin": "0.5", "count": 3}]},
            "market_metrics": {"home": {"matches": 10, "accuracy_pct": 50.0}},
            "eligibility_audit": {"eligible": 10},
        }
        with mock.patch.dict(
            os.environ,
            {"OPENFOOTY_PREDICTION_DATABASE_URL": "postgresql://ro:pw@example/db"},
            clear=False,
        ), mock.patch(
            "prediction_lab_data.load_stage_records", return_value=[]
        ), mock.patch(
            "prediction_storage.ledger_store_state", return_value={"state": "present"}
        ), mock.patch(
            "prediction_lab_data.ledger_evaluation", return_value=ledger
        ):
            app = AppTest.from_file(str(PERFORMANCE)).run(timeout=60)

        self.assertEqual(len(app.exception), 0)
        headings = [str(item.value) for item in app.subheader]
        for heading in (
            "Probability mapping validation (recorded at fit time)",
            "By competition",
            "Error attribution",
            "Top-outcome calibration",
            "Market metrics",
            "Eligibility audit",
        ):
            self.assertIn(heading, headings)


class JsonPlacementTests(unittest.TestCase):
    """A19: a raw payload lives behind an expander."""

    def test_the_tactical_profile_is_not_dumped_inline(self):
        st = _FakeStreamlit()
        picker.render_fixture_evidence(
            st,
            {
                "fixture": {"home_team": "Home", "away_team": "Away"},
                "tactical_profiles": [
                    {"team_name": "Home", "profile": {"shape": "4-3-3"}}
                ],
            },
        )

        self.assertTrue(st.jsons)
        self.assertEqual(st.json_outside_expander, 0)


class LayoutConsistencyTests(unittest.TestCase):
    """A20: one container width across every page, including the startup guard."""

    def test_every_page_pins_the_same_layout(self):
        layouts = {}
        for page in (HOME, *PAGES):
            for line in page.read_text(encoding="utf-8").splitlines():
                if "set_page_config(" not in line or "Startup error" in line:
                    continue
                match = re.search(r'layout="(\w+)"', line)
                if match:
                    layouts[page.name] = match.group(1)
        self.assertEqual(
            layouts,
            {page.name: "wide" for page in (HOME, *PAGES)},
            "every page, including the startup guard, uses one container width",
        )


class RefreshControlTests(unittest.TestCase):
    """A21: one label and one behaviour for the refresh control."""

    def test_every_surface_uses_the_shared_refresh_control(self):
        for path in (HOME, LAB, DATA):
            source = path.read_text(encoding="utf-8")
            self.assertNotIn("Refresh Neon fixtures", source, path.name)

        self.assertIn("refresh_button(", Path(picker.__file__).read_text(encoding="utf-8"))
        self.assertIn("refresh_button(", LAB.read_text(encoding="utf-8"))
        self.assertIn("refresh_button(", DATA.read_text(encoding="utf-8"))

    def test_the_refresh_confirms_itself(self):
        state = {}
        st = _FakeButtonStreamlit(state)

        self.assertTrue(
            ui_shared.refresh_button(st, key="refresh", rerun=False)
        )
        ui_shared.show_refresh_feedback(st)

        self.assertEqual(st.toasts, ["Refreshed"])


class _FakeButtonStreamlit:
    def __init__(self, state):
        self.session_state = state
        self.toasts = []

    def button(self, label, **kwargs):
        return True

    def toast(self, value):
        self.toasts.append(value)


class KickoffTileTests(unittest.TestCase):
    """A17: the kick-off tile carries a time once the match has started."""

    def test_a_started_match_shows_the_instant(self):
        self.assertEqual(
            view.kickoff_summary("2026-12-01T12:00:00Z"),
            "2026-12-01 12:00 UTC",
        )

    def test_a_future_match_keeps_the_countdown(self):
        self.assertIn("days", view.kickoff_summary("2030-01-01T12:00:00Z"))

    def test_an_unknown_kickoff_is_named(self):
        self.assertEqual(view.kickoff_summary(None), "unknown")


class UploadBannerTests(unittest.TestCase):
    """A22: an upload failure never prints a credential."""

    def test_a_token_in_an_upload_failure_is_redacted(self):
        app = AppTest.from_file(str(DASHBOARD), default_timeout=60)
        app.session_state["github_runtime_log_upload_error"] = (
            "HTTP 401 token=sup3rs3cretvalue"
        )
        app.run()

        shown = " ".join(str(item.value) for item in app.warning)
        self.assertIn("upload failed", shown)
        self.assertNotIn("sup3rs3cretvalue", shown)
        self.assertIn("[REDACTED]", shown)


class HomeStatusMessageTests(unittest.TestCase):
    """A15: one message, with the setting name, when the URL is missing."""

    def test_the_landing_page_names_the_setting_once(self):
        app = AppTest.from_file(str(HOME), default_timeout=60).run()

        self.assertFalse(app.exception)
        status = [
            str(item.value)
            for item in list(app.warning) + list(app.info) + list(app.caption)
            if str(item.value).startswith("Data source:")
        ]
        self.assertEqual(len(status), 1, status)
        # The status line itself must carry the fix; a second, separately worded
        # message elsewhere on the page is what the audit found.
        self.assertIn(SECRET, status[0])
        self.assertIn("Streamlit Secrets", status[0])


class DeploymentStatusTests(unittest.TestCase):
    """A14: build and telemetry detail is not the first thing a visitor reads."""

    def test_the_build_caption_lives_in_a_deployment_expander(self):
        app = AppTest.from_file(str(HOME), default_timeout=60).run()

        labels = [str(item.label) for item in app.expander]
        self.assertIn("Deployment status", labels)
        self.assertTrue(
            any("Deployment build" in str(item.value) for item in app.caption)
        )


class PickerHeadingTests(unittest.TestCase):
    """A11: the browser is announced in words a visitor can use."""

    def test_the_picker_expander_is_not_operator_speak(self):
        # A11's open item was that the picker lived in an expander on the landing
        # page. It is now a page with a reader-facing title; the old label is gone
        # from every surface.
        with mock.patch(
            "openfooty_neon_reader.load_fixture_catalogue", return_value=[dict(FUTURE)]
        ), mock.patch(
            "openfooty_neon_reader.load_fixture_evidence", return_value={}
        ), mock.patch(
            "openfooty_neon_picker_ui.render_fixture_evidence"
        ):
            app = AppTest.from_file(str(FIXTURES), default_timeout=60)
            app.secrets[SECRET] = DATABASE
            app.run()

        body = " ".join(str(item.value) for item in app.markdown)
        self.assertIn("Upcoming fixtures", body, "the page states what it is")
        labels = [str(item.label) for item in app.expander]
        self.assertNotIn("OpenFooty Neon canonical data — read-only", labels)
        self.assertNotIn(
            "Fixture browser — read-only",
            labels,
            "the browser is a page now, not a panel with an operator label",
        )
        self.assertIn("Table view", labels)


class DataPageFilterTests(unittest.TestCase):
    """A3, A4, A8 and the search hint, rendered from one fabricated catalogue."""

    def _run(self, fixtures):
        with mock.patch(
            "openfooty_neon_reader.load_fixture_catalogue", return_value=list(fixtures)
        ), mock.patch(
            "openfooty_contract_drift.check_contract_drift",
            return_value={"status": "pass"},
        ), mock.patch(
            "openfooty_neon_reader.load_fixture_evidence",
            return_value={"fixture": fixtures[0]},
        ), mock.patch(
            "openfooty_neon_picker_ui.render_fixture_evidence"
        ):
            app = AppTest.from_file(str(DATA))
            app.secrets[SECRET] = DATABASE
            app.run(timeout=60)
        return app

    def test_the_period_tiles_add_up_to_the_total(self):
        app = self._run([FUTURE, PAST_SCHEDULED, FUTURE_COMPLETED, UNDATED])

        self.assertFalse(app.exception)
        tiles = {item.label: item.value for item in app.metric}
        self.assertEqual(tiles["Real fixtures"], "4")
        self.assertEqual(tiles["Kick-off next 7 days"], "2")
        self.assertEqual(tiles["Kick-off passed"], "1")
        self.assertEqual(
            int(tiles["Kick-off next 7 days"]) + int(tiles["Kick-off passed"]) + 1,
            int(tiles["Real fixtures"]),
            "the undated fixture is the only row outside both period tiles",
        )
        caption = " ".join(str(item.value) for item in app.caption)
        self.assertIn("completed lifecycle flag", caption)
        self.assertIn("no kick-off time", caption)

    def test_a_later_fixture_is_named_outside_both_period_tiles(self):
        app = self._run([FUTURE, LATER, PAST_SCHEDULED])

        self.assertFalse(app.exception)
        tiles = {item.label: item.value for item in app.metric}
        self.assertEqual(tiles["Kick-off next 7 days"], "1")
        self.assertEqual(tiles["Kick-off passed"], "1")
        caption = " ".join(str(item.value) for item in app.caption)
        self.assertIn("kick off more than 7 days", caption)

    def test_a_fixture_without_a_competition_adds_no_blank_option(self):
        app = self._run([FUTURE, NO_COMPETITION])

        competition = next(
            item for item in app.selectbox if item.label == "Competition"
        )
        self.assertEqual(competition.options, ["All competitions", "Example League"])
        self.assertNotIn("", competition.options)

    def test_the_status_filter_offers_phrases_not_codes(self):
        app = self._run([FUTURE, PAST_SCHEDULED])

        status = next(
            item for item in app.selectbox if item.label == "Core-input status"
        )
        self.assertEqual(
            status.options, ["All statuses", "core inputs missing", "core inputs present"]
        )

    def test_a_capped_catalogue_is_reported(self):
        app = self._run(
            [
                {**FUTURE, "fixture_id": f"fixture-{index:04d}"}
                for index in range(1000)
            ]
        )

        shown = " ".join(str(item.value) for item in app.info)
        self.assertIn("stopped at the 1000-fixture cap", shown)
        self.assertNotIn(
            "1000-fixture cap",
            " ".join(str(item.value) for item in app.warning),
            "a capped catalogue is a limitation to report, not a failure",
        )

    def test_the_fixture_list_says_it_is_searchable(self):
        app = self._run([FUTURE])

        captions = " ".join(str(item.value) for item in app.caption)
        self.assertIn("Type in the box to search the list.", captions)

    def test_the_filters_can_be_cleared(self):
        app = self._run([FUTURE])

        labels = [item.label for item in app.button]
        self.assertIn("Clear filters", labels)


class LabEmptyStateTests(unittest.TestCase):
    """A6, A7 and A12: one story about a Lab with no readable history."""

    def _run(self, *, records=None, error=None, database_url=False):
        environment = {
            key: value
            for key, value in os.environ.items()
            if key not in LAB_DATABASE_VARIABLES
        }
        patches = [mock.patch.dict(os.environ, environment, clear=True)]
        loader = (
            mock.patch("prediction_lab_data.load_stage_records", side_effect=error)
            if error
            else mock.patch("prediction_lab_data.load_stage_records", return_value=records or [])
        )
        patches.append(loader)
        patches.append(mock.patch("prediction_lab_data.ledger_evaluation", return_value={}))
        # The ledger-state read opens its own connection; a fabricated URL must
        # never reach the network, retries included.
        patches.append(
            mock.patch(
                "prediction_storage.ledger_store_state",
                return_value={"state": "absent"},
            )
        )
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

        app = AppTest.from_file(str(LAB))
        if database_url:
            app.secrets["OPENFOOTY_PREDICTION_DATABASE_URL"] = (
                "postgresql://lab:pw@example.com:5432/lab"
            )
        app.run(timeout=60)
        return app

    def test_no_tab_claims_an_empty_store_when_none_can_be_read(self):
        app = self._run(records=[])

        self.assertFalse(app.exception)
        shown = _page_text(app)
        self.assertNotIn("stored yet", shown)
        self.assertIn("No database is configured for the Prediction Lab", shown)
        self.assertNotIn("scripts/run_prediction_stage.py", shown)

    def test_a_readable_database_points_at_the_fixture_browser(self):
        app = self._run(records=[], database_url=True)

        shown = _page_text(app)
        self.assertIn("holds no forecast stages", shown)
        self.assertIn("Open the fixture browser", shown)

    def test_the_load_failure_names_the_source_that_failed(self):
        app = self._run(error=TypeError("boom"))

        errors = " ".join(str(item.value) for item in app.error)
        self.assertIn("could not be loaded", errors)
        self.assertNotIn("from PostgreSQL", errors)

    def test_a_configured_database_is_named_in_the_failure(self):
        app = self._run(
            error=TypeError("boom"),
            database_url=True,
        )

        errors = " ".join(str(item.value) for item in app.error)
        self.assertIn("OPENFOOTY_PREDICTION_DATABASE_URL (secrets)", errors)


class LabDeepLinkTests(unittest.TestCase):
    """A2: a fixture link selects the fixture it names."""

    FIRST = "11111111-aaaa-4bbb-8ccc-000000000001"
    SECOND = "22222222-aaaa-4bbb-8ccc-000000000002"

    def _records(self):
        base = {
            "stage": "early",
            "status": "ready",
            "kickoff_at_utc": "2030-01-01T12:00:00Z",
            "predicted_at_utc": "2026-12-01T00:00:00Z",
            "probabilities": {"home": 0.4, "draw": 0.3, "away": 0.3},
            "readiness": {},
        }
        return [
            {**base, "fixture_id": self.FIRST, "home_team": "Alpha", "away_team": "Beta"},
            {
                **base,
                "fixture_id": self.SECOND,
                "home_team": "Gamma",
                "away_team": "Delta",
                "kickoff_at_utc": "2030-03-01T12:00:00Z",
            },
        ]

    def test_a_link_wins_over_a_stale_selection(self):
        environment = {
            key: value
            for key, value in os.environ.items()
            if key not in LAB_DATABASE_VARIABLES
        }
        with mock.patch.dict(os.environ, environment, clear=True), mock.patch(
            "prediction_lab_data.load_stage_records", return_value=self._records()
        ), mock.patch(
            "prediction_lab_data.ledger_evaluation", return_value={}
        ), mock.patch(
            "prediction_storage.ledger_store_state", return_value={"state": "absent"}
        ):
            app = AppTest.from_file(str(LAB))
            app.query_params["fixture"] = self.SECOND
            app.run(timeout=60)
            self.assertEqual(_fixture_selectbox(app).value, self.SECOND)

            _fixture_selectbox(app).select(self.FIRST).run(timeout=60)
            self.assertEqual(_fixture_selectbox(app).value, self.FIRST)
            self.assertEqual(
                app.query_params["fixture"], self.FIRST, "the URL follows the choice"
            )

            app.query_params["fixture"] = self.SECOND
            app.run(timeout=60)

        self.assertFalse(app.exception)
        self.assertEqual(_fixture_selectbox(app).value, self.SECOND)
        self.assertEqual(
            app.query_params["fixture"], self.SECOND, "the link must not be rewritten"
        )


class ContractProbeFeedbackTests(unittest.TestCase):
    """A10: the contract probe shows progress while it runs."""

    def test_the_probe_runs_inside_a_spinner(self):
        source = SYSTEM.read_text(encoding="utf-8").splitlines()

        spinner = next(
            index for index, line in enumerate(source) if "Checking the Neon view contract" in line
        )
        probe = next(
            index for index, line in enumerate(source) if "check_contract_drift(database_url)" in line
        )
        self.assertLess(spinner, probe)
        self.assertLess(probe - spinner, 8, "the spinner must wrap the probe call")
        self.assertIn("with st.spinner(", source[spinner])


class DynamicStateDuplicationTests(unittest.TestCase):
    """B5: the optional snapshot is loaded and interpreted once."""

    def test_one_loader_serves_the_readiness_tab(self):
        source = LAB.read_text(encoding="utf-8")

        self.assertEqual(
            source.count("load_dynamic_state(dynamic_file)"),
            1,
            "the optional snapshot must be loaded once, not once per tab",
        )
        self.assertEqual(
            source.count("Dynamic state issues"),
            1,
            "one renderer for the snapshot's issues",
        )


if __name__ == "__main__":
    unittest.main()
