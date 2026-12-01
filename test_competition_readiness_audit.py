import unittest
from datetime import datetime, timezone

from competition_readiness_audit import (\n    DEFAULT_OUTPUT_DIR,\n    build_candidate_readiness_records,\n    build_readiness_audit,\n)

NOW = datetime(2026, 11, 17, 12, tzinfo=timezone.utc)


class CompetitionReadinessAuditTests(unittest.TestCase):
    def test_review_candidate_is_not_auto_approved(self):
        source = {
            "generated_at_utc": "2026-11-16T22:34:12Z",
            "provider_independent_catalogue": {
                "canonical_seed_review_candidates": [{
                    "competition_name": "Premier League",
                    "country": "England",
                    "providers": ["provider-a", "provider-b"],
                    "competition_type_evidence": {"status": "single_provider_type_evidence"},
                    "season_evidence": {
                        "status": "cross_provider_start_year_overlap",
                        "season_records": [
                            {"season_name": "2026/2027"},
                            {"season_name": "2026/2027"},
                        ],
                    },
                    "sources": [
                        {"provider": "provider-a", "competition_type": "league"},
                        {"provider": "provider-b"},
                    ],
                }],
            },
        }
        records = build_candidate_readiness_records(source)
        self.assertEqual(len(records), 1)
        self.assertFalse(records[0]["competition"]["identity_verified"])
        self.assertFalse(records[0]["season"]["identity_verified"])
        self.assertIsNone(records[0]["season"]["id"])
        self.assertFalse(records[0]["fixture"]["upcoming_valid"])


    def test_provider_native_ids_and_season_evidence_are_preserved_without_approval(self):
        source = {
            "generated_at_utc": "2026-11-16T22:34:12Z",
            "provider_independent_catalogue": {
                "canonical_seed_review_candidates": [{
                    "competition_name": "Championship",
                    "country": "England",
                    "providers": ["bzzoiro", "football_data_org", "openfootball"],
                    "provider_count": 3,
                    "identity_candidate_key": None,
                    "identity_candidate_key_status": "blocked_without_corroborated_competition_type",
                    "review_requirement": "Verify exact competition and season identity before linking.",
                    "competition_type_evidence": {
                        "status": "single_provider_type_evidence",
                        "values": [{"provider": "football_data_org", "value": "LEAGUE"}],
                    },
                    "season_evidence": {
                        "status": "cross_provider_start_year_overlap",
                        "shared_start_years": [2026],
                        "season_records": [
                            {"provider": "bzzoiro", "provider_season_id": "12::1111",
                             "season_name": "Championship 26/27", "start_years": [2026]},
                            {"provider": "football_data_org", "provider_season_id": "2016::2509",
                             "season_name": "2026-08-14", "start_years": [2026]},
                            {"provider": "openfootball", "provider_season_id": "en.2::2026-27",
                             "season_name": "2026-27", "start_years": [2026]},
                        ],
                    },
                    "sources": [
                        {"provider": "bzzoiro", "provider_competition_id": "12",
                         "competition_name": "Championship", "country": "England",
                         "competition_type": None, "observation_count": 39,
                         "seasons": [{"provider_season_id": "12::1111",
                                      "season_name": "Championship 26/27", "start_years": [2026]}]},
                        {"provider": "football_data_org", "provider_competition_id": "2016",
                         "competition_name": "Championship", "country": "England",
                         "competition_type": "LEAGUE", "observation_count": 72,
                         "seasons": [{"provider_season_id": "2016::2509",
                                      "season_name": "2026-08-14", "start_years": [2026]}]},
                        {"provider": "openfootball", "provider_competition_id": "en.2",
                         "competition_name": "Championship", "country": "England",
                         "competition_type": None, "observation_count": 1656,
                         "seasons": [{"provider_season_id": "en.2::2026-27",
                                      "season_name": "2026-27", "start_years": [2026]}]},
                    ],
                }],
            },
        }
        record = build_candidate_readiness_records(source)[0]
        evidence = record["candidate_review_evidence"]
        self.assertEqual(evidence["provider_count"], 3)
        self.assertEqual(
            [row["provider_competition_id"] for row in evidence["provider_evidence"]],
            ["12", "2016", "en.2"],
        )
        self.assertEqual(
            [row["seasons"][0]["provider_season_id"] for row in evidence["provider_evidence"]],
            ["12::1111", "2016::2509", "en.2::2026-27"],
        )
        self.assertEqual(evidence["season_evidence"]["shared_start_years"], [2026])
        self.assertEqual(evidence["competition_type_evidence"]["status"], "single_provider_type_evidence")
        self.assertEqual(evidence["status"], "MANUAL_REVIEW_REQUIRED")
        self.assertFalse(evidence["automatic_approval"])
        self.assertFalse(evidence["canonical_record_created"])
        self.assertFalse(evidence["provider_links_created"])
        self.assertFalse(record["competition"]["identity_verified"])
        self.assertFalse(record["season"]["identity_verified"])
        self.assertIsNone(record["season"]["id"])

    def test_candidate_audit_output_is_separate_from_database_readiness_report(self):
        self.assertEqual(DEFAULT_OUTPUT_DIR, "reports/competition_readiness_candidates")
        self.assertNotEqual(DEFAULT_OUTPUT_DIR, "reports/competition_readiness")

    def test_audit_exposes_candidate_scope_and_blockers(self):
        source = {
            "generated_at_utc": "2026-11-16T22:34:12Z",
            "provider_independent_catalogue": {
                "canonical_seed_review_candidates": [{
                    "competition_name": "La Liga",
                    "country": "Spain",
                    "providers": ["provider-a", "provider-b"],
                    "competition_type_evidence": {"status": "unknown_not_supplied"},
                    "season_evidence": {"status": "cross_provider_start_year_overlap"},
                    "sources": [],
                }],
            },
        }
        report = build_readiness_audit(source, now=NOW)
        self.assertEqual(report["summary"]["total_competition_seasons"], 1)
        self.assertEqual(report["summary"]["not_ready"], 1)
        self.assertEqual(report["source_candidate_count"], 1)
        self.assertIn("canonical competition/season identity", report["report_scope"])
        self.assertIn("competition_identity_not_explicitly_verified",
                      report["competitions"][0]["hard_blockers"])


if __name__ == "__main__":
    unittest.main()
