from __future__ import annotations

import json
import unittest
from pathlib import Path

from openfooty_v2_catalogue import (
    OpenFootyV2CatalogueError,
    validate_openfooty_fixture_selection_catalogue_v2,
)

WITNESS_PATH = (
    Path(__file__).parent
    / "fixtures"
    / "openfooty_candidate_review_packet_v1_witness.json"
)


class OpenFootyCandidateReviewPacketBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.witness = json.loads(WITNESS_PATH.read_text(encoding="utf-8"))
        cls.packet = cls.witness["packet"]

    def test_witness_is_pinned_to_the_actual_engine_artifact(self):
        metadata = self.witness["capture_metadata"]
        self.assertEqual(
            metadata["source_repository"],
            "OpenFooty-Data-Engine/OpenFooty-Data-Engine",
        )
        self.assertEqual(metadata["source_workflow_run_id"], 46323288484)
        self.assertEqual(metadata["source_workflow_artifact_id"], 15335230775)
        self.assertEqual(metadata["captured_packet_item_count"], 30)
        self.assertEqual(
            self.packet["source_snapshot"]["sha256"],
            "06074761efd9c22bd2f5d5779460e55372bdc41d21966b2983daa51d3a9938f0",
        )

    def test_engine_review_packet_retains_its_distinct_contract_version(self):
        self.assertEqual(
            self.packet["contract_version"],
            "openfooty-fixture-candidate-review-packet-v1",
        )
        self.assertNotIn("request_id", self.packet)
        self.assertNotIn("fixtures", self.packet)
        self.assertIn("items", self.packet)

    def test_real_candidate_witness_is_not_prediction_selectable(self):
        item = self.packet["items"][0]
        identity = item["identity_review"]
        schedule = item["schedule_review"]
        self.assertFalse(item["selection_ready"])
        self.assertIsNone(identity["canonical_fixture_id"])
        self.assertIsNone(identity["canonical_home_team_id"])
        self.assertIsNone(identity["canonical_away_team_id"])
        self.assertEqual(identity["review_status"], "pending_manual_review")
        self.assertEqual(schedule["lifecycle_status"], "unknown")
        self.assertEqual(schedule["confirmation_status"], "unconfirmed")
        self.assertTrue(schedule["current_schedule_reconfirmation_required"])
        self.assertIn("canonical_fixture_identity_not_reviewed", item["blockers"])
        self.assertIn("schedule_lifecycle_not_reviewed", item["blockers"])

    def test_engine_review_packet_cannot_be_passed_directly_as_app_v2_catalogue(self):
        with self.assertRaises(OpenFootyV2CatalogueError):
            validate_openfooty_fixture_selection_catalogue_v2(
                self.packet,
                expected_request_id="review-packet-is-not-a-selection-request",
            )

    def test_packet_guardrails_and_sample_summary_remain_fail_closed(self):
        guardrails = self.packet["guardrails"]
        summary = self.packet["summary"]
        self.assertTrue(guardrails["offline_only"])
        self.assertFalse(guardrails["prediction_execution_enabled"])
        self.assertFalse(guardrails["model_or_prediction_state_changed"])
        self.assertEqual(guardrails["canonical_fixture_mappings_created"], 0)
        self.assertEqual(guardrails["canonical_team_mappings_created"], 0)
        self.assertEqual(guardrails["schedule_lifecycle_approvals"], 0)
        self.assertEqual(guardrails["provider_requests_attempted"], 0)
        self.assertEqual(guardrails["production_writes_performed"], 0)
        self.assertEqual(summary["sample_size"], 30)
        self.assertEqual(summary["selection_ready_count"], 0)
        self.assertEqual(summary["canonical_fixture_ids_assigned"], 0)
        self.assertEqual(summary["canonical_team_ids_assigned"], 0)
        self.assertEqual(summary["schedule_lifecycle_approvals"], 0)


if __name__ == "__main__":
    unittest.main()
