from __future__ import annotations

import copy
import unittest

from prediction_policy import (
    PredictionPolicyError,
    availability_unknown_allowed,
    load_policy,
    stage_window,
    tactical_subweights_percent,
    threshold,
    validate_policy,
    weights_percent,
)


class PredictionPolicyTests(unittest.TestCase):
    def test_policy_loads_with_expected_thresholds_and_weights(self):
        policy = load_policy()
        self.assertEqual(policy["policy_version"], "pdf-minimum-v1")
        self.assertEqual(threshold("recent_matches"), {"minimum": 6, "full": 10})
        self.assertEqual(threshold("venue_matches"), {"minimum": 1, "full": 5})
        self.assertEqual(threshold("rated_opponents"), {"minimum": 6, "full": 10})
        self.assertEqual(sum(weights_percent().values()), 100)
        self.assertEqual(weights_percent()["player_availability"], 5)
        self.assertEqual(tactical_subweights_percent()["tactical_compatibility"], 10)
        self.assertEqual(sum(tactical_subweights_percent().values()), 30)

    def test_policy_stage_and_availability_rules(self):
        self.assertEqual(stage_window("early")["min_days_before_kickoff"], 6)
        self.assertEqual(stage_window("updated")["max_days_before_kickoff"], 3)
        self.assertTrue(stage_window("final")["requires_confirmed_xi"])
        self.assertTrue(availability_unknown_allowed("early"))
        self.assertTrue(availability_unknown_allowed("updated"))
        self.assertFalse(availability_unknown_allowed("final"))

    def test_policy_rejects_unknown_threshold_and_stage(self):
        with self.assertRaises(PredictionPolicyError):
            threshold("not_a_threshold")
        with self.assertRaises(PredictionPolicyError):
            stage_window("not_a_stage")

    def test_policy_rejects_weights_that_do_not_sum_to_one_hundred(self):
        policy = copy.deepcopy(load_policy())
        policy["weights_percent"]["recent_form"] = 19
        with self.assertRaises(PredictionPolicyError):
            validate_policy(policy)

    def test_policy_rejects_full_threshold_below_minimum(self):
        policy = copy.deepcopy(load_policy())
        policy["thresholds"]["recent_matches"] = {"minimum": 10, "full": 6}
        with self.assertRaisesRegex(PredictionPolicyError, "full < minimum"):
            validate_policy(policy)

    def test_policy_rejects_missing_required_section(self):
        policy = copy.deepcopy(load_policy())
        policy.pop("stages")
        with self.assertRaisesRegex(PredictionPolicyError, "schema validation failed"):
            validate_policy(policy)


if __name__ == "__main__":
    unittest.main()
