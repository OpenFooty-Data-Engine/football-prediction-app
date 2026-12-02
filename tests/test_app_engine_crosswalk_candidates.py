import json
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
CANDIDATE_PATH = ROOT / "config" / "app_engine_competition_season_crosswalk_candidates.v1.json"
APPROVED_PATH = ROOT / "config" / "app_engine_competition_season_crosswalk.v1.json"


class AppEngineCrosswalkCandidateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.candidates = json.loads(CANDIDATE_PATH.read_text(encoding="utf-8"))
        cls.approved = json.loads(APPROVED_PATH.read_text(encoding="utf-8"))

    def test_three_competition_and_three_current_season_candidates(self):
        self.assertEqual(len(self.candidates["competition_candidates"]), 3)
        self.assertEqual(len(self.candidates["season_candidates"]), 3)
        self.assertEqual(self.candidates["summary"]["approved_competition_mappings"], 0)
        self.assertEqual(self.candidates["summary"]["approved_season_mappings"], 0)

    def test_candidate_ids_are_exact_and_unapproved(self):
        expected = {
            ("sportmonks:8", "eng-pl"),
            ("sportmonks:564", "es-laliga"),
            ("sportmonks:384", "it-serie-a"),
        }
        actual = {
            (row["app_repository_competition_id"], row["engine_canonical_competition_id"])
            for row in self.candidates["competition_candidates"]
        }
        self.assertEqual(actual, expected)
        for row in self.candidates["competition_candidates"] + self.candidates["season_candidates"]:
            self.assertEqual(row["candidate_status"], "candidate")
            self.assertEqual(row["approval_status"], "NOT_APPROVED")
            self.assertEqual(row["reviewer_ids"], [])
            self.assertIsNone(row["reviewed_at_utc"])

    def test_candidates_reference_exact_engine_scope_catalogue_rows(self):
        reference = self.candidates["engine_scope_catalogue_reference"]
        self.assertEqual(reference["path"], "diagnostics/competition_season_scope_catalogue_2026-12-01.json")
        self.assertRegex(reference["git_blob_sha1"], r"^[0-9a-f]{40}$")
        self.assertEqual(reference["competition_season_rows"], 8)
        self.assertEqual(reference["prediction_ready_rows"], 0)
        rows = {row["competition_id"]: row for row in reference["relevant_rows"]}
        self.assertEqual(rows["eng-pl"]["season_id"], "eng-pl:2026-27")
        self.assertEqual(rows["es-laliga"]["season_id"], "es-laliga:2026-27")
        self.assertEqual(rows["it-serie-a"]["season_id"], "it-serie-a:2026-27")
        self.assertTrue(all(
            row["app_join_status"] == "NOT_JOINABLE_NO_APPROVED_APP_TO_ENGINE_COMPETITION_SEASON_CROSSWALK"
            and row["prediction_ready"] is False
            for row in rows.values()
        ))

    def test_legacy_audit_rows_are_not_two_person_approval(self):
        for row in self.candidates["competition_candidates"]:
            self.assertEqual(row["legacy_audit_reviewer_identity_status"], "NOT_RECORDED")
        self.assertEqual(self.candidates["summary"]["legacy_approval_audit_rows"], 3)
        self.assertEqual(self.candidates["summary"]["two_person_reviews_completed"], 0)

    def test_unmapped_la_liga_2_and_previous_seasons_remain_blocked(self):
        statuses = {row["status"] for row in self.candidates["unmapped_scopes"]}
        self.assertEqual(statuses, {"NO_ENGINE_COMPETITION_SCOPE", "NO_ENGINE_SEASON_SCOPE"})
        self.assertEqual(self.candidates["summary"]["unmapped_competitions"], 1)
        self.assertEqual(self.candidates["summary"]["unmapped_seasons"], 3)

    def test_approved_crosswalk_config_is_unchanged_and_empty(self):
        mappings = self.approved.get("mappings", [])
        self.assertEqual(mappings, [])
        self.assertEqual(self.candidates["side_effects"]["crosswalk_approvals"], 0)
        self.assertEqual(self.candidates["side_effects"]["database_writes"], 0)
        self.assertEqual(self.candidates["side_effects"]["provider_requests"], 0)


if __name__ == "__main__":
    unittest.main()
