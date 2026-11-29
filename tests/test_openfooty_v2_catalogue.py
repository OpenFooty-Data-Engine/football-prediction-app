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

    def test_validator_does_not_mutate_payload(self):
        source = payload()
        before = copy.deepcopy(source)
        validate_openfooty_fixture_selection_catalogue_v2(
            source, expected_request_id=REQUEST_ID
        )
        self.assertEqual(source, before)


if __name__ == "__main__":
    unittest.main()
