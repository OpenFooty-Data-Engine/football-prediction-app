from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from openfooty_v2_catalogue import (
    OpenFootyV2CatalogueError,
    validate_openfooty_fixture_selection_catalogue_v2,
)

REQUEST_ID = "catalogue-20261128-01"
EXAMPLE = Path(__file__).parents[1] / "contracts" / "examples" / "fixture-selection-catalogue.v2.example.json"


def payload():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


class OpenFootyV2CatalogueTests(unittest.TestCase):
    def test_blocked_catalogue_example_is_valid_and_has_no_selectable_rows(self):
        result = validate_openfooty_fixture_selection_catalogue_v2(
            payload(), expected_request_id=REQUEST_ID
        )
        self.assertEqual(result["response_status"], "NO_SELECTION_READY_FIXTURES")
        self.assertEqual(result["diagnostics"]["selection_ready_count"], 0)
        self.assertFalse(result["fixtures"][0]["selection_ready"])

    def test_wrong_request_correlation_is_rejected(self):
        with self.assertRaises(OpenFootyV2CatalogueError):
            validate_openfooty_fixture_selection_catalogue_v2(
                payload(), expected_request_id="other-catalogue-request"
            )

    def test_catalogue_available_requires_at_least_one_ready_fixture(self):
        source = payload()
        source["response_status"] = "CATALOGUE_AVAILABLE"
        with self.assertRaises(OpenFootyV2CatalogueError):
            validate_openfooty_fixture_selection_catalogue_v2(
                source, expected_request_id=REQUEST_ID
            )

    def test_ready_flag_cannot_override_missing_identity_and_schedule_evidence(self):
        source = payload()
        source["response_status"] = "CATALOGUE_AVAILABLE"
        source["fixtures"][0]["selection_ready"] = True
        source["diagnostics"]["selection_ready_count"] = 1
        source["diagnostics"]["blocked_count"] = 0
        with self.assertRaises(OpenFootyV2CatalogueError):
            validate_openfooty_fixture_selection_catalogue_v2(
                source, expected_request_id=REQUEST_ID
            )

    def test_unready_fixture_requires_explicit_blockers(self):
        source = payload()
        source["fixtures"][0]["blockers"] = []
        with self.assertRaises(OpenFootyV2CatalogueError):
            validate_openfooty_fixture_selection_catalogue_v2(
                source, expected_request_id=REQUEST_ID
            )

    def test_source_native_id_is_not_a_canonical_fixture_uuid(self):
        source = payload()
        source["fixtures"][0]["canonical_identity"]["fixture_id"] = "future-1"
        with self.assertRaises(OpenFootyV2CatalogueError):
            validate_openfooty_fixture_selection_catalogue_v2(
                source, expected_request_id=REQUEST_ID
            )

    def test_duplicate_canonical_fixture_id_is_rejected(self):
        source = payload()
        source["fixtures"][0]["canonical_identity"]["fixture_id"] = "10000000-0000-4000-8000-000000000003"
        duplicate = copy.deepcopy(source["fixtures"][0])
        duplicate["source_identity"]["source_id"] = "independent-provider"
        duplicate["source_identity"]["source_fixture_id"] = "other-native-id"
        source["fixtures"].append(duplicate)
        source["diagnostics"]["returned_count"] += 1
        source["diagnostics"]["blocked_count"] += 1
        source["diagnostics"]["matched_count"] += 1
        with self.assertRaisesRegex(OpenFootyV2CatalogueError, "canonical fixture ID"):
            validate_openfooty_fixture_selection_catalogue_v2(
                source, expected_request_id=REQUEST_ID
            )

    def test_duplicate_canonical_identity_tuple_is_rejected(self):
        source = payload()
        first = source["fixtures"][0]
        first["canonical_identity"].update({
            "fixture_id": "10000000-0000-4000-8000-000000000001",
            "home_team_id": "20000000-0000-4000-8000-000000000001",
            "away_team_id": "20000000-0000-4000-8000-000000000002",
        })
        first["kickoff"].update({
            "kickoff_at_utc": "2026-12-01T19:00:00Z",
            "evidence_status": "exact",
        })
        duplicate = copy.deepcopy(first)
        duplicate["canonical_identity"]["fixture_id"] = "10000000-0000-4000-8000-000000000002"
        duplicate["source_identity"]["source_id"] = "independent-provider"
        duplicate["source_identity"]["source_fixture_id"] = "other-native-id"
        source["fixtures"].append(duplicate)
        source["diagnostics"]["returned_count"] += 1
        source["diagnostics"]["blocked_count"] += 1
        source["diagnostics"]["matched_count"] += 1
        with self.assertRaisesRegex(OpenFootyV2CatalogueError, "canonical competition/season/team/kickoff"):
            validate_openfooty_fixture_selection_catalogue_v2(
                source, expected_request_id=REQUEST_ID
            )

    def test_duplicate_provider_scoped_source_identity_is_rejected(self):
        source = payload()
        source["fixtures"].append(copy.deepcopy(source["fixtures"][0]))
        source["diagnostics"]["returned_count"] += 1
        source["diagnostics"]["blocked_count"] += 1
        source["diagnostics"]["matched_count"] += 1
        with self.assertRaisesRegex(OpenFootyV2CatalogueError, "provider-scoped source fixture"):
            validate_openfooty_fixture_selection_catalogue_v2(
                source, expected_request_id=REQUEST_ID
            )

    def test_catalogue_accepts_more_than_250_fixture_candidates(self):
        source = payload()
        template = copy.deepcopy(source["fixtures"][0])
        source["fixtures"] = []
        for index in range(300):
            row = copy.deepcopy(template)
            row["source_identity"]["source_id"] = f"source-{index}"
            row["source_identity"]["source_fixture_id"] = f"native-{index}"
            row["source_identity"]["source_record_hash"] = f"{index + 1:064x}"
            source["fixtures"].append(row)
        source["diagnostics"].update({
            "matched_count": 300,
            "returned_count": 300,
            "selection_ready_count": 0,
            "blocked_count": 300,
        })
        result = validate_openfooty_fixture_selection_catalogue_v2(
            source, expected_request_id=REQUEST_ID
        )
        self.assertEqual(len(result["fixtures"]), 300)
        self.assertEqual(result["diagnostics"]["returned_count"], 300)

    def test_validator_does_not_mutate_payload(self):
        source = payload()
        before = copy.deepcopy(source)
        validate_openfooty_fixture_selection_catalogue_v2(
            source, expected_request_id=REQUEST_ID
        )
        self.assertEqual(source, before)

    def test_no_selection_ready_status_rejects_catalogue_with_zero_selectable_fixtures(self):
        source = payload()
        source["response_status"] = "NO_SELECTION_READY_FIXTURES"
        source["diagnostics"]["selection_ready_count"] = 0
        source["diagnostics"]["blocked_count"] = 0
        source["diagnostics"]["returned_count"] = 0
        source["diagnostics"]["matched_count"] = 0
        with self.assertRaises(OpenFootyV2CatalogueError):
            validate_openfooty_fixture_selection_catalogue_v2(
                source, expected_request_id=REQUEST_ID
            )

    def test_unready_fixture_with_empty_blockers_list_is_rejected(self):
        source = payload()
        source["fixtures"][0]["selection_ready"] = False
        source["fixtures"][0]["blockers"] = []
        with self.assertRaises(OpenFootyV2CatalogueError):
            validate_openfooty_fixture_selection_catalogue_v2(
                source, expected_request_id=REQUEST_ID
            )


if __name__ == "__main__":
    unittest.main()
