from copy import deepcopy
import unittest

from openfooty_cross_source_fixture_identity import (
    OpenFootyCrossSourceFixtureIdentityError,
    assess_approved_cross_source_sos_binding,
    validate_cross_source_fixture_identity_registry,
)

HOME = "10000000-0000-4000-8000-000000000001"
AWAY = "10000000-0000-4000-8000-000000000002"
FIXTURE = "20000000-0000-4000-8000-000000000001"
HASH_A = "a" * 64
HASH_B = "b" * 64
ASSESSMENT_TIME = "2026-12-02T12:00:00Z"


def source(source_id, fixture_id, digest, kickoff):
    return {
        "source_id": source_id, "source_fixture_id": fixture_id,
        "source_competition_id": "premier-league-source",
        "source_season_id": "2026-source",
        "source_record_sha256": digest,
        "source_retrieved_at_utc": "2026-12-02T10:00:00Z",
        "source_kickoff_at_utc": kickoff,
        "source_kickoff_timezone": "Europe/London",
        "source_kickoff_timezone_basis": "SOURCE_REPORTED",
    }


def registry(status="approved", decision="EXACT_UTC_MATCH"):
    return {
        "registry_version": "openfooty-cross-source-fixture-identity-v1",
        "generated_at_utc": "2026-12-02T10:00:00Z",
        "links": [{
            "source_a": source("11footy", "11f-123", HASH_A, "2026-12-05T15:00:00Z"),
            "source_b": source("openfootball_football_json", "of-456", HASH_B, "2026-12-05T15:00:00Z"),
            "canonical_competition_id": "eng-pl",
            "canonical_season_id": "eng-pl:2026-27",
            "canonical_home_team_id": HOME,
            "canonical_away_team_id": AWAY,
            "kickoff_decision": decision,
            "kickoff_assumption_review_status": "NOT_REQUIRED",
            "identity_status": status,
            "canonical_fixture_id": FIXTURE if status == "approved" else None,
            "evidence_refs": ["artifact:11footy", "artifact:openfootball"] if status == "approved" else [],
            "reviewer_ids": ["github:jacksonader003-ship-it"] if status == "approved" else None,
            "reviewed_at_utc": "2026-12-02T11:00:00Z" if status == "approved" else None,
        }],
    }


def selected():
    return {
        "canonical_identity": {"fixture_id": FIXTURE, "home_team_id": HOME, "away_team_id": AWAY},
        "competition_id": "eng-pl", "season_id": "eng-pl:2026-27",
        "source_identity": {"source_id": "openfootball_football_json", "source_fixture_id": "of-456", "source_record_hash": HASH_B},
        "kickoff": {"kickoff_at_utc": "2026-12-05T15:00:00Z"},
        "provenance": {"retrieved_at_utc": "2026-12-02T11:00:00Z"},
        "schedule_evidence": {"retrieved_at_utc": "2026-12-02T11:00:00Z"},
        "freshness": {"status": "fresh", "age_hours": 1, "limit_hours": 24},
    }


def sos():
    provenance = [{"retrieved_at_utc": "2026-12-02T11:00:00Z"}]
    return {
        "target_fixture": {
            "source_id": "11footy", "source_record_id": "11f-123", "record_hash": HASH_A,
            "competition_id": "premier-league-source", "season_id": "2026-source",
            "kickoff_utc": "2026-12-05T15:00:00Z",
            "retrieved_at_utc": "2026-12-02T11:00:00Z",
        },
        "home_team": {"provenance": provenance, "opponents": []},
        "away_team": {"provenance": provenance, "opponents": []},
    }


def assess(feature=None, fixture=None):
    return assess_approved_cross_source_sos_binding(
        registry=registry(),
        sos_feature=feature or sos(),
        selected_fixture=fixture or selected(),
        assessment_time_utc=ASSESSMENT_TIME,
    )


