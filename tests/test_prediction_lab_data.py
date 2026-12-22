import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import prediction_lab_data
from prediction_evidence_consumer import consume_prediction_evidence_package
from prediction_lab_data import (
    component_rows,
    fixture_ids,
    latest_record,
    ledger_evaluation,
    load_stage_records,
    mapping_summary,
    probability_change,
    probability_rows,
    provenance_summary,
    readiness_preflight,
    readiness_summary,
    resolve_fixture_selection,
    resolve_stage_to_ledger,
    stage_health,
    stage_history,
    stage_summary,
)
from prediction_stage_store import save_prediction_stage, stage_record_digest

FIXTURE = Path(__file__).parent / "fixtures" / "prediction_evidence_package_v1.json"


def _records() -> tuple[dict, dict]:
    package = json.loads(FIXTURE.read_text(encoding="utf-8"))
    response = package["response_v2"]
    response["prediction_action_ready"] = True
    response["model_readiness"] = {
        "status": "approved",
        "approved_evidence_ref": "test-only:approved-model-input-contract",
        "blockers": [],
    }
    body = {key: value for key, value in package.items() if key != "package_sha256"}
    package["package_sha256"] = hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    early = consume_prediction_evidence_package(
        package, stage="early", predicted_at_utc="2026-12-01T00:00:00Z"
    )
    updated = consume_prediction_evidence_package(
        package, stage="updated", predicted_at_utc="2026-12-05T00:00:00Z"
    )
    return early, updated


def _restamp(record: dict, predicted: str) -> dict:
    copy = dict(record)
    copy["predicted_at_utc"] = predicted
    copy["record_sha256"] = stage_record_digest(
        {key: value for key, value in copy.items() if key != "record_sha256"}
    )
    return copy


class LabOrderingTests(unittest.TestCase):
    """The Lab must order stages by instant, not by the text of the timestamp."""

    def test_a_valid_chain_written_with_an_offset_is_not_reported_invalid(self):
        early, updated = _records()
        early = _restamp(early, "2026-12-01T13:00:00+01:00")  # 12:00 UTC
        updated = _restamp(updated, "2026-12-05T00:00:00Z")

        summary = stage_summary([updated, early])  # out of text order on purpose

        fixture = summary["fixtures"][0]
        self.assertEqual(fixture["chain_status"], "ok", msg=fixture.get("error"))

    def test_latest_record_follows_time_not_input_position(self):
        early, updated = _records()
        early = _restamp(early, "2026-12-01T13:00:00+01:00")

        self.assertEqual(
            latest_record([updated, early], early["fixture_id"])["stage"], "updated"
        )
        self.assertEqual(
            latest_record([early, updated], early["fixture_id"])["stage"], "updated"
        )


class SqliteReadPathTests(unittest.TestCase):
    def test_a_missing_table_is_an_empty_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "empty.sqlite3"
            sqlite3.connect(store).close()

            self.assertEqual(load_stage_records(store), [])

    def test_a_missing_file_is_an_empty_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(load_stage_records(Path(tmp) / "absent.sqlite3"), [])

    def test_the_store_is_opened_read_only(self):
        early, _ = _records()
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "stages.sqlite3"
            save_prediction_stage(store, early)
            calls = []
            real_connect = sqlite3.connect

            def spy(target, *args, **kwargs):
                calls.append((str(target), kwargs))
                return real_connect(target, *args, **kwargs)

            with mock.patch("prediction_lab_data.sqlite3.connect", side_effect=spy):
                load_stage_records(store)

            self.assertTrue(calls)
            self.assertIn("mode=ro", calls[0][0])
            self.assertTrue(calls[0][1].get("uri"))


