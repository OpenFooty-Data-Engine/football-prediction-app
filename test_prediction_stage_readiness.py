from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from prediction_stage_readiness import assess_stage_readiness, readiness


KICKOFF = datetime(2026, 12, 20, 15, 0, tzinfo=timezone.utc)


def team(
    *,
    matches=10,
    venue=5,
    rated_opps=10,
    tactics="measured",
    reviewed=5,
    availability={"status": "known"},
    xi=True,
    missing_results=False,
):
    return {
        "matches": matches,
        "venue": venue,
        "rated_opps": rated_opps,
        "tactics": tactics,
        "tactics_matches_reviewed": reviewed,
        "availability": availability,
        "xi": xi,
        "missing_results": missing_results,
    }


def evidence(**overrides):
    base = {
        "fixture_ok": True,
        "kickoff": KICKOFF.isoformat(),
        "predicted_at": (KICKOFF - timedelta(days=7)).isoformat(),
        "kickoff_may_move": False,
        "lifecycle_status": "scheduled",
        "mapping_fitted": True,
        "home": team(),
        "away": team(),
    }
    base.update(overrides)
    return base


def test_full_evidence_at_t7_is_full():
    result = readiness(evidence(), stage="early")
    assert result["status"] == "FULL"
    assert result["blockers"] == []
    assert result["flags"] == []
    assert result["evidence_level"] == "full"


def test_t7_with_unknown_availability_is_limited_not_blocked():
    result = readiness(
        evidence(home=team(availability=None), away=team(availability=None)),
        stage="early",
    )
    assert result["status"] == "LIMITED"
    assert "home:availability_unknown" in result["flags"]
    assert "away:availability_unknown" in result["flags"]
    assert result["blockers"] == []


def test_t7_with_provisional_tactics_is_limited():
    result = readiness(
        evidence(home=team(tactics="provisional", reviewed=3)),
        stage="early",
    )
    assert result["status"] == "LIMITED"
    assert "home:tactics_provisional" in result["flags"]


def test_provisional_tactics_below_three_reviewed_matches_blocks():
    result = readiness(
        evidence(home=team(tactics="provisional", reviewed=2)),
        stage="early",
    )
    assert result["status"] == "BLOCKED"
    assert "home:tactics_insufficient_review" in result["blockers"]


def test_six_match_history_is_limited_and_ten_is_full():
    six = readiness(evidence(home=team(matches=6)), stage="early")
    assert six["status"] == "LIMITED"
    assert "home:few_matches" in six["flags"]

    ten = readiness(evidence(home=team(matches=10)), stage="early")
    assert ten["status"] == "FULL"


def test_fewer_than_six_matches_blocks():
    result = readiness(evidence(away=team(matches=5)), stage="early")
    assert result["status"] == "BLOCKED"
    assert "away:matches" in result["blockers"]


def test_missing_results_blocks_as_stale():
    result = readiness(evidence(home=team(missing_results=True)), stage="early")
    assert result["status"] == "BLOCKED"
    assert "home:STALE_RESULTS" in result["blockers"]


def test_unknown_kickoff_blocks():
    result = readiness(evidence(kickoff=None), stage="early")
    assert result["status"] == "BLOCKED"
    assert "FIXTURE_KICKOFF_UNKNOWN" in result["blockers"]


def test_postponed_fixture_blocks():
    result = readiness(evidence(lifecycle_status="postponed"), stage="updated")
    assert result["status"] == "BLOCKED"
    assert "FIXTURE_POSTPONED" in result["blockers"]


def test_final_without_confirmed_xi_blocks():
    result = readiness(evidence(home=team(xi=False)), stage="final")
    assert result["status"] == "BLOCKED"
    assert "NO_CONFIRMED_XI" in result["blockers"]


def test_final_with_confirmed_xi_is_full():
    result = readiness(evidence(), stage="final")
    assert result["status"] == "FULL"


def test_final_unknown_availability_is_flagged_not_blocked():
    result = readiness(evidence(home=team(availability=None)), stage="final")
    assert result["status"] == "LIMITED"
    assert "home:availability_unknown" in result["flags"]
    assert result["blockers"] == []


def test_unfitted_mapping_returns_scores_only():
    result = readiness(evidence(mapping_fitted=False), stage="early")
    assert result["status"] == "SCORES_ONLY"
    assert result["evidence_level"] == "limited"


def test_kickoff_may_move_is_a_warning_not_a_block():
    result = readiness(evidence(kickoff_may_move=True), stage="early")
    assert result["status"] == "LIMITED"
    assert "KICKOFF_MAY_MOVE" in result["flags"]
    assert result["blockers"] == []


def test_unknown_stage_is_rejected():
    with pytest.raises(ValueError):
        assess_stage_readiness(evidence(), stage="matchday")
