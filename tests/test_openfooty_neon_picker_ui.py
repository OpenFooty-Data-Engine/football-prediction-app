"""Offline tests for the Neon-first picker's display logic."""
from __future__ import annotations

import os
import unittest
from unittest import mock

import pandas as pd

import openfooty_neon_picker_ui as picker


class _Secrets(dict):
    pass


class _State(dict):
    pass


class _FakeStreamlit:
    def __init__(self, *, secrets=None, button=True):
        self.secrets = _Secrets(secrets or {})
        self.session_state = _State()
        self.info_messages = []
        self.errors = []
        self.json_payloads = []
        self.captions = []
        self.warnings = []
        self._button = button

    def expander(self, *args, **kwargs):
        return _Context()

    def caption(self, value):
        self.captions.append(str(value))

    def info(self, value):
        self.info_messages.append(str(value))

    def error(self, value):
        self.errors.append(str(value))

    def warning(self, value):
        self.warnings.append(str(value))

    def json(self, value):
        self.json_payloads.append(value)

    def button(self, *args, **kwargs):
        return self._button


class _Context:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False


class _RenderSt(_FakeStreamlit):
    """Enough of the Streamlit surface to render one evidence panel."""

    def __init__(self):
        super().__init__()
        self.subheaders = []
        self.writes = []
        self.markdowns = []
        self.dataframes = []
        self.jsons = []
        self.tab_labels = []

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

    def tabs(self, labels):
        self.tab_labels.append(list(labels))
        return [_Context() for _ in labels]


class SharedEvidenceRendererTests(unittest.TestCase):
    """The picker and pages/3 must render one fixture the same way."""

    def test_it_renders_every_tab_and_the_readiness_preflight(self):
        st = _RenderSt()
        detail = {
            "fixture": {
                "home_team": "Arsenal",
                "away_team": "Chelsea",
                "core_input_status": "core_inputs_present",
                "schedule_evidence_id": "4b680f14-0d95-4905-b789-d7db5be3c8b0",
            },
            "results": [{"home_score": 2, "away_score": 1}],
            "team_statistics": [{"team_name": "Arsenal", "metric_name": "shots"}],
            "player_statistics": [{"player_name": "Saka"}],
            "availability": [{"player_name": "Saka"}],
            "tactical_profiles": [{"team_name": "Arsenal", "profile": {"shape": "4-3-3"}}],
            "tactical_assessments": [{"team_name": "Arsenal", "dimension_key": "press"}],
        }

        picker.render_fixture_evidence(st, detail)

        self.assertEqual(
            st.tab_labels[0],
            ["Result", "Team", "Player", "Availability", "Tactics"],
        )
        self.assertIn("Arsenal vs Chelsea", st.subheaders)
        # A heading, not a bold paragraph: assistive technology can navigate it.
        self.assertIn("Readiness preflight", st.subheaders)
        self.assertNotIn("**Readiness preflight**", st.markdowns)
        self.assertEqual(
            st.dataframes[0].loc[st.dataframes[0]["Measure"] == "Schedule evidence ID", "Value"].iloc[0],
            "4b680f14-0d95-4905-b789-d7db5be3c8b0",
        )
        self.assertEqual(str(st.dataframes[0]["Value"].dtype), "string")
        self.assertTrue(
            all(
                isinstance(value, str) or pd.isna(value)
                for value in st.dataframes[0]["Value"].tolist()
            )
        )
        self.assertTrue(any("Core inputs are present" in message for message in st.info_messages))
        self.assertGreaterEqual(len(st.dataframes), 6)
        self.assertTrue(st.jsons)

    def test_it_survives_a_partial_payload(self):
        st = _RenderSt()

        picker.render_fixture_evidence(st, {"fixture": {}})

        self.assertTrue(any("No accepted result" in message for message in st.info_messages))
        self.assertTrue(
            any("mandatory inputs are not present" in message for message in st.warnings)
        )


