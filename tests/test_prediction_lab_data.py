import json
import tempfile
import unittest
from pathlib import Path

from prediction_evidence_consumer import consume_prediction_evidence_package
from prediction_lab_data import (
    component_rows,
    evaluation_summary,
    fixture_ids,
    latest_record,
    load_stage_records,
    mapping_summary,
    probability_change,
    probability_rows,
    readiness_summary,
    resolve_fixture_selection,
    snapshot_health,
    stage_history,
)
from prediction_stage_store import save_prediction_stage

FIXTURE = Path(__file__).parent / "fixtures" / "prediction_evidence_package_v1.json"


def _records() -> tuple[dict, dict]:
    package = json.loads(FIXTURE.read_text(encoding="utf-8"))
    early = consume_prediction_evidence_package(
        package, stage="early", predicted_at_utc="2026-12-01T00:00:00Z"
    )
    updated = consume_prediction_evidence_package(
        package, stage="updated", predicted_at_utc="2026-12-05T00:00:00Z"
    )
    return early, updated


def _rows() -> list[dict]:
    samples = [
        ("fx-1", "Arsenal", "Chelsea", 24.0, 2, 0),
        ("fx-2", "Everton", "Fulham", 1.0, 1, 1),
        ("fx-3", "Leeds", "Liverpool", -18.0, 0, 2),
        ("fx-4", "City", "Spurs", 15.0, 3, 1),
        ("fx-5", "Brighton", "Ipswich", -2.0, 1, 1),
        ("fx-6", "Wolves", "Villa", -22.0, 0, 2),
    ]
    return [
        {
            "fixture_id": fixture_id,
            "competition_id": "eng-pl",
            "season_id": "eng-pl:2025-26",
            "home_team": home,
            "away_team": away,
            "kickoff_at": f"2026-0{index + 1}-01T15:00:00Z",
            "predicted_at": f"2026-0{index + 1}-01T14:00:00Z",
            "difference": difference,
            "home_score": home_score,
            "away_score": away_score,
            "result_retrieved_at": f"2026-0{index + 1}-01T18:00:00Z",
        }
        for index, (fixture_id, home, away, difference, home_score, away_score) in enumerate(samples)
    ]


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
            self.assertEqual(len(probability_rows(early)), 3)
            self.assertTrue(component_rows(early))

    def test_missing_store_is_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(load_stage_records(Path(tmp) / "missing.sqlite3"), [])

    def test_snapshot_health_reads_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "snapshot-report.json").write_text(
                json.dumps(
                    {
                        "events": 10,
                        "completed": 9,
                        "scheduled": 1,
                        "statistic_rows": 100,
                        "summary_failures": [],
                        "target": {"home_team": "A", "away_team": "B"},
                    }
                ),
                encoding="utf-8",
            )
            health = snapshot_health(tmp)
            self.assertEqual(health["events"], 10)
            self.assertEqual(health["summary_failures"], 0)
            self.assertEqual(health["target"]["home_team"], "A")

    def test_mapping_summary_reads_frozen_mapping(self):
        summary = mapping_summary("data/probability-mapping-v1.json")
        self.assertEqual(summary["mapping_version"], "pm:v1:afe4b3f41f1a")
        self.assertEqual(summary["mapping_schema_version"], "probability-mapping-v1")
        self.assertTrue(summary["validation"])

    def test_evaluation_summary_scores_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            dataset = Path(tmp) / "rows.json"
            dataset.write_text(json.dumps(_rows()), encoding="utf-8")
            summary = evaluation_summary(dataset, "data/probability-mapping-v1.json")
            self.assertEqual(summary["rows"], 6)
            self.assertIn("accuracy_pct", summary["model"])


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


if __name__ == "__main__":
    unittest.main()
