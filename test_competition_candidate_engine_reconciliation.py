import json
import unittest
from pathlib import Path

from competition_candidate_engine_reconciliation import (
    DEFAULT_OUTPUT_DIR,
    build_candidate_engine_reconciliation,
)

ROOT = Path(__file__).resolve().parent


def sample_crosswalk():
    return {
        "generated_at_utc": "2026-11-29T20:57:26Z",
        "provider_independent_catalogue": {
            "canonical_seed_review_candidates": [
                {
                    "competition_name": "Premier League",
                    "country": "England",
                    "provider_count": 2,
                    "providers": ["provider_a", "provider_b"],
                    "competition_type_evidence": {
                        "status": "single_provider_type_evidence",
                        "values": [{"provider": "provider_a", "value": "LEAGUE"}],
                    },
                    "season_evidence": {
                        "status": "cross_provider_start_year_overlap",
                        "shared_start_years": [2026],
                        "season_records": [
                            {"provider": "provider_a", "provider_season_id": "a:2026",
                             "season_name": "2026/27", "start_years": [2026]},
                            {"provider": "provider_b", "provider_season_id": "b:2026",
                             "season_name": "2026", "start_years": [2026]},
                        ],
                    },
                    "sources": [
                        {"provider": "provider_a", "provider_competition_id": "a",
                         "competition_name": "Premier League", "country": "England",
                         "competition_type": "LEAGUE", "observation_count": 20,
                         "seasons": [{"provider_season_id": "a:2026", "season_name": "2026/27"}]},
                        {"provider": "provider_b", "provider_competition_id": "b",
                         "competition_name": "Premier League", "country": "England",
                         "competition_type": None, "observation_count": 20,
                         "seasons": [{"provider_season_id": "b:2026", "season_name": "2026"}]},
                    ],
                },
                {
                    "competition_name": "2. Bundesliga",
                    "country": "Germany",
                    "provider_count": 2,
                    "providers": ["provider_a", "provider_b"],
                    "competition_type_evidence": {"status": "unknown_not_supplied", "values": []},
                    "season_evidence": {"status": "cross_provider_start_year_overlap",
                                        "shared_start_years": [2026], "season_records": []},
                    "sources": [],
                },
            ],
        },
    }


def sample_engine_catalogue():
    return {
        "generated_at_utc": "2026-12-01T09:02:05Z",
        "catalogue_version": "openfooty-official-competition-season-scope-v1",
        "competitions": [
            {
                "competition_id": "eng-pl",
                "season_id": "eng-pl:2026-27",
                "official_title": "Premier League 2026/27 clubs",
                "official_authority": "Premier League",
                "season": "2026/27",
            },
            {
                "competition_id": "de-bundesliga",
                "season_id": "de-bundesliga:2026-27",
                "official_title": "Bundesliga clubs 2026/27",
                "official_authority": "DFL / Bundesliga",
                "season": "2026/27",
            },
        ],
    }