class NeonPickerTests(unittest.TestCase):
    def test_an_injected_environment_variable_wins_over_secrets(self):
        # A container host supplies configuration as environment variables,
        # which st.secrets never sees.
        with mock.patch.dict(
            os.environ, {picker.DATABASE_SECRET: "postgresql://injected"}
        ):
            st = _FakeStreamlit(secrets={picker.DATABASE_SECRET: "postgresql://secret"})
            self.assertEqual(picker.configured_database_url(st), "postgresql://injected")

    def test_configured_url_is_read_from_secrets(self):
        st = _FakeStreamlit(secrets={picker.DATABASE_SECRET: " postgresql://reader "})
        self.assertEqual(picker.configured_database_url(st), "postgresql://reader")

    def test_missing_url_renders_configuration_message(self):
        st = _FakeStreamlit(button=False)
        picker.render_openfooty_neon_picker(st, explain_missing_url=True)
        self.assertTrue(any(picker.DATABASE_SECRET in value for value in st.info_messages))

    def test_the_picker_stays_silent_about_a_missing_url_by_default(self):
        # The homepage owns that message in its single "Data source:" status line;
        # two messages for one condition is how a reader loses track of what to fix.
        st = _FakeStreamlit(button=False)
        picker.render_openfooty_neon_picker(st)
        self.assertEqual(st.info_messages, [])

    def test_visible_fixtures_filters_by_competition_team_and_completed(self):
        rows = [
            {"competition_name": "Premier League", "home_team": "Arsenal",
             "away_team": "Chelsea", "lifecycle_status": "completed"},
            {"competition_name": "La Liga", "home_team": "Real Madrid",
             "away_team": "Barcelona", "lifecycle_status": "scheduled"},
        ]
        self.assertEqual(
            picker.visible_fixtures(rows, competition="La Liga"), [rows[1]]
        )
        self.assertEqual(picker.visible_fixtures(rows, team="arsenal"), [rows[0]])
        self.assertEqual(
            picker.visible_fixtures(rows, period="Completed"), [rows[0]]
        )

    def test_fixture_table_rows_preserve_readiness_fields(self):
        rows = picker.fixture_table_rows([{
            "home_team": "Arsenal", "away_team": "Chelsea",
            "kickoff_utc": "2026-12-20T16:30:00Z", "competition_name": "Premier League",
            "season_name": "2026/27",
            "lifecycle_status": "scheduled", "core_input_status": "core_inputs_present",
            "team_statistic_count": 12, "player_statistic_count": 30,
            "home_tactical_profile_present": True, "away_tactical_profile_present": False,
        }])
        self.assertEqual(rows[0]["Home"], "Arsenal")
        self.assertEqual(rows[0]["Season"], "2026/27")
        self.assertEqual(rows[0]["Core inputs"], "core_inputs_present")
        self.assertTrue(rows[0]["Home profile"])
        self.assertFalse(rows[0]["Away profile"])

        readable = picker.fixture_display_rows([{
            "home_team": "Arsenal", "away_team": "Chelsea",
            "kickoff_utc": "2026-12-20T16:30:00Z", "competition_name": "Premier League",
            "season_name": "2026/27",
            "lifecycle_status": "scheduled", "core_input_status": "core_inputs_present",
            "team_statistic_count": 12, "player_statistic_count": 30,
            "home_tactical_profile_present": True, "away_tactical_profile_present": False,
        }])
        self.assertEqual(readable[0]["Core inputs"], "core inputs present")
        self.assertEqual(readable[0]["Home profile"], "Yes")
        self.assertEqual(readable[0]["Away profile"], "No")

    def test_read_errors_show_safe_diagnostics(self):
        error = picker.OpenFootyNeonReadError(
            "The Neon read-only query failed.",
            diagnostics={"stage": "query execution", "sqlstate": "42501", "host": "db.example"},
        )
        st = _FakeStreamlit()
        picker.render_read_error(st, error)
        self.assertIn("Neon read-only query failed", st.errors[0])
        self.assertEqual(st.json_payloads[0]["sqlstate"], "42501")
        self.assertNotIn("postgresql://", str(st.json_payloads[0]))

    def test_the_row_cap_is_reported_as_truncation(self):
        rows = [{"fixture_id": str(index)} for index in range(picker.CATALOGUE_LIMIT)]

        self.assertTrue(picker.catalogue_is_truncated(rows))
        self.assertFalse(picker.catalogue_is_truncated(rows[:-1]))
        self.assertFalse(picker.catalogue_is_truncated([]))

    def test_fixture_label_includes_identity_and_kickoff(self):
        label = picker.fixture_label({
            "fixture_id": "12345678-abcd", "home_team": "Arsenal",
            "away_team": "Chelsea", "kickoff_utc": "2026-12-20T16:30:00Z",
        })
        self.assertIn("Arsenal vs Chelsea", label)
        self.assertIn("12345678", label)

    def test_partial_evidence_is_named_even_when_the_status_says_present(self):
        fixture = {
            "core_input_status": "core_inputs_present",
            "team_statistic_count": 8,
            "player_statistic_count": 0,
            "home_last10_result_matches": 10,
            "away_last10_result_matches": 10,
        }
        self.assertEqual(picker.evidence_caveats(fixture), ["no player-statistic rows"])

    def test_complete_evidence_produces_no_caveat(self):
        fixture = {
            "team_statistic_count": 8,
            "player_statistic_count": 44,
            "home_last10_result_matches": 10,
            "away_last10_result_matches": 10,
        }
        self.assertEqual(picker.evidence_caveats(fixture), [])

    def test_absent_counters_are_caveats_not_zero_evidence(self):
        caveats = picker.evidence_caveats({})
        self.assertIn("no team-statistic rows", caveats)
        self.assertIn("no player-statistic rows", caveats)
        self.assertIn("no prior results for the home side", caveats)

    def test_status_codes_are_shown_as_words(self):
        self.assertEqual(picker._status_label("core_inputs_present"), "core inputs present")
        self.assertEqual(picker._status_label("confirmed"), "confirmed")

    def test_a_missing_status_is_named_rather_than_blank(self):
        for value in (None, "", "   "):
            self.assertEqual(picker._status_label(value), "unknown", msg=repr(value))


