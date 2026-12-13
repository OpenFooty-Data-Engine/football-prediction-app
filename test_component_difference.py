from __future__ import annotations

import pytest

from engine import component_difference


def _team(name, *, goals_for, goals_against, venue_rating, availability, tactical=60):
    return {
        "name": name,
        "matches": [
            {
                "goals_for": goals_for,
                "goals_against": goals_against,
                "opponent_strength": 70,
            }
            for _ in range(10)
        ],
        "home_rating": venue_rating if name == "Home" else None,
        "away_rating": venue_rating if name == "Away" else None,
        "player_availability": availability,
        "playing_style": tactical,
        "defensive_structure": tactical,
        "attacking_approach": tactical,
        "tactical_compatibility": tactical,
    }


def _pair(*, home_availability=80, away_availability=60):
    home = _team(
        "Home", goals_for=2, goals_against=0, venue_rating=80,
        availability=home_availability, tactical=70,
    )
    away = _team(
        "Away", goals_for=1, goals_against=1, venue_rating=60,
        availability=away_availability, tactical=50,
    )
    return home, away


def test_all_components_present_uses_full_weight():
    home, away = _pair()
    result = component_difference(home, away)
    assert result["availability_included"] is True
    assert result["weight_total_used"] == 1.0
    assert result["weights_redistributed"] is False
    assert result["missing_components"] == []
    assert result["terms"]["player_availability"] == pytest.approx(1.0)
    assert result["difference"] > 0


def test_unknown_availability_is_dropped_without_rescaling():
    home, away = _pair(home_availability=None, away_availability=None)
    with_availability = component_difference(*_pair())
    result = component_difference(home, away)
    assert result["availability_included"] is False
    assert result["terms"]["player_availability"] is None
    assert result["weight_total_used"] == 0.95
    assert result["weights_redistributed"] is False
    # Dropping the 5% term removes exactly that term; the other weights are
    # untouched, so the difference falls by the availability contribution.
    assert result["difference"] == pytest.approx(
        with_availability["difference"] - 1.0
    )


def test_explicit_availability_unknown_override_excludes_term():
    home, away = _pair()
    result = component_difference(home, away, availability_known=False)
    assert result["availability_included"] is False
    assert result["weight_total_used"] == 0.95


def test_missing_component_is_reported_and_not_redistributed():
    home, away = _pair()
    for match in home["matches"]:
        match.pop("opponent_strength")
    result = component_difference(home, away)
    assert "strength_of_schedule" in result["missing_components"]
    assert result["weights_redistributed"] is False
    assert result["weight_total_used"] == pytest.approx(0.85)
