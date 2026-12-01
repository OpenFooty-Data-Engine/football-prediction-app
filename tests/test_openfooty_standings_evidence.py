import unittest

from openfooty_standings_evidence import (
    OpenFootyStandingsEvidenceError,
    validate_openfooty_standings_evidence,
)


def stats(played=0, wins=0, draws=0, losses=0, gf=0, ga=0, cs=0):
    return {"played":played,"wins":wins,"draws":draws,"losses":losses,"goals_for":gf,"goals_against":ga,"goal_difference":gf-ga,"clean_sheets":cs}


def sample():
    return {
        "contract_version":"openfooty-standings-reconstruction-v1",
        "competition":"Test League","season":"2026/27",
        "as_of_utc":"2026-11-25T00:00:00Z","knowledge_cutoff_utc":"2026-11-25T00:00:00Z",
        "evidence_knowledge_mode":"AS_OF_KNOWN_EVIDENCE",
        "included_fixture_ids":["f1"],"excluded_fixtures":[],
        "rows":[
            {"team_id":"A","team_name":"Alpha","overall":stats(1,1,0,0,2,0,1),"home":stats(1,1,0,0,2,0,1),"away":stats(),"points_before_deductions":None,"points_after_explicit_deductions":None,"points":None,"deduction_status":"NOT_EVALUATED_RULES_UNVERIFIED","table_position":None,"ranking_status":"NOT_RANKED_OFFICIAL_TIE_BREAK_EVIDENCE_REQUIRED","opponent_strength":None,"opponent_strength_status":"NOT_COMPUTED"},
            {"team_id":"B","team_name":"Beta","overall":stats(1,0,0,1,0,2,0),"home":stats(),"away":stats(1,0,0,1,0,2,0),"points_before_deductions":None,"points_after_explicit_deductions":None,"points":None,"deduction_status":"NOT_EVALUATED_RULES_UNVERIFIED","table_position":None,"ranking_status":"NOT_RANKED_OFFICIAL_TIE_BREAK_EVIDENCE_REQUIRED","opponent_strength":None,"opponent_strength_status":"NOT_COMPUTED"}
        ],
        "points_system_status":"UNVERIFIED","points_system_evidence_ref":None,"points_system":None,
        "event_coverage_status":"UNKNOWN","result_coverage_status":"UNKNOWN","result_coverage_evidence_ref":None,
        "applied_events":[],"excluded_events":[],"table_ranking_status":"NOT_APPLIED_OFFICIAL_COMPETITION_RULE_REQUIRED",
        "opponent_strength_status":"NOT_COMPUTED_REQUIRES_COMPLETE_VALIDATED_TABLE",
        "standings_status":"RECONSTRUCTED_WITH_UNRESOLVED_EVIDENCE",
        "reconciliation_status":"INCOMPLETE_EVIDENCE_OR_EXCLUSIONS",
        "canonical_standings_eligible":False,"model_feature_eligible":False,
        "policy":"VALIDATED_FINAL_RESULTS_ONLY_EXPLICIT_ASOF_NO_IMPUTATION_NO_UNVERIFIED_RANKING"
    }


class OpenFootyStandingsEvidenceTests(unittest.TestCase):
    def test_accepts_valid_read_only_engine_contract(self):
        result=validate_openfooty_standings_evidence(sample())
        self.assertTrue(result["valid"])
        self.assertEqual(result["team_count"],2)
        self.assertEqual(result["fixture_count"],1)

    def test_rejects_home_away_sum_mismatch(self):
        value=sample()
        value["rows"][0]["home"]["clean_sheets"]=0
        with self.assertRaisesRegex(OpenFootyStandingsEvidenceError,"does not reconcile"):
            validate_openfooty_standings_evidence(value)

    def test_rejects_unverified_ranking_or_points_promotion(self):
        value=sample()
        value["rows"][0]["table_position"]=1
        with self.assertRaisesRegex(OpenFootyStandingsEvidenceError,"standings schema violation"):
            validate_openfooty_standings_evidence(value)
        value=sample()
        value["rows"][0]["points_before_deductions"]=3
        with self.assertRaisesRegex(OpenFootyStandingsEvidenceError,"without verified"):
            validate_openfooty_standings_evidence(value)

    def test_rejects_opponent_strength_when_opponent_points_are_unavailable(self):
        value=sample()
        value["opponent_strength_status"]="PARTIAL_INSUFFICIENT_OPPONENT_HISTORY"
        value["rows"][0]["opponent_strength"]={
            "method":"MEAN_OPPONENT_POINTS_PER_MATCH","opponent_match_count":1,
            "unique_opponent_count":1,"opponent_team_ids":["B"],
            "mean_opponent_points_per_match":0.0
        }
        value["rows"][0]["opponent_strength_status"]="MEAN_OPPONENT_POINTS_PER_MATCH"
        value["rows"][1]["opponent_strength_status"]="INSUFFICIENT_OPPONENT_HISTORY"
        with self.assertRaisesRegex(OpenFootyStandingsEvidenceError,"unavailable opponent points"):
            validate_openfooty_standings_evidence(value)

    def test_rejects_model_or_canonical_eligibility(self):
        value=sample()
        value["model_feature_eligible"]=True
        with self.assertRaisesRegex(OpenFootyStandingsEvidenceError,"not eligible"):
            validate_openfooty_standings_evidence(value)

    def test_rejects_points_not_reconciled_to_verified_rules(self):
        value=sample()
        value["points_system_status"]="OFFICIAL_RULE_VERIFIED"
        value["points_system_evidence_ref"]="official:rules:1"
        value["points_system"]={"win":3,"draw":1,"loss":0,"evidence_ref":"official:rules:1"}
        value["rows"][0]["points_before_deductions"]=4
        with self.assertRaisesRegex(OpenFootyStandingsEvidenceError,"do not reconcile"):
            validate_openfooty_standings_evidence(value)

    def test_rejects_knowledge_cutoff_mode_mismatch(self):
        value=sample()
        value["knowledge_cutoff_utc"]="2026-11-26T00:00:00Z"
        with self.assertRaisesRegex(OpenFootyStandingsEvidenceError,"mode contradicts"):
            validate_openfooty_standings_evidence(value)