class PredictionLabDataTests(unittest.TestCase):
    def test_stage_records_and_history(self):
        early, updated = _records()
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "stages.sqlite3"
            save_prediction_stage(store, early)
            save_prediction_stage(store, updated)

            records = load_stage_records(store)
            self.assertEqual([record["stage"] for record in records], ["early", "updated"])
            fixture_id = early["fixture_id"]
            self.assertEqual(fixture_ids(records), [fixture_id])
            self.assertEqual(latest_record(records, fixture_id)["stage"], "updated")

            changes = probability_change(stage_history(records, fixture_id))
            self.assertEqual(len(changes), 1)
            self.assertEqual(changes[0]["from_stage"], "early")
            self.assertEqual(changes[0]["to_stage"], "updated")

            summary = readiness_summary(early)
            self.assertIn("status", summary)
            preflight = readiness_preflight(early)
            self.assertIn("gates", preflight)
            self.assertEqual(preflight["status"], early["status"])
            provenance = provenance_summary(early)
            self.assertEqual(provenance["mapping_id"], early["mapping_id"])
            self.assertEqual(provenance["feature_schema_version"], early["feature_schema_version"])
            self.assertTrue(provenance["evidence_ids"])
            self.assertEqual(len(probability_rows(early)), 3)
            self.assertTrue(component_rows(early))

    def test_provenance_summary_keeps_legacy_missing_hash_unknown(self):
        record = provenance_summary({"model_version": "V1", "mapping_id": "legacy"})
        self.assertIsNone(record["mapping_sha256"])

    def test_readiness_preflight_keeps_same_named_blocker_and_fixture_check(self):
        record = {
            "status": "BLOCKED",
            "blockers": ["fixture_identity"],
            "prediction_input_quality": {
                "fixture_checks": [
                    {
                        "check": "fixture_identity",
                        "status": "blocked",
                        "detail": "fixture identity is incomplete",
                    }
                ]
            },
        }
        gates = readiness_preflight(record)["gates"]
        self.assertEqual(
            [(gate["gate"], gate["status"]) for gate in gates],
            [("fixture_identity", "blocked"), ("fixture_identity", "blocked")],
        )

    def test_missing_store_is_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(load_stage_records(Path(tmp) / "missing.sqlite3"), [])

    def test_mapping_summary_reads_frozen_mapping(self):
        summary = mapping_summary("data/probability-mapping-v1.json")
        self.assertEqual(summary["mapping_version"], "pm:v1:afe4b3f41f1a")
        self.assertEqual(summary["mapping_schema_version"], "probability-mapping-v1")
        self.assertEqual(len(summary["mapping_sha256"]), 64)
        self.assertTrue(summary["validation"])

    def test_snapshot_health_reads_report(self):
        """The retired snapshot reader is replaced by the stage health report."""
        records = [
            {
                "fixture_id": f"fx-{index}",
                "stage": "early",
                "predicted_at_utc": f"2026-12-{index + 1:02d}T00:00:00Z",
                "kickoff_at_utc": "2026-12-20T15:00:00Z",
                "home_team": "A" if index == 9 else "B",
                "away_team": "C",
            }
            for index in range(10)
        ]

        health = stage_health(records)

        self.assertEqual(health["events"], 10)
        self.assertEqual(health["summary_failures"], 0)
        self.assertEqual(health["target"]["home_team"], "A")

    def test_evaluation_summary_scores_rows(self):
        rows = [{"record_id": f"row-{index}"} for index in range(6)]

        def evaluator(items):
            return {"records_total": len(items), "model": {"accuracy_pct": 50.0}}

        summary = ledger_evaluation(
            "postgresql://example",
            ledger_loader=lambda _: rows,
            evaluator=evaluator,
        )

        self.assertEqual(summary["rows"], 6)
        self.assertIn("accuracy_pct", summary["model"])

    def test_ledger_evaluation_uses_the_loader_and_evaluator(self):
        loaded = []
        evaluated = []

        def loader(database_url):
            loaded.append(database_url)
            return [{"record_id": "row-1"}]

        def evaluator(rows):
            evaluated.append(rows)
            return {"records_total": len(rows), "model": {"matches": 0}}

        result = ledger_evaluation(
            "postgresql://example",
            ledger_loader=loader,
            evaluator=evaluator,
        )

        self.assertEqual(loaded, ["postgresql://example"])
        self.assertEqual(evaluated, [[{"record_id": "row-1"}]])
        self.assertEqual(result["records_total"], 1)

    def test_ledger_evaluation_requires_a_database_url(self):
        with self.assertRaises(ValueError):
            ledger_evaluation("")

    def test_stage_summary_reports_latest_stage_and_chain(self):
        early, updated = _records()
        summary = stage_summary([early, updated], database_url="postgresql://example")

        self.assertEqual(summary["stage_count"], 2)
        self.assertEqual(summary["fixture_count"], 1)
        self.assertEqual(summary["latest_stage_at_utc"], updated["predicted_at_utc"])
        self.assertEqual(summary["chain_status"], "ok")
        self.assertEqual(summary["fixtures"][0]["latest_stage"], "updated")
        self.assertEqual(summary["fixtures"][0]["chain_status"], "ok")

    def test_stage_summary_flags_a_duplicate_stage_chain(self):
        early, _ = _records()
        duplicate = dict(early)
        duplicate["predicted_at_utc"] = "2026-12-02T00:00:00Z"
        summary = stage_summary([early, duplicate])

        self.assertEqual(summary["chain_status"], "invalid")
        self.assertEqual(summary["fixtures"][0]["chain_status"], "invalid")
        self.assertIn("Duplicate stage", summary["fixtures"][0]["chain_error"])

    def test_resolve_stage_to_ledger_uses_uuid_and_stage(self):
        early, updated = _records()
        ledger = [
            {"fixture_id": early["fixture_id"], "stage": "early", "record_id": "row-1"},
            {"fixture_id": updated["fixture_id"], "stage": "updated", "record_id": "row-2"},
        ]

        self.assertEqual(resolve_stage_to_ledger(updated, ledger)["record_id"], "row-2")
        self.assertIsNone(resolve_stage_to_ledger({"fixture_id": "missing", "stage": "early"}, ledger))


