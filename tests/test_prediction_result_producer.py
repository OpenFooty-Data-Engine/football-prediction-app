"""Tests for the Gap B runtime persistence producer."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from prediction_result_association import (
    DUPLICATE_ASSOCIATION,
    KICKOFF_MISMATCH,
    NO_RESULT,
    ResultAssociationError,
    evaluation_snapshot,
    verify_snapshot,
)
from prediction_result_producer import (
    POST_KICKOFF_FORECAST,
    ensure_schema,
    load_evaluation_snapshots,
    load_result_associations,
    persist_evaluation_snapshot,
    produce_result_associations,
    verify_persisted_associations,
)

KICKOFF = "2026-12-18T19:45:00Z"
PREDICTED = "2026-12-18T19:15:00Z"
AS_OF = "2026-12-19T00:00:00Z"


def _stage(fixture_id="fx-1", *, predicted=PREDICTED, kickoff=KICKOFF, probabilities=None, **extra):
    record = {
        "fixture_id": fixture_id,
        "stage": "updated",
        "predicted_at_utc": predicted,
        "kickoff_at_utc": kickoff,
        "model_version": "V1",
        "probabilities": probabilities or {"home": 0.5, "draw": 0.3, "away": 0.2},
    }
    record.update(extra)
    return record


def _result(fixture_id="fx-1", *, home=2, away=1, observed_at=None):
    return {
        "fixture_id": fixture_id,
        "home_score": home,
        "away_score": away,
        "recorded_at": observed_at or AS_OF,
        "evidence_id": f"src:{fixture_id}",
        "source_url": f"https://example.invalid/{fixture_id}",
        "observed_at": observed_at or AS_OF,
    }


class ProducePersistenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.database = self.tmp / "producer.sqlite3"
        ensure_schema(self.database)

    def test_persists_elected_associations_and_is_idempotent(self):
        stage = _stage()
        fixtures = {"fx-1": {"kickoff_utc": KICKOFF}}
        results = {"fx-1": [_result()]}
        first = produce_result_associations(self.database, [stage], fixtures, results)
        self.assertEqual(first["written"], 1)
        self.assertEqual(load_result_associations(self.database)[0]["fixture_id"], "fx-1")

        second = produce_result_associations(self.database, [stage], fixtures, results)
        self.assertEqual(second["written"], 0)
        self.assertEqual(len(load_result_associations(self.database)), 1)
        self.assertTrue(verify_persisted_associations(self.database, first["associations"])["matches"])

    def test_tampered_stored_row_is_detected_by_verify(self):
        stage = _stage()
        fixtures = {"fx-1": {"kickoff_utc": KICKOFF}}
        results = {"fx-1": [_result()]}
        first = produce_result_associations(self.database, [stage], fixtures, results)
        import sqlite3

        connection = sqlite3.connect(self.database)
        connection.execute(
            "UPDATE prediction_result_associations SET home_goals = 9 "
            "WHERE fixture_id = 'fx-1'"
        )
        connection.commit()
        connection.close()
        verification = verify_persisted_associations(self.database, first["associations"])
        self.assertFalse(verification["matches"])
        self.assertEqual(verification["mismatches"][0]["fixture_id"], "fx-1")

    def test_post_kickoff_forecast_is_excluded(self):
        stage = _stage(predicted="2026-12-18T20:00:00Z")
        fixtures = {"fx-1": {"kickoff_utc": KICKOFF}}
        results = {"fx-1": [_result()]}
        summary = produce_result_associations(self.database, [stage], fixtures, results)
        self.assertEqual(summary["written"], 0)
        self.assertEqual(summary["exclusions"]["fx-1"], [POST_KICKOFF_FORECAST])

    def test_no_result_is_excluded(self):
        summary = produce_result_associations(
            self.database, [_stage()], {"fx-1": {"kickoff_utc": KICKOFF}}, {}
        )
        self.assertEqual(summary["written"], 0)
        self.assertEqual(summary["exclusions"]["fx-1"], [NO_RESULT])

    def test_kickoff_mismatch_is_excluded(self):
        summary = produce_result_associations(
            self.database,
            [_stage()],
            {"fx-1": {"kickoff_utc": "2026-12-19T20:00:00Z"}},
            {"fx-1": [_result()]},
        )
        self.assertEqual(summary["written"], 0)
        self.assertEqual(summary["exclusions"]["fx-1"], [KICKOFF_MISMATCH])

    def test_ambiguous_results_are_rejected_no_silent_pick(self):
        summary = produce_result_associations(
            self.database,
            [_stage()],
            {"fx-1": {"kickoff_utc": KICKOFF}},
            {"fx-1": [_result(home=2, away=1, observed_at=AS_OF), _result(home=0, away=3, observed_at=AS_OF)]},
        )
        self.assertEqual(summary["written"], 0)
        self.assertEqual(summary["exclusions"]["fx-1"], [NO_RESULT])

    def test_contract_duplicate_guard_propagates_from_producer(self):
        from unittest import mock

        from prediction_result_association import elect_latest_result

        elect = elect_latest_result
        with mock.patch(
            "prediction_result_association.elect_latest_result",
            side_effect=[elect([_result(home=2, away=1)]), elect([_result(home=0, away=3)])],
        ), self.assertRaises(ResultAssociationError) as error:
            produce_result_associations(
                self.database,
                [_stage(), _stage()],
                {"fx-1": {"kickoff_utc": KICKOFF}},
                {"fx-1": [_result(home=2, away=1)]},
            )
        self.assertIn(DUPLICATE_ASSOCIATION, str(error.exception))

    def test_corrections_append_a_new_version_without_rewriting(self):
        stage = _stage()
        fixtures = {"fx-1": {"kickoff_utc": KICKOFF}}
        results = {"fx-1": [_result(home=2, away=1)]}
        produce_result_associations(self.database, [stage], fixtures, results)
        corrected = [
            {
                "fixture_id": "fx-1",
                "stage": "updated",
                "kickoff_at_utc": KICKOFF,
                "result": _result(home=1, away=1),
            }
        ]
        second = produce_result_associations(
            self.database, [stage], fixtures, results, corrections=corrected
        )
        rows = load_result_associations(self.database)
        self.assertEqual(second["corrections_applied"], 1)
        self.assertEqual(sorted(row["result_version"] for row in rows), [1, 2])
        self.assertEqual(rows[-1]["actual_outcome"], "draw")

    def test_correction_reeapply_is_idempotent(self):
        stage = _stage()
        fixtures = {"fx-1": {"kickoff_utc": KICKOFF}}
        results = {"fx-1": [_result(home=2, away=1)]}
        correction = {
            "fixture_id": "fx-1",
            "stage": "updated",
            "kickoff_at_utc": KICKOFF,
            "result": _result(home=1, away=1),
        }
        produce_result_associations(
            self.database, [stage], fixtures, results, corrections=[correction]
        )
        second = produce_result_associations(
            self.database, [stage], fixtures, results, corrections=[correction]
        )
        rows = load_result_associations(self.database)
        self.assertEqual(len(rows), 2)
        self.assertEqual(second["written"], 0)


class EvaluationSnapshotPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.database = self.tmp / "snapshots.sqlite3"
        ensure_schema(self.database)

    def _snapshot(self):
        return evaluation_snapshot(
            [{"fixture_id": "fx-1", "kickoff_utc": KICKOFF}],
            scorer_version="openfooty-model-scoring-eval-v1",
            model_version="openfooty-weighted-model-scoring-v1",
            window_start_utc="2026-12-13T19:00:00Z",
            window_end_utc="2027-01-01T00:00:00Z",
        )

    def test_snapshot_persist_is_verified_and_idempotent(self):
        snapshot = self._snapshot()
        self.assertTrue(verify_snapshot(snapshot))
        self.assertEqual(persist_evaluation_snapshot(self.database, snapshot), "created")
        self.assertEqual(persist_evaluation_snapshot(self.database, snapshot), "exists")
        stored = load_evaluation_snapshots(self.database)
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0]["snapshot_sha256"], snapshot["snapshot_sha256"])

    def test_tampered_snapshot_is_refused(self):
        snapshot = self._snapshot()
        snapshot["fixture_rows"] = [{"fixture_id": "evil", "kickoff_utc": KICKOFF}]
        with self.assertRaises(ValueError):
            persist_evaluation_snapshot(self.database, snapshot)


if __name__ == "__main__":
    unittest.main()