class NumericColumnTests(unittest.TestCase):
    """Evidence values arrive as Decimal and must survive the Arrow conversion."""

    def test_decimal_and_missing_values_become_one_float_column(self):
        from decimal import Decimal

        column = picker.numeric_column([Decimal("1.25"), None, Decimal("3")])

        self.assertEqual(str(column.dtype), "Float64")
        self.assertEqual(column.isna().tolist(), [False, True, False])
        self.assertEqual([float(value) for value in column.dropna()], [1.25, 3.0])

    def test_the_column_converts_to_arrow(self):
        import pyarrow as pa
        from decimal import Decimal

        frame = pd.DataFrame(
            {
                "Metric": ["possession", "shots", "corners"],
                "Value": picker.numeric_column([Decimal("55.5"), None, Decimal("7")]),
            }
        )

        table = pa.Table.from_pandas(frame, preserve_index=False)

        self.assertEqual(table.num_rows, 3)
        self.assertEqual(str(table.schema.field("Value").type), "double")

    def test_a_mixed_text_column_stays_text_instead_of_failing(self):
        column = picker.numeric_column([1.5, "n/a", None])

        self.assertEqual(list(column), ["1.5", "n/a", None])

    def test_booleans_are_labelled_rather_than_rendered_as_one_and_zero(self):
        self.assertEqual(list(picker.numeric_column([True, False])), ["True", "False"])

    def test_an_empty_column_is_still_numeric(self):
        self.assertEqual(str(picker.numeric_column([]).dtype), "Float64")

    def test_the_statistics_tables_normalise_the_value_column(self):
        from pathlib import Path as _Path

        source = _Path(picker.__file__).read_text(encoding="utf-8")

        self.assertEqual(source.count('frame["Value"] = numeric_column('), 2)


if __name__ == "__main__":
    unittest.main()