class OpenFootyCrossSourceFixtureIdentityTests(unittest.TestCase):
    def test_approved_exact_link_binds_two_source_records_and_assesses_freshness(self):
        result = assess()
        self.assertEqual(result["status"], "APPROVED_EXACT_MATCH")
        self.assertTrue(result["freshness_assessed"])
        self.assertEqual(result["freshness"]["status"], "fresh")
        self.assertFalse(result["feature_eligible"])

    def test_candidate_and_blocked_links_cannot_bind(self):
        for status, decision in (
            ("candidate", "EXACT_UTC_MATCH"),
            ("blocked", "KICKOFF_CONFLICT"),
        ):
            with self.subTest(status=status), self.assertRaises(OpenFootyCrossSourceFixtureIdentityError):
                assess_approved_cross_source_sos_binding(
                    registry=registry(status=status, decision=decision),
                    sos_feature=sos(), selected_fixture=selected(),
                    assessment_time_utc=ASSESSMENT_TIME,
                )

    def test_source_record_hash_must_match(self):
        feature = sos()
        feature["target_fixture"]["record_hash"] = "c" * 64
        with self.assertRaisesRegex(OpenFootyCrossSourceFixtureIdentityError, "No unique approved"):
            assess(feature=feature)

    def test_selected_source_record_hash_must_match(self):
        fixture = selected()
        fixture["source_identity"]["source_record_hash"] = "c" * 64
        with self.assertRaisesRegex(OpenFootyCrossSourceFixtureIdentityError, "No unique approved"):
            assess_approved_cross_source_sos_binding(
                registry=registry(), sos_feature=sos(), selected_fixture=fixture,
                assessment_time_utc=ASSESSMENT_TIME,
            )

    def test_selected_source_namespace_must_match(self):
        fixture = selected()
        fixture["source_identity"]["source_id"] = "11footy"
        with self.assertRaisesRegex(OpenFootyCrossSourceFixtureIdentityError, "No unique approved"):
            assess(fixture=fixture)

    def test_canonical_tuple_mismatch_is_rejected(self):
        fixture = selected()
        fixture["canonical_identity"]["home_team_id"] = AWAY
        with self.assertRaisesRegex(OpenFootyCrossSourceFixtureIdentityError, "canonical fixture tuple"):
            assess(fixture=fixture)

    def test_kickoff_conflict_cannot_be_approved(self):
        value = registry("approved", "KICKOFF_CONFLICT")
        value["links"][0]["source_b"]["source_kickoff_at_utc"] = "2026-12-05T16:00:00Z"
        with self.assertRaises(OpenFootyCrossSourceFixtureIdentityError):
            validate_cross_source_fixture_identity_registry(value)

    def test_duplicate_source_fixture_identity_is_rejected(self):
        value = registry()
        value["links"].append(deepcopy(value["links"][0]))
        with self.assertRaisesRegex(OpenFootyCrossSourceFixtureIdentityError, "duplicate source fixture"):
            validate_cross_source_fixture_identity_registry(value)

    def test_approved_link_rejects_non_owner_reviewer(self):
        value = registry()
        value["links"][0]["reviewer_ids"] = ["github:someone-else"]
        with self.assertRaisesRegex(OpenFootyCrossSourceFixtureIdentityError, "authenticated project owner"):
            validate_cross_source_fixture_identity_registry(value)

    def test_multiple_reviewer_identities_are_rejected(self):
        value = registry()
        value["links"][0]["reviewer_ids"] = ["github:jacksonader003-ship-it", "github:someone-else"]
        with self.assertRaisesRegex(OpenFootyCrossSourceFixtureIdentityError, "authenticated project owner"):
            validate_cross_source_fixture_identity_registry(value)


    def test_timezone_assumption_candidate_is_explicit_and_unreviewed(self):
        value = registry("candidate")
        row = value["links"][0]
        row["source_b"]["source_kickoff_timezone"] = None
        row["source_b"]["source_kickoff_timezone_basis"] = "CROSS_SOURCE_COMPETITION_ASSUMPTION"
        row["kickoff_assumption_review_status"] = "UNREVIEWED"
        result = validate_cross_source_fixture_identity_registry(value)
        self.assertEqual(result["link_count"], 1)

    def test_approved_link_rejects_unreviewed_timezone_assumption(self):
        value = registry("approved")
        row = value["links"][0]
        row["source_b"]["source_kickoff_timezone"] = None
        row["source_b"]["source_kickoff_timezone_basis"] = "CROSS_SOURCE_COMPETITION_ASSUMPTION"
        row["kickoff_assumption_review_status"] = "UNREVIEWED"
        with self.assertRaisesRegex(OpenFootyCrossSourceFixtureIdentityError, "explicit review of kickoff timezone assumption"):
            validate_cross_source_fixture_identity_registry(value)


    def test_timezone_assumption_candidate_is_explicit_and_unreviewed(self):
        value = registry("candidate")
        row = value["links"][0]
        row["source_b"]["source_kickoff_timezone"] = None
        row["source_b"]["source_kickoff_timezone_basis"] = "CROSS_SOURCE_COMPETITION_ASSUMPTION"
        row["kickoff_assumption_review_status"] = "UNREVIEWED"
        self.assertEqual(validate_cross_source_fixture_identity_registry(value)["approved_link_count"], 0)

    def test_approved_link_requires_reviewed_timezone_assumption(self):
        value = registry("approved")
        row = value["links"][0]
        row["source_b"]["source_kickoff_timezone"] = None
        row["source_b"]["source_kickoff_timezone_basis"] = "CROSS_SOURCE_COMPETITION_ASSUMPTION"
        row["kickoff_assumption_review_status"] = "UNREVIEWED"
        with self.assertRaisesRegex(OpenFootyCrossSourceFixtureIdentityError, "explicit review of kickoff timezone assumption"):
            validate_cross_source_fixture_identity_registry(value)

    def test_approved_link_can_pass_after_timezone_assumption_is_reviewed(self):
        value = registry("approved")
        row = value["links"][0]
        row["source_b"]["source_kickoff_timezone"] = None
        row["source_b"]["source_kickoff_timezone_basis"] = "CROSS_SOURCE_COMPETITION_ASSUMPTION"
        row["kickoff_assumption_review_status"] = "REVIEWED"
        self.assertEqual(validate_cross_source_fixture_identity_registry(value)["approved_link_count"], 1)

    def test_source_retrieval_timestamp_is_required(self):
        value = registry()
        value["links"][0]["source_a"]["source_retrieved_at_utc"] = None
        with self.assertRaises(OpenFootyCrossSourceFixtureIdentityError):
            validate_cross_source_fixture_identity_registry(value)

    def test_stale_sos_source_retrieval_does_not_become_feature_eligible(self):
        feature = sos()
        feature["target_fixture"]["retrieved_at_utc"] = "2026-12-01T11:59:00Z"
        result = assess(feature=feature)
        self.assertEqual(result["freshness"]["status"], "stale")
        self.assertFalse(result["feature_eligible"])


if __name__ == "__main__":
    unittest.main()
