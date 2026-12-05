from datetime import datetime, timezone
import prediction_ledger_integrity_monitor as monitor

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)

def valid_record():
    return {
        "record_id": "row-1",
        "predicted_at": "2026-12-05T10:00:00Z",
        "kickoff_at": "2026-12-05T14:00:00Z",
        "fixture_id": "fixture-1",
        "fixture_provider": "openfooty",
        "competition": "Premier League",
        "season": "2026",
        "home_team": "Home FC",
        "away_team": "Away FC",
        "model_home_win": 45.0,
        "model_draw": 25.0,
        "model_away_win": 30.0,
    }

def test_valid_record_is_healthy_without_claiming_fixture_coverage():
    report = monitor.audit_prediction_records([("row-1", valid_record())], checked_at=NOW)
    assert report["status"] == "HEALTHY"
    assert report["coverage_assessment"] == "NOT_ASSESSED_NO_EXPECTED_FIXTURE_BASELINE"
    assert report["read_only"] is True
    assert report["ledger_write_performed"] is False

def test_bad_probabilities_and_prediction_after_kickoff_are_errors():
    record = valid_record()
    record["model_away_win"] = 50
    record["predicted_at"] = "2026-12-05T15:00:00Z"
    report = monitor.audit_prediction_records([("row-1", record)], checked_at=NOW)
    assert report["status"] == "ERROR"
    assert report["counts"]["invalid_or_incomplete_1x2_probabilities"] == 1
    assert report["counts"]["predictions_not_before_kickoff"] == 1

def test_partial_score_pair_is_warning_not_missing_prediction_error():
    record = valid_record()
    record["actual_home_goals"] = 2
    report = monitor.audit_prediction_records([("row-1", record)], checked_at=NOW)
    assert report["status"] == "WARNING"
    assert report["counts"]["partial_actual_score_pairs"] == 1

def test_payload_id_mismatch_and_malformed_payload_are_reported():
    record = valid_record()
    record["record_id"] = "different-id"
    report = monitor.audit_prediction_records(
        [("database-id", record), ("bad-row", None)], checked_at=NOW
    )
    assert report["status"] == "ERROR"
    assert report["counts"]["record_id_mismatch"] == 1
    assert report["counts"]["malformed_payload"] == 1

def test_database_loader_uses_read_only_transaction_and_select_only(monkeypatch):
    calls = []
    class Cursor:
        def execute(self, sql, params=None):
            calls.append(" ".join(sql.split()).upper())
        def fetchall(self):
            return [("row-1", valid_record())]
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
    class Connection:
        def cursor(self):
            return Cursor()
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
    class Psycopg:
        @staticmethod
        def connect(*args, **kwargs):
            return Connection()
    monkeypatch.setattr(monitor, "psycopg", Psycopg)
    rows = monitor.load_prediction_records_read_only("postgresql://example")
    assert len(rows) == 1
    assert calls[0] == "SET TRANSACTION READ ONLY"
    assert calls[1].startswith("SELECT RECORD_ID, PAYLOAD FROM PREDICTION_LEDGER")
    assert all(not sql.startswith(("INSERT", "UPDATE", "DELETE", "CREATE", "ALTER", "DROP")) for sql in calls)
