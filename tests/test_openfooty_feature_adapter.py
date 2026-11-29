"""Offline tests for the loss-preserving OpenFooty model evidence adapter."""
from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from openfooty_contract import OpenFootyContractError
from openfooty_feature_adapter import (
    MODEL_SCORE_FIELDS,
    adapt_openfooty_response_to_model_profiles,
)

GOLDEN = (
    Path(__file__).parents[1]
    / "contracts"
    / "examples"
    / "prediction-data-response.v1.example.json"
)


def payload():
    return json.loads(GOLDEN.read_text(encoding="utf-8"))


class OpenFootyFeatureAdapterTests(unittest.TestCase):
    def test_golden_response_maps_identity_provenance_and_fixture_context(self):
        source = payload()
        mapped = adapt_openfooty_response_to_model_profiles(
            source, expected_request_id=source["request_id"]
        )
        self.assertEqual(mapped["contract_version"], source["contract_version"])
        self.assertEqual(mapped["request_id"], source["request_id"])
        self.assertEqual(mapped["fixture_context"]["id"], source["fixture"]["fixture_id"])
        self.assertEqual(
            mapped["fixture_context"]["home_team_id"],
            source["fixture"]["home_team_id"],
        )
        home = mapped["profiles"]["home"]
        self.assertEqual(home["id"], source["team_profiles"]["home"]["team_id"])
        self.assertEqual(home["name"], source["team_profiles"]["home"]["team_name"])
        self.assertEqual(
            home["source_provenance"],
            source["team_profiles"]["home"]["source_provenance"],
        )
        self.assertEqual(
            home["matches"][0]["source_provenance"],
            source["team_profiles"]["home"]["recent_matches"][0]["source_provenance"],
        )
        self.assertEqual(home["matches"][0]["fixture_id"], "canonical-history-001")

    def test_unknown_availability_and_missing_scores_remain_missing(self):
        source = payload()
        mapped = adapt_openfooty_response_to_model_profiles(
            source, expected_request_id=source["request_id"]
        )
        home = mapped["profiles"]["home"]
        self.assertEqual(home["availability_evidence"]["status"], "unknown")
        self.assertEqual(home["availability_evidence"]["players"], [])
        for field in MODEL_SCORE_FIELDS:
            self.assertIsNone(home[field])

    def test_null_opponent_strength_and_statistics_are_not_filled(self):
        source = payload()
        match = source["team_profiles"]["home"]["recent_matches"][0]
        match["opponent_strength"] = None
        match["statistics"] = {}
        mapped = adapt_openfooty_response_to_model_profiles(
            source, expected_request_id=source["request_id"]
        )
        history = mapped["profiles"]["home"]["matches"][0]
        self.assertIsNone(history["opponent_strength"])
        self.assertEqual(history["statistics"], {})

    def test_model_history_is_newest_first_and_source_order_is_retained(self):
        source = payload()
        template = source["team_profiles"]["home"]["recent_matches"][0]
        for index in range(2):
            match = copy.deepcopy(template)
            match["fixture_id"] = f"history-{index}"
            match["kickoff_at_utc"] = f"2026-11-{11 + index:02d}T15:00:00Z"
            source["team_profiles"]["home"]["recent_matches"].append(match)
        mapped = adapt_openfooty_response_to_model_profiles(
            source, expected_request_id=source["request_id"]
        )
        profile = mapped["profiles"]["home"]
        self.assertEqual(
            [row["fixture_id"] for row in profile["matches"]],
            ["history-1", "history-0", "canonical-history-001"],
        )
        self.assertEqual(
            [row["fixture_id"] for row in profile["source_recent_matches"]],
            ["canonical-history-001", "history-0", "history-1"],
        )
        self.assertEqual(profile["source_history_order"], "as_received")
        self.assertEqual(profile["model_history_order"], "newest_first")

    def test_non_available_response_never_produces_model_profiles(self):
        source = payload()
        source["response_status"] = "DATA_INCOMPLETE"
        mapped = adapt_openfooty_response_to_model_profiles(
            source, expected_request_id=source["request_id"]
        )
        self.assertEqual(mapped["status"], "blocked_response")
        self.assertIsNone(mapped["profiles"]["home"])
        self.assertIsNone(mapped["profiles"]["away"])
        self.assertFalse(mapped["prediction_execution_enabled"])
        self.assertFalse(mapped["prediction_executed"])
        self.assertFalse(mapped["ledger_write_performed"])

    def test_request_correlation_is_mandatory(self):
        source = payload()
        with self.assertRaises(OpenFootyContractError):
            adapt_openfooty_response_to_model_profiles(
                source, expected_request_id="request-incorrect-999"
            )

    def test_adapter_does_not_mutate_source_response(self):
        source = payload()
        before = copy.deepcopy(source)
        adapt_openfooty_response_to_model_profiles(
            source, expected_request_id=source["request_id"]
        )
        self.assertEqual(source, before)


if __name__ == "__main__":
    unittest.main()
