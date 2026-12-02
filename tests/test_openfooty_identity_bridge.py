from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from openfooty_identity_bridge import (
    BRIDGE_VERSION,
    OpenFootyIdentityBridgeError,
    assess_openfooty_app_identity_bridge,
    validate_openfooty_identity_bridge,
)
from tests.test_openfooty_v2_compatibility import (
    AWAY_ID, HOME_ID, REQUEST_ID, payload,
)

NOW = "2026-11-29T18:00:00Z"


def mapping(canonical_id, app_id, **changes):
    row = {
        "engine_canonical_team_id": canonical_id,
        "app_team_id": app_id,
        "competition_id": "league-1",
        "season_id": "season-2026-27",
        "mapping_status": "approved",
        "evidence_refs": ["review:evidence-1"],
        "created_at_utc": NOW,
        "created_by": "test",
        "reviewer_ids": ["github:jacksonader003-ship-it"],
        "reviewed_at_utc": NOW,
    }
    return {**row, **changes}


def registry(mappings=None, *, engine_version="team-registry-v1"):
    return {
        "registry_version": BRIDGE_VERSION,
        "generated_at_utc": NOW,
        "engine_team_identity_registry_version": engine_version,
        "app_team_identity_namespace": "football_teams.team_id",
        "mappings": mappings if mappings is not None else [
            mapping(HOME_ID, "app-home-1"),
            mapping(AWAY_ID, "app-away-1"),
        ],
    }


class OpenFootyAppIdentityBridgeTests(unittest.TestCase):
    def assess(self, bridge=None, response=None):
        return assess_openfooty_app_identity_bridge(
            response if response is not None else payload(),
            expected_request_id=REQUEST_ID,
            registry=bridge if bridge is not None else registry(),
        )

    def test_reviewed_scoped_mappings_resolve_both_sides(self):
        result = self.assess()
        self.assertEqual(result["status"], "resolved")
        self.assertEqual(result["fixture_id"], "20000000-0000-4000-8000-000000000001")
        self.assertEqual(result["app_team_ids"], {
            "home": "app-home-1", "away": "app-away-1",
        })
        self.assertEqual(result["writes_performed"], 0)

    def test_empty_registry_blocks_without_guessing(self):
        result = self.assess(registry(mappings=[]))
        self.assertEqual(result["status"], "blocked")
        self.assertIsNone(result["app_team_ids"]["home"])
        self.assertIn("home_app_team_mapping_missing", result["blockers"])
        self.assertIn("away_app_team_mapping_missing", result["blockers"])

    def test_candidate_mapping_is_not_usable(self):
        bridge = registry()
        bridge["mappings"][0]["mapping_status"] = "candidate"
        bridge["mappings"][0]["reviewer_ids"] = None
        bridge["mappings"][0]["reviewed_at_utc"] = None
        result = self.assess(bridge)
        self.assertEqual(result["status"], "blocked")
        self.assertIn("home_app_team_mapping_missing", result["blockers"])

    def test_mapping_registry_engine_version_must_match_response(self):
        result = self.assess(registry(engine_version="another-team-registry-v1"))
        self.assertEqual(result["status"], "conflicted")
        self.assertIn("engine_team_identity_registry_version_mismatch", result["conflicts"])

    def test_duplicate_app_team_target_is_rejected(self):
        bridge = registry()
        bridge["mappings"][1]["app_team_id"] = bridge["mappings"][0]["app_team_id"]
        with self.assertRaises(OpenFootyIdentityBridgeError):
            validate_openfooty_identity_bridge(bridge)

    def test_duplicate_canonical_scope_is_rejected(self):
        bridge = registry()
        bridge["mappings"].append(copy.deepcopy(bridge["mappings"][0]))
        with self.assertRaises(OpenFootyIdentityBridgeError):
            validate_openfooty_identity_bridge(bridge)

    def test_selection_not_ready_blocks_even_with_approved_mappings(self):
        source = payload()
        source["fixture_readiness"] = {
            "selection_ready": False, "blockers": ["fixture_identity_unresolved"],
        }
        result = self.assess(response=source)
        self.assertEqual(result["status"], "blocked")
        self.assertIn("openfooty_fixture_selection_not_ready", result["blockers"])

    def test_wrong_request_correlation_is_rejected(self):
        source = payload()
        source["request_correlation_id"] = "different-request"
        with self.assertRaises(ValueError):
            self.assess(response=source)

    def test_registry_schema_and_semantic_validation(self):
        schema_path = Path(__file__).parents[1] / "contracts" / "openfooty-app-team-identity-bridge.v1.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        bridge = registry()
        Draft202012Validator(schema, format_checker=FormatChecker()).validate(bridge)
        self.assertTrue(validate_openfooty_identity_bridge(bridge)["valid"])

    def test_empty_checked_in_registry_is_valid_but_has_no_approved_mappings(self):
        path = Path(__file__).parents[1] / "data" / "openfooty_app_team_identity_bridge.v1.json"
        bridge = json.loads(path.read_text(encoding="utf-8"))
        Draft202012Validator(
            json.loads((Path(__file__).parents[1] / "contracts" / "openfooty-app-team-identity-bridge.v1.schema.json").read_text()),
            format_checker=FormatChecker(),
        ).validate(bridge)
        result = validate_openfooty_identity_bridge(bridge)
        self.assertEqual(result["approved_mapping_count"], 0)


    def test_single_authenticated_project_owner_approval_is_accepted(self):
        bridge = registry()
        bridge["mappings"][0]["reviewer_ids"] = ["github:jacksonader003-ship-it"]
        self.assertTrue(validate_openfooty_identity_bridge(bridge)["valid"])

    def test_non_owner_approval_is_rejected(self):
        bridge = registry()
        bridge["mappings"][0]["reviewer_ids"] = ["github:someone-else"]
        with self.assertRaisesRegex(OpenFootyIdentityBridgeError, "authenticated project owner"):
            validate_openfooty_identity_bridge(bridge)

    def test_multiple_reviewer_ids_are_rejected(self):
        bridge = registry()
        bridge["mappings"][0]["reviewer_ids"] = ["github:jacksonader003-ship-it", "github:someone-else"]
        with self.assertRaisesRegex(OpenFootyIdentityBridgeError, "authenticated project owner"):
            validate_openfooty_identity_bridge(bridge)

    def test_candidate_mapping_cannot_carry_review_metadata(self):
        bridge = registry()
        bridge["mappings"][0]["mapping_status"] = "candidate"
        bridge["mappings"][0]["reviewer_ids"] = ["reviewer-one", "reviewer-two"]
        with self.assertRaisesRegex(OpenFootyIdentityBridgeError, "cannot carry approval review metadata"):
            validate_openfooty_identity_bridge(bridge)


if __name__ == "__main__":
    unittest.main()
