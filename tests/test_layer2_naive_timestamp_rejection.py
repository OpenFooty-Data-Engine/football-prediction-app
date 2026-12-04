"""Strict timezone handling for provider-native Layer 2 histories."""
from datetime import datetime, timezone

from data_layer2 import _fixture_kickoff_utc


def test_naive_provider_kickoff_is_not_assumed_to_be_utc():
    assert _fixture_kickoff_utc("2026-12-01T18:30:00") is None


def test_explicit_utc_provider_kickoff_is_normalized():
    assert _fixture_kickoff_utc("2026-12-01T18:30:00Z") == datetime(
        2026, 12, 1, 18, 30, tzinfo=timezone.utc
    )


def test_explicit_offset_provider_kickoff_is_normalized_to_utc():
    assert _fixture_kickoff_utc("2026-12-01T20:30:00+02:00") == datetime(
        2026, 12, 1, 18, 30, tzinfo=timezone.utc
    )