class CandidateEngineReconciliationTests(unittest.TestCase):
    def test_title_overlap_is_a_review_hint_not_a_canonical_join(self):
        report = build_candidate_engine_reconciliation(
            sample_crosswalk(), sample_engine_catalogue(),
            generated_at_utc="2026-12-01T09:10:00Z",
        )
        premier = next(row for row in report["candidates"]
                       if row["candidate_competition_name"] == "Premier League")
        self.assertEqual(
            premier["engine_title_overlap_status"],
            "ONE_EXACT_TITLE_LABEL_OVERLAP_MANUAL_REVIEW_ONLY",
        )
        self.assertEqual(premier["engine_title_overlaps"][0]["engine_competition_id"], "eng-pl")
        self.assertIsNone(premier["canonical_engine_competition_id"])
        self.assertIsNone(premier["canonical_engine_season_id"])
        self.assertFalse(premier["canonical_join_approved"])
        self.assertFalse(premier["automatic_approval"])
        self.assertFalse(premier["provider_links_created"])

    def test_similar_division_name_does_not_match_top_division_title(self):
        report = build_candidate_engine_reconciliation(sample_crosswalk(), sample_engine_catalogue())
        second_division = next(row for row in report["candidates"]
                               if row["candidate_competition_name"] == "2. Bundesliga")
        self.assertEqual(second_division["engine_title_overlap_status"], "NO_EXACT_TITLE_LABEL_OVERLAP")
        self.assertEqual(second_division["engine_title_overlaps"], [])

    def test_provider_ids_and_season_labels_remain_provider_scoped(self):
        report = build_candidate_engine_reconciliation(sample_crosswalk(), sample_engine_catalogue())
        premier = next(row for row in report["candidates"]
                       if row["candidate_competition_name"] == "Premier League")
        self.assertEqual(
            [row["provider_competition_id"] for row in premier["provider_evidence"]],
            ["a", "b"],
        )
        self.assertEqual(
            [row["seasons"][0]["provider_season_id"] for row in premier["provider_evidence"]],
            ["a:2026", "b:2026"],
        )
        self.assertEqual(premier["provider_independence_status"], "NOT_ASSESSED")
        self.assertEqual(
            premier["season_alignment_status"],
            "START_YEAR_OVERLAP_ONLY_NOT_EXACT_SEASON_IDENTITY",
        )
        self.assertEqual(
            premier["country_alignment_status"],
            "NOT_COMPARABLE_ENGINE_CATALOGUE_HAS_AUTHORITY_NOT_COUNTRY",
        )

    def test_actual_retained_twelve_candidates_remain_unapproved(self):
        crosswalk = json.loads(
            (ROOT / "reports" / "free_fixture_crosswalk_audit" / "latest.json").read_text(encoding="utf-8")
        )
        catalogue = json.loads(
            (ROOT / "config" / "engine_competition_season_scope_catalogue_2026-12-01.json").read_text(encoding="utf-8")
        )
        report = build_candidate_engine_reconciliation(crosswalk, catalogue)
        self.assertEqual(report["summary"]["candidate_count"], 12)
        self.assertEqual(report["summary"]["candidates_with_exact_title_label_overlap"], 6)
        self.assertEqual(report["summary"]["approved_canonical_joins"], 0)
        self.assertEqual(report["summary"]["provider_independence_assessed"], 0)
        self.assertTrue(all(not row["canonical_join_approved"] for row in report["candidates"]))
        self.assertTrue(all(row["review_status"] == "MANUAL_REVIEW_REQUIRED" for row in report["candidates"]))

    def test_report_output_is_separate_and_read_only(self):
        self.assertEqual(DEFAULT_OUTPUT_DIR, "reports/competition_candidate_reconciliation")
        report = build_candidate_engine_reconciliation(sample_crosswalk(), sample_engine_catalogue())
        self.assertTrue(report["policy"]["exact_title_overlap_is_not_identity_proof"])
        self.assertTrue(report["policy"]["shared_start_year_is_not_exact_season_identity"])
        self.assertFalse(report["policy"]["canonical_or_provider_writes"])
        self.assertEqual(report["summary"]["automatic_approvals"], 0)

    def test_fail_closed_identity_review_gate_for_stale_evidence(self):
        crosswalk = json.loads(
            (ROOT / "reports" / "free_fixture_crosswalk_audit" / "latest.json").read_text(encoding="utf-8")
        )
        catalogue = json.loads(
            (ROOT / "config" / "engine_competition_season_scope_catalogue_2026-12-01.json").read_text(encoding="utf-8")
        )
        report = build_candidate_engine_reconciliation(crosswalk, catalogue)
        self.assertEqual(report["summary"]["candidate_count"], 12)
        self.assertEqual(report["summary"]["approved_canonical_joins"], 0)
        self.assertEqual(report["summary"]["automatic_approvals"], 0)
        self.assertEqual(report["summary"]["provider_independence_assessed"], 0)
        self.assertTrue(all(not row["canonical_join_approved"] for row in report["candidates"]))
        self.assertTrue(all(row["review_status"] == "MANUAL_REVIEW_REQUIRED" for row in report["candidates"]))


if __name__ == "__main__":
    unittest.main()
