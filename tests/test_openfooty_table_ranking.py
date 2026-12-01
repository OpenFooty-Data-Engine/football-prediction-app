import unittest

from openfooty_table_ranking import OpenFootyTableRankingError, validate_openfooty_table_ranking


def base():
    return {
        "contract_version":"openfooty-table-ranking-v1","competition":"Bundesliga","season":"2026/27",
        "as_of_utc":"2026-11-25T00:00:00Z","ranking_status":"RANKED","blocked_reasons":[],
        "rows":[
            {"team_id":"A","points":3,"table_position":1,"position_range_start":1,"position_range_end":1,"tie_break_status":"ORDERED_BY_DFL_DIRECT_COMPARISON_CRITERIA","criteria_applied":["points","head_to_head_away_goals"]},
            {"team_id":"B","points":3,"table_position":2,"position_range_start":2,"position_range_end":2,"tie_break_status":"ORDERED_BY_DFL_DIRECT_COMPARISON_CRITERIA","criteria_applied":["points","head_to_head_away_goals"]}
        ],
        "rule_evidence_ref":"official:dfl:2026/27","rule_id":"DFL_2026_27","classification_stage":"ongoing_season",
        "canonical_standings_eligible":False,"model_feature_eligible":False
    }


class OpenFootyTableRankingTests(unittest.TestCase):
    def test_accepts_rule_evidenced_ranking(self):
        result=validate_openfooty_table_ranking(base())
        self.assertTrue(result["valid"])
        self.assertEqual(result["team_count"],2)

    def test_rejects_unresolved_position_claimed_as_ranked(self):
        value=base()
        value["rows"][0]["table_position"]=None
        value["rows"][0]["position_range_end"]=2
        value["ranking_status"]="RANKED_WITH_UNRESOLVED_TIES"
        with self.assertRaisesRegex(OpenFootyTableRankingError,"null position lacks"):
            validate_openfooty_table_ranking(value)

    def test_accepts_explicit_unresolved_position_range(self):
        value=base()
        value["ranking_status"]="RANKED_WITH_UNRESOLVED_TIES"
        for row in value["rows"]:
            row["table_position"]=None
            row["position_range_start"]=1
            row["position_range_end"]=2
            row["tie_break_status"]="UNRESOLVED_REQUIRED_TIE_BREAK_EVIDENCE_MISSING"
        result=validate_openfooty_table_ranking(value)
        self.assertEqual(result["ranking_status"],"RANKED_WITH_UNRESOLVED_TIES")

    def test_rejects_model_feature_promotion(self):
        value=base()
        value["model_feature_eligible"]=True
        with self.assertRaisesRegex(OpenFootyTableRankingError,"ranking schema violation"):
            validate_openfooty_table_ranking(value)

    def test_accepts_blocked_rule_evidence_state(self):
        value=base()
        value.update({"ranking_status":"BLOCKED_RULE_EVIDENCE_OR_INPUT","blocked_reasons":["official_rule_evidence_missing"],"rows":[],"rule_evidence_ref":None,"rule_id":None,"classification_stage":None})
        result=validate_openfooty_table_ranking(value)
        self.assertEqual(result["team_count"],0)
