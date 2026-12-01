import unittest

from openfooty_official_standings_comparison import (
    OpenFootyOfficialStandingsComparisonError,
    validate_official_standings_comparison,
)


def base():
    return {
        "contract_version":"openfooty-official-standings-comparison-v1",
        "competition":"Test League","season":"2026/27","as_of_utc":"2026-11-25T00:00:00Z",
        "comparison_status":"EXACT_MATCH","blocked_reasons":[],
        "field_comparisons":[{"team_id":"A","field":"points","official_value":3,"reconstructed_value":3,"status":"EXACT"}],
        "unresolved_conflicts":[],"official_positions":[{"team_id":"A","official_position":1,"status":"NOT_COMPARED_OFFICIAL_TIE_BREAK_RULE_NOT_ADJUDICATED"}],
        "official_row_count":1,"reconstructed_row_count":1,"canonical_standings_eligible":False,
        "model_feature_eligible":False,"position_status":"NOT_COMPARED_OFFICIAL_TIE_BREAK_RULE_NOT_ADJUDICATED"
    }


class OpenFootyOfficialStandingsComparisonTests(unittest.TestCase):
    def test_accepts_exact_read_only_comparison(self):
        result=validate_official_standings_comparison(base())
        self.assertTrue(result["valid"])
        self.assertEqual(result["comparison_status"],"EXACT_MATCH")

    def test_rejects_exact_status_with_mismatch(self):
        value=base()
        value["field_comparisons"][0]["status"]="VALUE_MISMATCH"
        with self.assertRaisesRegex(OpenFootyOfficialStandingsComparisonError,"exact match status"):
            validate_official_standings_comparison(value)

    def test_rejects_blocked_status_without_reasons(self):
        value=base()
        value["comparison_status"]="BLOCKED_OFFICIAL_SNAPSHOT_EVIDENCE"
        value["field_comparisons"]=[]
        with self.assertRaisesRegex(OpenFootyOfficialStandingsComparisonError,"blocked comparison"):
            validate_official_standings_comparison(value)

    def test_rejects_use_of_official_position_as_rank(self):
        value=base()
        value["official_positions"][0]["status"]="VERIFIED_RANK"
        with self.assertRaisesRegex(OpenFootyOfficialStandingsComparisonError,"official positions"):
            validate_official_standings_comparison(value)

    def test_rejects_canonical_promotion(self):
        value=base()
        value["canonical_standings_eligible"]=True
        with self.assertRaisesRegex(OpenFootyOfficialStandingsComparisonError,"comparison schema violation"):
            validate_official_standings_comparison(value)
