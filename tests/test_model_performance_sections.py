"""Unit tests for the read-only Model Performance 'Lifecycle & coverage' render plan.

The section logic lives in ``prediction_ml_insights.build_model_performance_sections``
as a pure function so it is testable without Streamlit. These tests cover the
empty / populated / missing-optional-field cases, the defensive field mappings,
the no-database-writes guarantee and the no-crash-when-unavailable contract.

An AppTest integration test (``ModelPerformanceAppTest``) exercises the real page
over Streamlit; it is skipped when Streamlit is not installed (e.g. offline dev).
"""
from __future__ import annotations

import importlib.util
import unittest

from prediction_ml_insights import build_model_performance_sections


def _record(
    fixture_id="fx-1",
    stage="final",
    model_version="openfooty-weighted-model-scoring-v1",
    predicted="2026-11-09T10:00:00Z",
    kickoff="2026-11-10T15:00:00Z",
    readiness="READY",
    probabilities=None,
    include_probabilities=True,
):
    record = {
        "fixture_id": fixture_id,
        "stage": stage,
        "predicted_at_utc": predicted,
        "kickoff_at_utc": kickoff,
        "model_version": model_version,
        "evidence_ids": ["evidence-1"],
        "readiness": readiness,
    }
    if include_probabilities:
        record["probabilities"] = probabilities or {
            "home": 0.6,
            "draw": 0.25,
            "away": 0.15,
        }
    return record


class BuildModelPerformanceSectionsTests(unittest.TestCase):
    def test_empty_records_plan_not_present_and_never_crashes(self):
        plan = build_model_performance_sections([])
        self.assertIs(plan["present"], False)
        self.assertEqual(plan["record_count"], 0)
        self.assertEqual(plan["lifecycle"]["stages_audited"], 0)
        self.assertEqual(plan["lifecycle"]["finding_counts"], {})
        self.assertIs(plan["input_coverage"]["show"], False)
        self.assertEqual(plan["boundaries"]["rows_written"], False)

    def test_populated_records_plan_reports_counts_and_version_rows(self):
        records = [
            _record("fx-1", stage="early", predicted="2026-11-01T10:00:00Z"),
            _record("fx-1", stage="updated", predicted="2026-11-05T10:00:00Z"),
            _record("fx-1", stage="final", predicted="2026-11-09T10:00:00Z"),
            _record("fx-2", stage="final", model_version="openfooty-challenger-a-v1"),
        ]
        plan = build_model_performance_sections(records)
        self.assertIs(plan["present"], True)
        self.assertEqual(plan["lifecycle"]["stages_audited"], 4)
        self.assertEqual(plan["lifecycle"]["fixtures_with_stages"], 2)
        self.assertEqual(plan["lifecycle"]["fixtures_missing_final_stage"], 0)
        self.assertEqual(plan["lifecycle"]["version_rows"], [
            {"Model version": "openfooty-challenger-a-v1", "Stages": 1},
            {"Model version": "openfooty-weighted-model-scoring-v1", "Stages": 3},
        ])
        self.assertIs(plan["input_coverage"]["show"], True)
        self.assertEqual(plan["input_coverage"]["fixtures_assessed"], 4)
        self.assertEqual(plan["boundaries"]["rows_written"], False)

    def test_forecast_at_or_after_kickoff_is_rendered_as_finding(self):
        records = [_record("fx-1", predicted="2026-11-10T16:00:00Z")]
        plan = build_model_performance_sections(records)
        self.assertIs(plan["lifecycle"]["has_findings"], True)
        self.assertEqual(
            plan["lifecycle"]["finding_counts"]["forecast_at_or_after_kickoff"], 1
        )
        self.assertIn("forecast_at_or_after_kickoff", plan["lifecycle"]["finding_text"])

    def test_missing_optional_fields_are_tolerated(self):
        records = [
            {
                "fixture_id": "fx-1",
                "stage": "final",
                # model_version, kickoff, probabilities, evidence_ids all absent
            }
        ]
        plan = build_model_performance_sections(records)
        self.assertIs(plan["present"], True)
        # The lifecycle default buckets the unknown version; nothing raises.
        self.assertEqual(
            plan["lifecycle"]["model_version_counts"], {"unknown": 1}
        )
        self.assertEqual(plan["input_coverage"]["classification_counts"], {"UNKNOWN": 1})
        self.assertEqual(plan["input_coverage"]["blocked_fraction"], 0.0)
        self.assertEqual(plan["boundaries"]["rows_written"], False)

    def test_kickoff_field_name_is_mapped_defensively(self):
        records = [
            {
                "fixture_id": "fx-1",
                "stage": "final",
                "model_version": "m1",
                "kickoff_utc": "2026-11-10T15:00:00Z",  # legacy alias, not kickoff_at_utc
                "probabilities": {"home": 0.9, "draw": 0.05, "away": 0.05},
                "predicted_outcome": "home",
                "actual_outcome": "home",
                "readiness": "READY",
            }
        ]
        plan = build_model_performance_sections(records)
        self.assertIs(plan["present"], True)
        self.assertEqual(plan["lifecycle"]["stages_audited"], 1)

    def test_prediction_probabilities_alias_is_mapped_defensively(self):
        records = [
            {
                "fixture_id": "fx-1",
                "stage": "final",
                "model_version": "m1",
                "kickoff_at_utc": "2026-11-10T15:00:00Z",
                "prediction_probabilities": {  # legacy alias, not probabilities
                    "home": 0.8,
                    "draw": 0.1,
                    "away": 0.1,
                },
                "predicted_outcome": "home",
                "actual_outcome": "home",
                "readiness": "READY",
            }
        ]
        plan = build_model_performance_sections(records)
        self.assertIs(plan["present"], True)
        self.assertEqual(plan["lifecycle"]["stages_audited"], 1)

    def test_records_without_classification_still_render_coverage(self):
        records = [
            {
                "fixture_id": "fx-1",
                "stage": "final",
                "model_version": "m1",
                "kickoff_at_utc": "2026-11-10T15:00:00Z",
                # no readiness / classification / missing_inputs
            }
        ]
        plan = build_model_performance_sections(records)
        self.assertIs(plan["input_coverage"]["show"], True)
        self.assertEqual(plan["input_coverage"]["missing_input_rows"], [])
        self.assertIs(plan["input_coverage"]["alerted"], False)

    def test_plan_always_declares_no_database_writes(self):
        plan = build_model_performance_sections([])
        self.assertIn("rows_written", plan["boundaries"])
        self.assertFalse(plan["boundaries"]["rows_written"])
        self.assertFalse(plan["boundaries"]["model_weights_changed"])
        self.assertFalse(plan["boundaries"]["calibration_parameters_changed"])


