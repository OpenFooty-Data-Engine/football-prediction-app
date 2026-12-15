"""Offline tests for the feature-snapshot validation monitor."""
from __future__ import annotations

import contextlib
import io
import json
import unittest

from prediction_integrity_monitor import main, run_feature_snapshot_validation


class _Cursor:
    def __init__(self, rows):
        self._rows = rows

    def execute(self, sql):
        pass

    def fetchall(self):
        return self._rows

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


class _Connection:
    def __init__(self, rows):
        self._rows = rows

    def cursor(self):
        return _Cursor(self._rows)

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def connector(rows):
    return lambda database_url: _Connection(rows)


def snapshot_record(record_id: str = "r1", **overrides) -> tuple:
    payload = {
        "record_id": record_id,
        "predicted_at": "2026-12-01T12:00:00+00:00",
        "kickoff_at": "2026-12-02T20:00:00+00:00",
        "feature_snapshot_schema_version": "openfooty-feature-snapshot-v2",
        "feature_snapshot_at": "2026-12-01T11:00:00+00:00",
        "feature_snapshot_before_kickoff": True,
        "feature_snapshot_json": json.dumps(
            {
                "schema_version": "openfooty-feature-snapshot-v2",
                "captured_at": "2026-12-01T11:00:00+00:00",
            }
        ),
    }
    payload.update(overrides)
    return (record_id, payload, "2026-12-01T12:00:00Z", "2026-12-01T12:00:00Z")


def codes(result) -> list[str]:
    return [violation["code"] for violation in result["violations"]]


class FeatureSnapshotValidationTests(unittest.TestCase):
    def test_valid_snapshot_passes(self):
        result = run_feature_snapshot_validation(
            "postgres://example", connect=connector([snapshot_record()])
        )

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["checked_rows"], 1)
        self.assertEqual(result["violation_count"], 0)

    def test_snapshot_captured_after_prediction_is_flagged(self):
        result = run_feature_snapshot_validation(
            "postgres://example",
            connect=connector(
                [
                    snapshot_record(
                        feature_snapshot_at="2026-12-01T13:00:00+00:00",
                        feature_snapshot_json=json.dumps(
                            {
                                "schema_version": "openfooty-feature-snapshot-v2",
                                "captured_at": "2026-12-01T13:00:00+00:00",
                            }
                        ),
                    )
                ]
            ),
        )

        self.assertEqual(result["status"], "failed")
        self.assertIn("snapshot_after_prediction", codes(result))

    def test_before_kickoff_flag_must_match_timestamps(self):
        result = run_feature_snapshot_validation(
            "postgres://example",
            connect=connector([snapshot_record(feature_snapshot_before_kickoff=False)]),
        )

        self.assertEqual(result["status"], "failed")
        self.assertEqual(codes(result), ["snapshot_before_kickoff_flag_mismatch"])

    def test_invalid_snapshot_json_is_flagged(self):
        result = run_feature_snapshot_validation(
            "postgres://example",
            connect=connector([snapshot_record(feature_snapshot_json="{not json")]),
        )

        self.assertEqual(result["status"], "failed")
        self.assertEqual(codes(result), ["snapshot_not_json"])

    def test_missing_schema_version_is_flagged(self):
        result = run_feature_snapshot_validation(
            "postgres://example",
            connect=connector(
                [
                    snapshot_record(
                        feature_snapshot_schema_version="",
                        feature_snapshot_json=json.dumps(
                            {"captured_at": "2026-12-01T11:00:00+00:00"}
                        ),
                    )
                ]
            ),
        )

        self.assertEqual(result["status"], "failed")
        self.assertIn("snapshot_schema_missing", codes(result))

    def test_rows_without_snapshots_are_skipped_not_failed(self):
        result = run_feature_snapshot_validation(
            "postgres://example",
            connect=connector([("r1", {"record_id": "r1"}, None, None)]),
        )

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["checked_rows"], 0)
        self.assertEqual(result["skipped_rows"], 1)

    def test_database_failure_fails_closed(self):
        def failing_connect(database_url):
            raise RuntimeError("timeout")

        result = run_feature_snapshot_validation(
            "postgres://example", connect=failing_connect
        )

        self.assertEqual(result["status"], "failed_closed")
        self.assertIn("timeout", result["error"])

    def test_main_reports_not_configured_without_credentials(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main({}), 0)


if __name__ == "__main__":
    unittest.main()
