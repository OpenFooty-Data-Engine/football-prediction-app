from engine import build_prediction_feature_snapshot


def _profile(kickoff):
    return {
        "id": "team:home",
        "name": "Home",
        "matches": [{
            "fixture_id": "provider-a:fixture-1",
            "date": kickoff,
            "goals_for": 2,
            "goals_against": 1,
            "opponent_strength": None,
            "venue": "home",
        }],
    }


def test_feature_snapshot_marks_naive_history_kickoff_unverified():
    snapshot = build_prediction_feature_snapshot(
        _profile("2026-12-02T10:00:00"),
        _profile("2026-12-02T10:00:00+00:00"),
        {},
    )
    home = snapshot["teams"]["home"]["recent_matches"][0]["identity"]
    away = snapshot["teams"]["away"]["recent_matches"][0]["identity"]

    assert home["kickoff_timezone_status"] == "timezone_unverified"
    assert home["verification_status"] == "unverified"
    assert away["kickoff_timezone_status"] == "verified_aware"
    assert away["verification_status"] == "verified"


def test_feature_snapshot_marks_target_fixture_naive_kickoff_unverified():
    snapshot = build_prediction_feature_snapshot(
        _profile("2026-12-02T10:00:00+00:00"),
        _profile("2026-12-02T10:00:00+00:00"),
        {},
        fixture_context={
            "id": "canonical:fixture-1",
            "starting_at": "2026-12-03T15:00:00",
        },
    )

    target = snapshot["target_fixture"]
    assert target["identity_status"] == "identified"
    assert target["kickoff_timezone_status"] == "timezone_unverified"
    assert target["verification_status"] == "unverified"


def test_feature_snapshot_accepts_explicit_epoch_kickoff_evidence():
    snapshot = build_prediction_feature_snapshot(
        _profile("2026-12-02T10:00:00+00:00"),
        _profile("2026-12-02T10:00:00+00:00"),
        {},
        fixture_context={
            "id": "canonical:fixture-1",
            "starting_at_timestamp": 1796310000,
        },
    )

    assert snapshot["target_fixture"]["kickoff_timezone_status"] == "verified_epoch"
    assert snapshot["target_fixture"]["verification_status"] == "verified"
