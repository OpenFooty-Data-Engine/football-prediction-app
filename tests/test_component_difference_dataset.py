"""Tests for the historical component-difference dataset builder helpers."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from unittest import mock

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "build_component_difference_dataset.py"
SPEC = importlib.util.spec_from_file_location("build_component_difference_dataset", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)


def test_stat_value_accepts_common_provider_names():
    stats = {"Shots on Target": "5", "total_shots": 11}
    assert MODULE._stat_value(stats, MODULE._SOT_STAT_ALIASES) == 5.0
    assert MODULE._stat_value(stats, MODULE._SHOT_STAT_ALIASES) == 11.0
    assert MODULE._stat_value({"shots_on_target": "4", "shots": "9"}, MODULE._SOT_STAT_ALIASES) == 4.0
    assert MODULE._stat_value({"shots_on_target": "4", "shots": "9"}, MODULE._SHOT_STAT_ALIASES) == 9.0


def test_stat_value_rejects_missing_or_invalid_values():
    assert MODULE._stat_value({}, MODULE._SOT_STAT_ALIASES) is None
    assert MODULE._stat_value({"Shots on Target": "n/a"}, MODULE._SOT_STAT_ALIASES) is None
    assert MODULE._stat_value({"Shots on Target": -1}, MODULE._SOT_STAT_ALIASES) is None
    assert MODULE._stat_value(None, MODULE._SOT_STAT_ALIASES) is None


def test_tactical_rates_use_both_sides_of_each_match():
    home = {
        "recent_matches": [
            {
                "source_fixture_id": "fx-1",
                "canonical_opponent_id": "away",
                "statistics": {"Shots on Target": 5, "Total Shots": 10},
            },
            {
                "source_fixture_id": "fx-2",
                "canonical_opponent_id": "away",
                "statistics": {"Shots on Target": 3, "Total Shots": 8},
            },
        ]
    }
    matches = {
        ("away", "fx-1"): {"statistics": {"Shots on Goal": 2, "Total Shots": 6}},
        ("away", "fx-2"): {"statistics": {"Shots on Goal": 4, "Total Shots": 8}},
    }
    rates = MODULE._tactical_rates(home, matches)
    assert rates["shots_on_target_for_per_match"] == 4.0
    assert rates["shots_on_target_against_per_match"] == 3.0
    assert rates["shots_for_per_match"] == 9.0
    assert rates["shots_against_per_match"] == 7.0
    assert rates["shot_share"] == 0.5625


def test_tactical_rates_keep_for_rates_when_opponent_stats_are_missing():
    home = {
        "recent_matches": [
            {
                "source_fixture_id": "fx-1",
                "canonical_opponent_id": "away",
                "statistics": {"Shots on Target": 5, "Total Shots": 10},
            }
        ]
    }
    rates = MODULE._tactical_rates(home, {})
    assert rates["shots_on_target_for_per_match"] == 5.0
    assert rates["shots_on_target_against_per_match"] is None
    assert rates["shot_share"] is None


def test_all_stages_requires_the_ordered_mapping_schema():
    with mock.patch.object(sys, "argv", ["builder", "--all-stages"]):
        with pytest.raises(SystemExit, match="ordered"):
            MODULE.main()


def test_public_stage_mapping_is_explicit():
    assert MODULE.STAGE_TO_PUBLIC == {"h7": "early", "h2": "updated", "h0": "final"}


def test_tactical_feature_names_match_the_declared_v3_terms():
    assert MODULE.TACTICAL_FEATURE_NAMES["tactical_compatibility"] == "tactical_compatibility"
    assert set(MODULE.TACTICAL_FEATURE_NAMES.values()) <= set(MODULE.V3_TERMS)


def test_all_stages_writes_every_dataset_before_fitting(tmp_path):
    calls = []

    def fake_build(_args, *, stage):
        calls.append(("build", stage))
        return [{"stage": stage}]

    def fake_fit(_rows, _args, stage):
        calls.append(("fit", stage))
        mapping = {
            "mapping_version": f"test-{stage}",
            "training": {
                "train_rows": 1,
                "validation_rows": 1,
                "train_period": {},
                "validation_period": {},
                "metrics": {},
            },
        }
        return mapping, tmp_path / f"mapping_{stage}.json"

    argv = [
        "builder",
        "--all-stages",
        "--mapping-schema",
        "ordered",
        "--dataset-dir",
        str(tmp_path),
    ]
    with mock.patch.object(MODULE, "build_rows", side_effect=fake_build), mock.patch.object(
        MODULE, "_fit_and_save", side_effect=fake_fit
    ), mock.patch.object(sys, "argv", argv):
        assert MODULE.main() == 0

    assert calls == [
        ("build", "h7"),
        ("build", "h2"),
        ("build", "h0"),
        ("fit", "h7"),
        ("fit", "h2"),
        ("fit", "h0"),
    ]
    for stage in ("h7", "h2", "h0"):
        assert (tmp_path / f"component-dataset-{stage}.json").is_file()
