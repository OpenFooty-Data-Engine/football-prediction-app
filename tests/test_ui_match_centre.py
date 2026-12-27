"""Every Match Centre section must be able to say why it is empty."""
from __future__ import annotations

import json
import unittest

import ui_data_state as states
import ui_match_centre as centre

DETAIL = {
    "fixture": {
        "fixture_id": "f1",
        "home_team": "Arsenal",
        "away_team": "Chelsea",
        "home_team_id": "1",
        "away_team_id": "2",
        "competition_name": "Premier League",
        "kickoff_utc": "2026-01-01T15:00:00Z",
    },
    "results": [
        {"fixture_id": "f1", "home_score": 2, "away_score": 1, "result_basis": "verified",
         "source_url": "https://example.org/r", "evidence_id": "e1",
         "observed_at": "2026-01-01T17:00:00Z"},
    ],
    "team_statistics": [
        {"team_id": "1", "statistic_key": "shots", "statistic_name": "Shots",
         "statistic_value": 14, "source_url": "https://example.org/s1",
         "observed_at": "2026-01-01T17:00:00Z"},
        {"team_id": "2", "statistic_key": "shots", "statistic_name": "Shots",
         "statistic_value": 7, "source_url": "https://example.org/s2",
         "observed_at": "2026-01-01T17:00:00Z"},
    ],
    "player_statistics": [],
    "availability": [
        {"team_id": "1", "player_name": "A Player", "status": "out",
         "observed_at": "2026-01-01T10:00:00Z"},
    ],
    "tactical_profiles": [
        {"team_id": "1", "team_name": "Arsenal", "profile_version": "v2",
         "profile": json.dumps({"formation": "4-3-3", "positions": [
             {"x": 0.5, "y": 0.9, "label": "GK"}, {"x": 0.2, "y": 0.6, "label": "LB"}]}),
         "confidence": 0.8, "observed_at": "2026-01-01T09:00:00Z"},
        {"team_id": "2", "team_name": "Chelsea", "profile_version": "v1",
         "profile": {"formation": "3-5-2", "positions": [{"x": 0.5, "y": 0.5, "label": "CM"}]},
         "confidence": 0.6, "observed_at": "2026-01-01T09:00:00Z"},
    ],
    "tactical_assessments": [
        {"team_id": "1", "dimension_key": "press", "dimension_name": "Pressing",
         "assessment_value": "high", "confidence": 0.7, "assessor": "engine",
         "method_version": "1.0"},
    ],
}


class ScorelineTests(unittest.TestCase):
    def test_a_verified_scoreline_is_shown_with_its_source(self):
        line = centre.scoreline(DETAIL)
        self.assertEqual((line["home"], line["away"]), (2, 1))
        self.assertEqual(line["state"], states.AVAILABLE)
        self.assertEqual(line["source_url"], "https://example.org/r")

    def test_no_result_row_is_missing_not_zero_zero(self):
        line = centre.scoreline({"results": []})
        self.assertEqual(line["state"], states.MISSING)
        self.assertIsNone(line["home"])
        self.assertIn("No result row", line["reason"])

    def test_disagreeing_rows_conflict_and_no_score_is_shown(self):
        detail = {"results": [
            {"fixture_id": "f1", "home_score": 2, "away_score": 1},
            {"fixture_id": "f1", "home_score": 2, "away_score": 2},
        ]}
        line = centre.scoreline(detail)
        self.assertEqual(line["state"], states.CONFLICTING)
        self.assertIsNone(line["home"])

    def test_a_row_without_goals_is_missing(self):
        line = centre.scoreline({"results": [{"fixture_id": "f1", "home_score": None}]})
        self.assertEqual(line["state"], states.MISSING)


class SectionStateTests(unittest.TestCase):
    def test_every_section_has_a_state_a_label_and_a_reason(self):
        section_states = centre.section_states(
            DETAIL, verified_home=3, verified_away=2, meetings=1, stages=2,
            prediction_state=states.AVAILABLE,
        )
        self.assertEqual(len(section_states), len(centre.SECTIONS))
        for key, _label in centre.SECTIONS:
            self.assertIn(section_states[key]["state"], states.STATES)
            self.assertTrue(section_states[key]["reason"])
            self.assertEqual(section_states[key]["label"], centre.SECTION_LABELS[key])

    def test_statistics_without_rows_are_missing(self):
        section_states = centre.section_states({"fixture": DETAIL["fixture"]})
        self.assertEqual(section_states["statistics"]["state"], states.MISSING)
        self.assertEqual(section_states["availability"]["state"], states.MISSING)

    def test_form_needs_both_teams_to_be_complete(self):
        one = centre.section_states(DETAIL, verified_home=3)
        both = centre.section_states(DETAIL, verified_home=3, verified_away=2)
        self.assertEqual(one["form"]["state"], states.PARTIAL)
        self.assertEqual(both["form"]["state"], states.AVAILABLE)
        self.assertIn("Only one team", one["form"]["reason"])

    def test_head_to_head_names_the_count(self):
        section_states = centre.section_states(DETAIL, meetings=2)
        self.assertIn("2 verified meetings", section_states["head_to_head"]["reason"])

    def test_a_missing_prediction_says_so(self):
        section_states = centre.section_states(DETAIL)
        self.assertEqual(section_states["prediction"]["state"], states.MISSING)
        self.assertIn("No stored forecast", section_states["prediction"]["reason"])

    def test_the_overall_state_reports_the_most_serious_section(self):
        section_states = centre.section_states(DETAIL, prediction_state=states.CONFLICTING)
        self.assertEqual(centre.overall_state(section_states), states.CONFLICTING)


