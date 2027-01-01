"""Offline tests for the PostgreSQL prediction stage store."""
from __future__ import annotations

import unittest

import psycopg

from schema_migrations import forget_ensured_schemas
from prediction_feature_provenance import feature_provenance_fields
from prediction_stage_postgres import (
    load_prediction_stages,
    save_prediction_stage,
    verify_stage_chain,
)
from prediction_stage_store import (
    ImmutableStageConflict,
    PredictionStageStoreError,
    stage_record_digest,
)

DATABASE_URL = "postgresql://user:secret@db.example.com:5432/app"
KICKOFF = "2026-12-05T20:00:00Z"


def stage_record(
    stage: str = "early",
    *,
    predicted: str = "2026-12-01T00:00:00Z",
    kickoff: str = KICKOFF,
    fixture: str = "fx-1",
    **overrides,
) -> dict:
    record = {
        "fixture_id": fixture,
        "stage": stage,
        "predicted_at_utc": predicted,
        "model_version": "weighted-football-model-v1",
        "mapping_id": "pm:v1:test",
        "mapping_sha256": "a" * 64,
        "feature_schema_version": "openfooty-prediction-data-v2",
        "evidence_ids": ["source:fixture"],
        "status": "READY",
        "kickoff_at_utc": kickoff,
        "probabilities": {"home": 0.5, "draw": 0.3, "away": 0.2},
    }
    record.update(overrides)
    record.update(feature_provenance_fields(record))
    record["record_sha256"] = stage_record_digest(
        {key: value for key, value in record.items() if key != "record_sha256"}
    )
    return record


class _Cursor:
    def __init__(self, results, executed):
        self._results = list(results)
        self._executed = executed
        self._last = None

    def execute(self, sql, params=None):
        self._executed.append((sql, params))
        if not self._results:
            self._last = None
            return
        item = self._results.pop(0)
        if isinstance(item, Exception):
            raise item
        self._last = item

    def fetchall(self):
        return list(self._last or [])

    def fetchone(self):
        return self._last

    def close(self):
        pass


class _Connection:
    def __init__(self, results, executed, events):
        self._results = results
        self._executed = executed
        self._events = events

    def cursor(self):
        return _Cursor(self._results, self._executed)

    def commit(self):
        self._events.append("commit")

    def rollback(self):
        self._events.append("rollback")

    def close(self):
        self._events.append("close")


class Recorder:
    """Connector that replays scripted cursor results in order."""

    def __init__(self, results):
        self.results = results
        self.executed = []
        self.events = []

    def __call__(self, database_url):
        return _Connection(self.results, self.executed, self.events)

    def sql(self):
        return [statement for statement, _ in self.executed]


class SaveStageTests(unittest.TestCase):
    def setUp(self):
        forget_ensured_schemas()

    def test_new_stage_is_inserted_and_committed(self):
        recorder = Recorder([None, [], None])

        saved = save_prediction_stage(DATABASE_URL, stage_record(), connect=recorder)

        self.assertEqual(saved["stage"], "early")
        self.assertIn("commit", recorder.events)
        self.assertTrue(any("INSERT INTO prediction_stages" in sql for sql in recorder.sql()))

    def test_identical_resave_returns_the_stored_record_without_insert(self):
        existing = stage_record()
        recorder = Recorder([None, [(existing,)]])

        saved = save_prediction_stage(DATABASE_URL, stage_record(), connect=recorder)

        self.assertEqual(saved, existing)
        self.assertFalse(any("INSERT INTO prediction_stages" in sql for sql in recorder.sql()))

    def test_different_content_for_the_same_stage_is_rejected(self):
        existing = stage_record(probabilities={"home": 0.4, "draw": 0.3, "away": 0.3})
        recorder = Recorder([None, [(existing,)]])

        with self.assertRaises(ImmutableStageConflict):
            save_prediction_stage(DATABASE_URL, stage_record(), connect=recorder)

    def test_equivalent_kickoff_spellings_are_not_a_reschedule(self):
        existing = stage_record("early", kickoff="2026-12-05T20:00:00Z")
        recorder = Recorder([None, [(existing,)], None])

        saved = save_prediction_stage(
            DATABASE_URL,
            stage_record(
                "updated",
                predicted="2026-12-02T00:00:00Z",
                kickoff="2026-12-05T20:00:00+00:00",
            ),
            connect=recorder,
        )

        self.assertEqual(saved["stage"], "updated")

    def test_equivalent_spellings_order_chronologically_not_lexically(self):
        existing = stage_record("early", predicted="2026-12-01T12:00:00Z")
        recorder = Recorder([None, [(existing,)], None])

        saved = save_prediction_stage(
            DATABASE_URL,
            stage_record("updated", predicted="2026-12-01T12:30:00+00:00"),
            connect=recorder,
        )

        self.assertEqual(saved["stage"], "updated")

    def test_a_non_utc_offset_cannot_smuggle_in_an_earlier_stage(self):
        existing = stage_record("early", predicted="2026-12-01T12:30:00Z")
        recorder = Recorder([None, [(existing,)]])

        with self.assertRaises(ImmutableStageConflict):
            save_prediction_stage(
                DATABASE_URL,
                stage_record("updated", predicted="2026-12-01T13:00:00+01:00"),
                connect=recorder,
            )

    def test_earlier_stage_cannot_follow_a_later_stage(self):
        existing = stage_record("updated", predicted="2026-12-02T00:00:00Z")
        recorder = Recorder([None, [(existing,)]])

        with self.assertRaises(ImmutableStageConflict):
            save_prediction_stage(
                DATABASE_URL,
                stage_record("early", predicted="2026-12-03T00:00:00Z"),
                connect=recorder,
            )

    def test_new_stage_must_be_predicted_after_the_last_one(self):
        existing = stage_record("early", predicted="2026-12-02T00:00:00Z")
        recorder = Recorder([None, [(existing,)]])

        with self.assertRaises(ImmutableStageConflict):
            save_prediction_stage(
                DATABASE_URL,
                stage_record("updated", predicted="2026-12-02T00:00:00Z"),
                connect=recorder,
            )

    def test_kickoff_change_is_rejected(self):
        existing = stage_record()
        recorder = Recorder([None, [(existing,)]])

        with self.assertRaises(ImmutableStageConflict):
            save_prediction_stage(
                DATABASE_URL,
                stage_record(predicted="2026-12-02T00:00:00Z", kickoff="2026-12-06T20:00:00Z"),
                connect=recorder,
            )

    def test_unique_violation_with_the_same_digest_returns_the_stored_record(self):
        new = stage_record()
        recorder = Recorder([None, [], psycopg.errors.UniqueViolation("duplicate"), (new["record_sha256"], new)])

        saved = save_prediction_stage(DATABASE_URL, new, connect=recorder)

        self.assertEqual(saved, new)
        self.assertIn("rollback", recorder.events)

    def test_unique_violation_with_a_different_digest_is_a_conflict(self):
        stored = stage_record(probabilities={"home": 0.4, "draw": 0.3, "away": 0.3})
        recorder = Recorder([None, [], psycopg.errors.UniqueViolation("duplicate"), ("other", stored)])

        with self.assertRaises(ImmutableStageConflict):
            save_prediction_stage(DATABASE_URL, stage_record(), connect=recorder)

    def test_invalid_record_is_rejected_before_connecting(self):
        recorder = Recorder([])
        broken = stage_record()
        broken["record_sha256"] = "0" * 64

        with self.assertRaises(PredictionStageStoreError):
            save_prediction_stage(DATABASE_URL, broken, connect=recorder)

        self.assertEqual(recorder.executed, [])


