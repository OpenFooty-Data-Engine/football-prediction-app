"""Unit tests for the read-only prediction ledger integrity monitor."""
import re
import unittest
from datetime import datetime, timezone

from prediction_integrity_monitor import audit_prediction_records, READ_LEDGER_SQL


NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


def _record(**overrides):
    row = {
        "record_id": "r-1",
        "fixture_provider": "example",
        "fixture_id": "fixture-1",
        "home_team": "Home",
        "away_team": "Away",
        "competition": "League",
        "predicted_at": "2026-12-05T10:00:00Z",
        "kickoff_at": "2026-12-05T13:00:00Z",
        "prediction_before_kickoff": True,
        "model_home_win": 45.0,
        "model_draw": 25.0,
        "model_away_win": 30.0,
        "feature_snapshot_json": (
            '{"schema_version":"prediction-features-v2",'
            '"captured_at":"2026-12-05T09:59:00Z",'
            '"teams":{"home":{},"away":{}}, "calculated":{}}'
        ),
        "actual_home_goals": "",
        "actual_away_goals": "",
        "actual_result": "",
        "actual_result_verified_at": "",
    }
    row.update(overrides)
    return {"record_id": "r-1", "payload": row}


class PredictionIntegrityMonitorTests(unittest.TestCase):
    def test_valid_future_prediction_is_success_and_result_is_not_missing(self):
        report = audit_prediction_records([_record()], now_utc=NOW)
        self.assertEqual(report["status"], "SUCCESS")
        self.assertEqual(report["counts"]["awaiting_result_after_kickoff"], 0)
        self.assertTrue(report["read_only"])
        self.assertEqual(report["model_or_ledger_mutations"], 0)

    def test_missing_snapshot_is_partial_not_blocked(self):
        report = audit_prediction_records(
            [_record(feature_snapshot_json="")], now_utc=NOW
        )
        self.assertEqual(report["status"], "PARTIAL")
        self.assertEqual(report["counts"]["feature_snapshot_missing"], 1)

    def test_bad_identity_or_probabilities_blocks(self):
        report = audit_prediction_records(
            [_record(fixture_id="", model_away_win=40)], now_utc=NOW
        )
        self.assertEqual(report["status"], "BLOCKED")
        self.assertEqual(report["counts"]["missing_fixture_identity"], 1)
        self.assertEqual(report["counts"]["invalid_probabilities"], 1)

    def test_payload_database_id_mismatch_is_reported(self):
        item = _record()
        item["payload"]["record_id"] = "different"
        report = audit_prediction_records([item], now_utc=NOW)
        self.assertEqual(report["counts"]["record_id_mismatch"], 1)
        self.assertEqual(report["status"], "BLOCKED")

    def test_post_kickoff_unresolved_result_is_reported_separately(self):
        item = _record(
            predicted_at="2026-12-05T10:00:00Z",
            kickoff_at="2026-12-05T11:00:00Z",
        )
        report = audit_prediction_records([item], now_utc=NOW)
        self.assertEqual(report["counts"]["awaiting_result_after_kickoff"], 1)
        self.assertEqual(report["status"], "SUCCESS")

    def test_query_is_select_only_and_does_not_create_tables(self):
        normalized = READ_LEDGER_SQL.strip().upper()
        self.assertTrue(normalized.startswith("SELECT "))
        for statement in ("CREATE", "INSERT", "UPDATE", "DELETE", "ALTER", "DROP"):
            self.assertIsNone(re.search(rf"\\b{statement}\\b", normalized))


if __name__ == "__main__":
    unittest.main()
