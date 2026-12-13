from __future__ import annotations

import copy

import pytest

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


def test_policy_loads_with_expected_thresholds_and_weights():
    policy = load_policy()
    assert policy["policy_version"] == "pdf-minimum-v1"
    assert threshold("recent_matches") == {"minimum": 6, "full": 10}
    assert threshold("venue_matches") == {"minimum": 1, "full": 5}
    assert threshold("rated_opponents") == {"minimum": 6, "full": 10}
    assert sum(weights_percent().values()) == 100
    assert weights_percent()["player_availability"] == 5
    assert tactical_subweights_percent()["tactical_compatibility"] == 10
    assert sum(tactical_subweights_percent().values()) == 30


def test_policy_stage_and_availability_rules():
    assert stage_window("early")["min_days_before_kickoff"] == 6
    assert stage_window("updated")["max_days_before_kickoff"] == 3
    assert stage_window("final")["requires_confirmed_xi"] is True
    assert availability_unknown_allowed("early") is True
    assert availability_unknown_allowed("updated") is True
    assert availability_unknown_allowed("final") is False


def test_policy_rejects_unknown_threshold_and_stage():
    with pytest.raises(PredictionPolicyError):
        threshold("not_a_threshold")
    with pytest.raises(PredictionPolicyError):
        stage_window("not_a_stage")


def test_policy_rejects_weights_that_do_not_sum_to_one_hundred():
    policy = copy.deepcopy(load_policy())
    policy["weights_percent"]["recent_form"] = 19
    with pytest.raises(PredictionPolicyError):
        validate_policy(policy)


def test_policy_rejects_full_threshold_below_minimum():
    policy = copy.deepcopy(load_policy())
    policy["thresholds"]["recent_matches"] = {"minimum": 10, "full": 6}
    with pytest.raises(PredictionPolicyError, match="full < minimum"):
        validate_policy(policy)


def test_policy_rejects_missing_required_section():
    policy = copy.deepcopy(load_policy())
    policy.pop("stages")
    with pytest.raises(PredictionPolicyError, match="schema validation failed"):
        validate_policy(policy)