class SchemaEnsureGateTests(unittest.TestCase):
    """The create-if-needed DDL must not run on every save."""

    def setUp(self):
        forget_ensured_schemas()

    def test_the_table_is_created_once_per_target(self):
        first = Recorder([None, [], None])
        second = Recorder([[], None])

        save_prediction_stage(DATABASE_URL, stage_record("early"), connect=first)
        save_prediction_stage(DATABASE_URL, stage_record("updated"), connect=second)

        self.assertTrue(any("CREATE TABLE" in sql for sql in first.sql()))
        self.assertFalse(any("CREATE TABLE" in sql for sql in second.sql()))

    def test_another_target_gets_its_own_create(self):
        recorder = Recorder([None, [], None, None, [], None])

        save_prediction_stage(DATABASE_URL, stage_record("early"), connect=recorder)
        save_prediction_stage(
            "postgresql://other.example/db", stage_record("updated"), connect=recorder
        )

        creates = [sql for sql in recorder.sql() if "CREATE TABLE" in sql]
        self.assertEqual(len(creates), 2)


class LoadStageTests(unittest.TestCase):
    def test_load_returns_records_in_stored_order(self):
        early = stage_record("early")
        updated = stage_record("updated", predicted="2026-12-02T00:00:00Z")
        recorder = Recorder([[(early,), (updated,)]])

        records = load_prediction_stages(DATABASE_URL, connect=recorder)

        self.assertEqual([record["stage"] for record in records], ["early", "updated"])
        self.assertIn("SELECT record_json", recorder.sql()[0])

    def test_load_filters_by_fixture(self):
        recorder = Recorder([[(stage_record(),)]])

        load_prediction_stages(DATABASE_URL, fixture_id="fx-1", connect=recorder)

        self.assertIn("WHERE fixture_id = %s", recorder.sql()[0])
        self.assertEqual(recorder.executed[0][1], ("fx-1",))

    def test_missing_table_returns_an_empty_history(self):
        recorder = Recorder([psycopg.errors.UndefinedTable("missing")])

        records = load_prediction_stages(DATABASE_URL, connect=recorder)

        self.assertEqual(records, [])
        self.assertIn("rollback", recorder.events)


class VerifyChainTests(unittest.TestCase):
    def test_chain_reports_saved_stages(self):
        early = stage_record("early")
        updated = stage_record("updated", predicted="2026-12-02T00:00:00Z")
        recorder = Recorder([[(early,), (updated,)]])

        chain = verify_stage_chain(DATABASE_URL, fixture_id="fx-1", connect=recorder)

        self.assertEqual(chain["stages"], ["early", "updated"])
        self.assertTrue(chain["immutable"])

    def test_duplicate_stages_are_rejected(self):
        early = stage_record("early")
        recorder = Recorder([[(early,), (early,)]])

        with self.assertRaises(PredictionStageStoreError):
            verify_stage_chain(DATABASE_URL, fixture_id="fx-1", connect=recorder)


if __name__ == "__main__":
    unittest.main()