class StageHistorySourceTests(unittest.TestCase):
    def test_postgres_is_used_when_a_database_url_is_configured(self):
        loaded_urls = []
        records = [
            {"fixture_id": "fx-1", "predicted_at_utc": "2026-12-02T00:00:00Z"},
            {"fixture_id": "fx-1", "predicted_at_utc": "2026-12-01T00:00:00Z"},
        ]

        def loader(database_url):
            loaded_urls.append(database_url)
            return records

        history = load_stage_records(
            database_url="postgresql://example", postgres_loader=loader
        )

        self.assertEqual(loaded_urls, ["postgresql://example"])
        self.assertEqual(
            [record["predicted_at_utc"] for record in history],
            ["2026-12-01T00:00:00Z", "2026-12-02T00:00:00Z"],
        )

    def test_missing_source_returns_an_empty_history(self):
        self.assertEqual(load_stage_records(), [])


class FixtureSelectionTests(unittest.TestCase):
    def test_requested_fixture_is_kept_when_it_exists(self):
        self.assertEqual(resolve_fixture_selection(["a", "b"], "b"), "b")

    def test_unknown_fixture_falls_back_to_the_first(self):
        self.assertEqual(resolve_fixture_selection(["a", "b"], "missing"), "a")

    def test_missing_request_falls_back_to_the_first(self):
        self.assertEqual(resolve_fixture_selection(["a", "b"], None), "a")
        self.assertEqual(resolve_fixture_selection(["a", "b"], ""), "a")

    def test_empty_catalogue_returns_an_empty_selection(self):
        self.assertEqual(resolve_fixture_selection([], "a"), "")


class DatabaseUrlResolutionTests(unittest.TestCase):
    def test_the_app_secret_is_used_when_the_lab_specific_one_is_absent(self):
        self.assertEqual(
            prediction_lab_data.resolve_database_url(
                "", "postgresql://readonly@host/db"
            ),
            "postgresql://readonly@host/db",
        )

    def test_the_lab_specific_secret_wins_when_both_are_set(self):
        self.assertEqual(
            prediction_lab_data.resolve_database_url(
                "postgresql://lab@host/db", "postgresql://app@host/db"
            ),
            "postgresql://lab@host/db",
        )

    def test_whitespace_is_not_a_configured_database(self):
        self.assertEqual(prediction_lab_data.resolve_database_url("   ", None, ""), "")


class ValidationPeriodTests(unittest.TestCase):
    def test_a_period_is_rendered_as_its_dates(self):
        self.assertEqual(
            prediction_lab_data.period_text(
                {"start": "2026-11-27T20:00:00Z", "end": "2026-12-13T19:00:00Z"}
            ),
            "2026-11-27 to 2026-12-13",
        )

    def test_an_absent_period_says_so_instead_of_rendering_blank(self):
        for period in (None, {}, {"start": "2026-11-27T20:00:00Z"}, "2026-11-27"):
            self.assertEqual(
                prediction_lab_data.period_text(period), "period not recorded"
            )


class MappingSampleTests(unittest.TestCase):
    def test_the_summary_carries_the_sample_size_and_period(self):
        summary = prediction_lab_data.mapping_summary(
            prediction_lab_data.DEFAULT_MAPPING_PATH
        )
        self.assertEqual(summary["validation_rows"], 39)
        self.assertEqual(summary["train_rows"], 352)
        self.assertEqual(
            prediction_lab_data.period_text(summary["validation_period"]),
            "2026-11-27 to 2026-12-13",
        )

if __name__ == "__main__":
    unittest.main()