if importlib.util.find_spec("streamlit") is not None:
    from pathlib import Path
    from unittest import mock

    from streamlit.testing.v1 import AppTest

    PERFORMANCE_PAGE = Path(__file__).parents[1] / "views" / "5_Model_Performance.py"

    class ModelPerformanceAppTest(unittest.TestCase):
        def _run_with_records(self, records):
            with mock.patch(
                "prediction_lab_data.load_stage_records", return_value=records
            ):
                return AppTest.from_file(str(PERFORMANCE_PAGE)).run(timeout=60)

        def test_empty_records_render_without_exception(self):
            app = self._run_with_records([])
            self.assertEqual(len(app.exception), 0)

        def test_populated_records_render_lifecycle_section_without_exception(self):
            records = [
                {
                    "fixture_id": "fx-1",
                    "stage": "final",
                    "predicted_at_utc": "2026-11-09T10:00:00Z",
                    "kickoff_at_utc": "2026-11-10T15:00:00Z",
                    "model_version": "openfooty-weighted-model-scoring-v1",
                    "evidence_ids": ["evidence-1"],
                }
            ]
            app = self._run_with_records(records)
            self.assertEqual(len(app.exception), 0)
            labels = [str(item.label) for item in app.metric]
            self.assertIn("Stage records audited", labels)
            self.assertIn("Fixtures with stages", labels)
            self.assertIn("Fixtures missing a final stage", labels)


if __name__ == "__main__":
    unittest.main()