class FormationTests(unittest.TestCase):
    def test_a_profile_with_positions_yields_a_formation(self):
        drawn = centre.formation(DETAIL["tactical_profiles"][0]["profile"])
        self.assertEqual(drawn["formation"], "4-3-3")
        self.assertEqual(len(drawn["positions"]), 2)

    def test_a_dict_profile_is_accepted(self):
        self.assertEqual(centre.formation({"formation": "3-5-2", "positions": [{"x": 0.5, "y": 0.5}]})["formation"], "3-5-2")

    def test_a_formation_without_positions_is_not_drawn(self):
        self.assertIsNone(centre.formation({"formation": "4-4-2", "positions": []}))

    def test_out_of_pitch_positions_are_rejected(self):
        self.assertIsNone(centre.formation({"formation": "4-4-2", "positions": [{"x": 2, "y": 0.5}]}))

    def test_junk_is_rejected(self):
        for value in (None, "", "not json", {"formation": ""}, {"formation": "4-4-2"}):
            self.assertIsNone(centre.formation(value), value)

    def test_positions_are_capped_at_eleven(self):
        drawn = centre.formation(
            {"formation": "4-4-2", "positions": [{"x": 0.5, "y": 0.5}] * 20}
        )
        self.assertEqual(len(drawn["positions"]), centre.MAX_POSITIONS)


class TacticalSummaryTests(unittest.TestCase):
    def test_both_teams_are_summarised_with_their_newest_profile(self):
        summary = centre.tactical_summary(DETAIL)
        self.assertEqual(summary["home"]["formation"]["formation"], "4-3-3")
        self.assertEqual(summary["home"]["confidence"], 0.8)
        self.assertEqual(summary["away"]["profile_version"], "v1")
        self.assertEqual(summary["assessments"][0]["dimension"], "Pressing")

    def test_a_team_without_a_profile_is_missing(self):
        summary = centre.tactical_summary({"fixture": DETAIL["fixture"]})
        self.assertFalse(summary["home"]["present"])
        self.assertEqual(summary["home"]["state"], states.MISSING)


class EvidenceAndConflictTests(unittest.TestCase):
    def test_evidence_lines_carry_provenance_and_freshness(self):
        lines = centre.evidence_rows(DETAIL)
        self.assertEqual(len(lines), 7)
        self.assertTrue(all(line["freshness"] in states.STATES for line in lines))
        self.assertTrue(any(line["source_url"] == "https://example.org/r" for line in lines))

    def test_no_evidence_is_an_empty_list(self):
        self.assertEqual(centre.evidence_rows({}), [])

    def test_disagreeing_scorelines_are_reported(self):
        detail = {"results": [
            {"fixture_id": "f1", "home_score": 1, "away_score": 0},
            {"fixture_id": "f1", "home_score": 2, "away_score": 0},
        ]}
        self.assertTrue(centre.conflicts(detail))

    def test_two_profile_versions_are_reported(self):
        detail = {"tactical_profiles": [
            {"team_id": "1", "team_name": "Arsenal", "profile_version": "v1"},
            {"team_id": "1", "team_name": "Arsenal", "profile_version": "v2"},
        ]}
        notes = centre.conflicts(detail)
        self.assertEqual(len(notes), 1)
        self.assertIn("Arsenal", notes[0])


class StatisticsTests(unittest.TestCase):
    def test_home_and_away_values_are_paired_by_key(self):
        pairs = centre.statistics_pairs(DETAIL)
        self.assertEqual(len(pairs), 1)
        self.assertEqual((pairs[0]["home"], pairs[0]["away"]), (14, 7))

    def test_a_one_sided_statistic_marks_the_other_side_unknown(self):
        detail = {"fixture": DETAIL["fixture"], "team_statistics": [
            {"team_id": "1", "statistic_key": "shots", "statistic_name": "Shots", "statistic_value": 9},
        ]}
        pair = centre.statistics_pairs(detail)[0]
        self.assertTrue(pair["away_unknown"])
        self.assertIsNone(pair["away"])

    def test_availability_rows_name_their_side(self):
        rows = centre.availability_rows(DETAIL)
        self.assertEqual(rows[0]["side"], "home")
