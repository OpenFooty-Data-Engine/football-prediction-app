"""Rendered-path tests for the live OpenFooty picker.

The picker is the only UI that runs in production. These tests inject a fake
client so the configured path renders without Streamlit secrets or a live
engine workflow.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

from tests.test_openfooty_v2_compatibility import REQUEST_ID, payload as v2_payload

ROOT = Path(__file__).resolve().parents[1]
CATALOGUE_EXAMPLE = ROOT / "contracts" / "examples" / "fixture-selection-catalogue.v2.example.json"

SCRIPT = '''
import streamlit as st

from openfooty_picker_ui import render_openfooty_picker

CATALOGUE = __CATALOGUE__
DATA_RESULT = __DATA_RESULT__
MODE = __MODE__


class FakeClient:
    def __init__(self, token, max_wait_seconds=180):
        self.token = token
        self.max_wait_seconds = max_wait_seconds

    def search_fixtures(self, request_id, search_term, window_days):
        if MODE == "search_error":
            raise RuntimeError("engine unavailable")
        return {
            "catalogue_response": {"fixtures": CATALOGUE.get("fixtures", [])},
            "selection_catalogue_v2": CATALOGUE,
        }

    def search_unmatched_candidates(self, **kwargs):
        return {
            "report": {
                "summary": {"total_unmatched": 0},
                "pagination": {"returned_count": 0, "total_count": 0, "complete": True},
                "candidates": [],
            }
        }

    def request_fixture_data(self, request):
        if MODE == "inspect_error":
            raise RuntimeError("artifact missing")
        return DATA_RESULT

    def close(self):
        pass


def factory(token, max_wait_seconds=180):
    return FakeClient(token, max_wait_seconds)


render_openfooty_picker(st, token="test-token", client_factory=factory)
'''

UNCONFIGURED_SCRIPT = '''
import streamlit as st

from openfooty_picker_ui import render_openfooty_picker

render_openfooty_picker(st)
'''


def blocked_catalogue() -> dict:
    return json.loads(CATALOGUE_EXAMPLE.read_text(encoding="utf-8"))


def ready_catalogue() -> dict:
    catalogue = blocked_catalogue()
    row = catalogue["fixtures"][0]
    row.update(
        {
            "selection_ready": True,
            "blockers": [],
            "canonical_identity": {
                "fixture_id": "20000000-0000-4000-8000-000000000001",
                "home_team_id": "10000000-0000-4000-8000-000000000001",
                "away_team_id": "10000000-0000-4000-8000-000000000002",
                "status": "evidence_reviewed",
            },
            "kickoff": {"kickoff_at_utc": "2026-12-01T20:00:00Z", "evidence_status": "exact"},
            "lifecycle": {
                "source_reported_status": "scheduled",
                "confirmed_status": "scheduled",
                "confirmation_status": "confirmed",
            },
            "freshness": {"status": "fresh", "age_hours": 0.5, "limit_hours": 24},
            "schedule_evidence": {
                "source_publisher": "Competition organiser",
                "source_url": "https://official.example/fixture",
                "retrieved_at_utc": "2026-11-30T18:00:00Z",
                "payload_sha256": "c" * 64,
                "retained_artifact_ref": "artifact:official-schedule:1",
                "freshness_status": "fresh",
                "age_hours": 0.5,
                "limit_hours": 24,
                "evidence_refs": ["official:fixture-page"],
                "reviewer_id": "reviewer-1",
                "reviewed_at_utc": "2026-11-30T18:30:00Z",
                "kickoff_date": "2026-12-01",
                "kickoff_time_local": "20:00",
                "kickoff_timezone": "Europe/London",
                "kickoff_at_utc": "2026-12-01T20:00:00Z",
                "kickoff_evidence_status": "exact",
            },
        }
    )
    catalogue["response_status"] = "CATALOGUE_AVAILABLE"
    catalogue["diagnostics"].update(
        {"matched_count": 1, "returned_count": 1, "selection_ready_count": 1, "blocked_count": 0}
    )
    return catalogue


def data_result() -> dict:
    return {"data_response": v2_payload(), "preflight_response": {"request_id": REQUEST_ID}}


def run_picker(catalogue: dict, mode: str = "ok") -> AppTest:
    script = (
        SCRIPT.replace("__CATALOGUE__", repr(catalogue))
        .replace("__DATA_RESULT__", repr(data_result()))
        .replace("__MODE__", repr(mode))
    )
    return AppTest.from_string(script, default_timeout=20).run()


def labels(elements) -> list[str]:
    return [str(item.label) for item in elements]


class OpenFootyPickerUiTests(unittest.TestCase):
    def test_unconfigured_token_explains_the_requirement_and_hides_controls(self):
        app = AppTest.from_string(UNCONFIGURED_SCRIPT, default_timeout=20).run()

        self.assertFalse(app.exception)
        self.assertTrue(any("OPENFOOTY_GITHUB_TOKEN" in str(item.value) for item in app.info))
        self.assertEqual(len(app.text_input), 0)

    def test_configured_picker_renders_search_controls(self):
        app = run_picker(blocked_catalogue())

        self.assertFalse(app.exception)
        self.assertIn("Search by home or away team", labels(app.text_input))
        self.assertIn("Forecast stage", labels(app.selectbox))

    def test_blocked_catalogue_explains_that_nothing_is_selectable(self):
        app = run_picker(blocked_catalogue())
        app.button(key="openfooty_catalogue_search_button").click().run()

        self.assertFalse(app.exception)
        self.assertTrue(
            any("No fixture currently passes the v2 selection gate" in str(item.value)
                for item in app.warning)
        )
        self.assertNotIn("Select a reviewed OpenFooty fixture", labels(app.selectbox))

    def test_refresh_renders_a_ready_fixture_and_its_evidence(self):
        app = run_picker(ready_catalogue())
        app.button(key="openfooty_catalogue_search_button").click().run()

        self.assertFalse(app.exception)
        self.assertIn("Select a reviewed OpenFooty fixture", labels(app.selectbox))
        self.assertGreaterEqual(len(app.dataframe), 1)

        app.button(key="openfooty_catalogue_inspect_button").click().run()

        self.assertFalse(app.exception)
        subheaders = [str(item.value) for item in app.subheader]
        self.assertIn("Selected fixture evidence", subheaders)
        self.assertIn("Prediction action gate", subheaders)
        self.assertTrue(
            any("Standard prediction remains disabled" in str(item.value) for item in app.warning)
        )

    def test_catalogue_search_failure_renders_an_error_state(self):
        app = run_picker(blocked_catalogue(), mode="search_error")
        app.button(key="openfooty_catalogue_search_button").click().run()

        self.assertFalse(app.exception)
        self.assertTrue(
            any("catalogue search failed" in str(item.value) for item in app.error)
        )

    def test_fixture_inspection_failure_renders_an_error_state(self):
        app = run_picker(ready_catalogue(), mode="inspect_error")
        app.button(key="openfooty_catalogue_search_button").click().run()
        app.button(key="openfooty_catalogue_inspect_button").click().run()

        self.assertFalse(app.exception)
        self.assertTrue(
            any("fixture inspection failed" in str(item.value) for item in app.error)
        )


if __name__ == "__main__":
    unittest.main()
