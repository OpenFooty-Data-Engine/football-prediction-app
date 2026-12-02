from datetime import datetime, timezone

from layer2_real_history_parity_audit import _date, _id, _timestamp_evidence


def test_source_namespaces_are_not_stripped_from_identifiers():
    assert _id("provider-a:123") == "provider-a:123"
    assert _id("provider-b:123") == "provider-b:123"
    assert _id("provider-a:123") != _id("provider-b:123")


def test_naive_timestamp_is_not_assumed_to_be_utc():
    assert _date("2026-12-02T10:00:00") is None


def test_aware_timestamp_is_normalized_to_utc():
    assert _date("2026-12-02T12:00:00+02:00") == "2026-12-02T10:00:00+00:00"


def test_timestamp_evidence_preserves_raw_value_and_unverified_status():
    evidence = _timestamp_evidence("2026-12-02T10:00:00")
    assert evidence == {
        "raw": "2026-12-02T10:00:00",
        "timezone_status": "timezone_unverified_or_invalid",
        "normalized_utc": None,
    }


def test_missing_timestamp_is_distinguished_from_naive_timestamp():
    assert _timestamp_evidence(None)["timezone_status"] == "missing"
