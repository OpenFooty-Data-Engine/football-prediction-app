"""Offline tests for the read-only prediction stages integrity monitor."""
from __future__ import annotations

import contextlib
import io
import unittest

from prediction_stage_integrity_monitor import (
    _read_only_connect,
    main,
    run_stage_audit,
)
from prediction_stage_store import stage_record_digest
from prediction_feature_provenance import feature_provenance_fields


class _Cursor:
    def __init__(self, rows):
        self._rows = rows
        self.executed_sql = None

    def execute(self, sql):
        self.executed_sql = sql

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


KICKOFF = "2026-12-05T20:00:00Z"


def build_record(fixture_id="fx-1", stage="early", predicted_at="2026-12-01T00:00:00Z", **overrides):
    body = {
        "fixture_id": fixture_id,
        "stage": stage,
        "predicted_at_utc": predicted_at,
        "kickoff_at_utc": KICKOFF,
        "model_version": "weighted-football-model-v1",
        "mapping_id": "pm:v1:test",
        "mapping_sha256": "a" * 64,
        "feature_schema_version": "openfooty-prediction-data-v2",
        "evidence_ids": ["source:fixture"],
        "status": "READY",
    }
    body.update(overrides)
    body.update(feature_provenance_fields(body))
    body["record_sha256"] = stage_record_digest(
        {key: value for key, value in body.items() if key != "record_sha256"}
    )
    return body


def row(fixture_id="fx-1", stage="early", predicted_at="2026-12-01T00:00:00Z", **overrides):
    body = build_record(fixture_id, stage, predicted_at, **overrides)
    return (body["fixture_id"], body["stage"], body["predicted_at_utc"], body["record_sha256"], body)


def codes(result):
    return [violation["code"] for violation in result["violations"]]


class StageAuditTests(unittest.TestCase):
    def test_clean_populated_store_passes(self):
        rows = [
            row("fx-1", "early", "2026-12-01T00:00:00Z"),
            row("fx-1", "updated", "2026-12-02T00:00:00Z"),
            row("fx-1", "final", "2026-12-03T00:00:00Z"),
        ]
        result = run_stage_audit("postgres://example", connect=connector(rows))

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["checked_rows"], 3)
        self.assertEqual(result["checked_fixtures"], 1)
        self.assertEqual(result["violation_count"], 0)

    def test_empty_store_is_reported_as_empty(self):
        result = run_stage_audit("postgres://example", connect=connector([]))

        self.assertEqual(result["status"], "empty")
        self.assertEqual(result["checked_rows"], 0)
        self.assertEqual(result["violation_count"], 0)

    def test_missing_table_fails_closed(self):
        from psycopg import errors

        def failing_connect(database_url):
            raise errors.UndefinedTable('relation "prediction_stages" does not exist')

        result = run_stage_audit("postgres://example", connect=failing_connect)

        self.assertEqual(result["status"], "failed_closed")
        self.assertIn("UndefinedTable", result["error"])
        self.assertEqual(result["violation_count"], 0)

    def test_probabilities_that_do_not_sum_to_one_are_reported(self):
        result = run_stage_audit(
            "postgres://example",
            connect=connector(
                [row(probabilities={"home": 0.5, "draw": 0.3, "away": 0.3})]
            ),
        )

        self.assertEqual(result["status"], "failed")
        self.assertIn("invalid_probabilities", codes(result))

    def test_missing_required_field_is_reported(self):
        body = build_record()
        del body["mapping_id"]
        body["record_sha256"] = stage_record_digest(
            {key: value for key, value in body.items() if key != "record_sha256"}
        )
        result = run_stage_audit(
            "postgres://example",
            connect=connector([(body["fixture_id"], body["stage"], body["predicted_at_utc"], body["record_sha256"], body)]),
        )

        self.assertEqual(result["status"], "failed")
        self.assertIn("missing_fields", codes(result))

    def test_record_sha256_mismatch_is_reported(self):
        body = build_record()
        body["record_sha256"] = "0" * 64
        stored = (body["fixture_id"], body["stage"], body["predicted_at_utc"], "0" * 64, body)
        result = run_stage_audit("postgres://example", connect=connector([stored]))

        self.assertIn("record_sha256_mismatch", codes(result))

    def test_post_kickoff_prediction_is_reported(self):
        result = run_stage_audit(
            "postgres://example",
            connect=connector([row(stage="final", predicted_at="2026-12-05T21:00:00Z")]),
        )

        self.assertIn("post_kickoff_prediction", codes(result))

    def test_unsupported_stage_is_reported(self):
        result = run_stage_audit(
            "postgres://example", connect=connector([row(stage="hindsight")])
        )

        self.assertIn("unsupported_stage", codes(result))

    def test_blocked_status_is_reported(self):
        result = run_stage_audit(
            "postgres://example", connect=connector([row(status="BLOCKED")])
        )

        self.assertIn("blocked_stage_record", codes(result))

    def test_invalid_mapping_sha256_is_reported(self):
        result = run_stage_audit(
            "postgres://example", connect=connector([row(mapping_sha256="not-a-digest")])
        )

        self.assertIn("invalid_mapping_sha256", codes(result))

    def test_empty_evidence_ids_are_reported(self):
        result = run_stage_audit(
            "postgres://example", connect=connector([row(evidence_ids=[])])
        )

        self.assertIn("invalid_evidence_ids", codes(result))

    def test_duplicate_stage_in_one_fixture_is_reported(self):
        rows = [
            row("fx-1", "early", "2026-12-01T00:00:00Z"),
            row("fx-1", "early", "2026-12-02T00:00:00Z"),
        ]
        result = run_stage_audit("postgres://example", connect=connector(rows))

        self.assertIn("duplicate_stage", codes(result))

    def test_non_chronological_stages_are_reported(self):
        rows = [
            row("fx-1", "final", "2026-11-30T00:00:00Z"),
            row("fx-1", "early", "2026-12-01T00:00:00Z"),
        ]
        result = run_stage_audit("postgres://example", connect=connector(rows))

        self.assertIn("non_chronological_stages", codes(result))

    def test_non_increasing_prediction_timestamps_are_reported(self):
        rows = [
            row("fx-1", "early", "2026-12-01T00:00:00Z"),
            row("fx-1", "updated", "2026-12-01T00:00:00Z"),
        ]
        result = run_stage_audit("postgres://example", connect=connector(rows))

        self.assertIn("non_increasing_prediction_timestamps", codes(result))
        self.assertNotIn("non_chronological_stages", codes(result))

    def test_main_reports_not_configured_without_url(self):
        captured = io.StringIO()
        with contextlib.redirect_stdout(captured):
            exit_code = main({"OPENFOOTY_PREDICTION_DATABASE_URL": ""})

        self.assertEqual(exit_code, 0)
        self.assertIn("not_configured", captured.getvalue())

    def test_main_exits_nonzero_on_violations(self):
        captured = io.StringIO()
        rows = [row(stage="hindsight")]
        with contextlib.redirect_stdout(captured):
            exit_code = main(
                {"OPENFOOTY_PREDICTION_DATABASE_URL": "postgres://example"},
                connect=connector(rows),
            )

        self.assertEqual(exit_code, 1)
        self.assertIn("unsupported_stage", captured.getvalue())

    def test_main_exits_zero_on_empty_store(self):
        with contextlib.redirect_stdout(io.StringIO()):
            exit_code = main(
                {"OPENFOOTY_PREDICTION_DATABASE_URL": "postgres://example"},
                connect=connector([]),
            )

        self.assertEqual(exit_code, 0)


if __name__ == "__main__":
    unittest.main()