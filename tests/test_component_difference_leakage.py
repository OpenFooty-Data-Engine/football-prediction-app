"""Leakage guard for the historical component-difference dataset builder."""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "build_component_difference_dataset.py"
SPEC = importlib.util.spec_from_file_location("build_component_difference_dataset", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)

ENGINE_SRC = Path(__file__).resolve().parents[2] / "OpenFooty-Data-Engine" / "src"
TEAM_COUNT = 20
SOURCE = "history-test"
COMPETITION = "eng-pl"
SEASON = "eng-pl:2026-27"
NOW = "2026-08-01T00:00:00Z"
IDENTITY_REGISTRY_VERSION = "openfooty-team-identity-registry-v1"
FIXTURE_IDENTITY_REGISTRY_VERSION = "openfooty-fixture-identity-registry-v1"


def _team_id(index: int) -> str:
    return f"10000000-0000-4000-8000-{index:012d}"


def _rounds() -> list[list[tuple[int, int]]]:
    teams = list(range(TEAM_COUNT))
    rounds = []
    for _ in range(TEAM_COUNT - 1):
        rounds.append([(teams[index], teams[TEAM_COUNT - 1 - index]) for index in range(TEAM_COUNT // 2)])
        teams = [teams[0], teams[-1], *teams[1:-1]]
    rounds.append([(away, home) for home, away in rounds[0]])
    return rounds


def _write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _snapshot(root: Path) -> None:
    data = root / "processed"
    data.mkdir()
    fixtures, results, statistics = [], [], []
    fixture_fields = [
        "source_id", "fixture_id", "record_hash", "source_record_id",
        "competition_id", "season_id", "home_team_id", "away_team_id",
        "kickoff_date", "kickoff_time_local", "kickoff_timezone", "status",
        "source_url", "retrieved_at_utc", "parser_version",
    ]
    result_fields = [
        "source_id", "fixture_id", "home_score", "away_score", "result_status",
        "source_url", "retrieved_at_utc", "parser_version", "source_record_id",
        "record_hash",
    ]
    statistic_fields = [
        "source_id", "fixture_id", "team_id", "statistic", "value",
        "source_url", "retrieved_at_utc", "parser_version", "source_record_id",
        "record_hash",
    ]
    start = datetime(2026, 8, 15, 15, 0, tzinfo=timezone.utc)
    for round_index, pairs in enumerate(_rounds()):
        kickoff = start + timedelta(days=3 * round_index)
        retrieved = (kickoff - timedelta(hours=2)).isoformat(timespec="seconds").replace("+00:00", "Z")
        for home, away in pairs:
            fixture_id = f"past-{round_index:02d}-{home:02d}-{away:02d}"
            record_hash = hashlib.sha256(fixture_id.encode()).hexdigest()
            fixtures.append({
                "source_id": SOURCE,
                "fixture_id": fixture_id,
                "record_hash": record_hash,
                "source_record_id": f"source-{fixture_id}",
                "competition_id": COMPETITION,
                "season_id": SEASON,
                "home_team_id": f"t{home:02d}",
                "away_team_id": f"t{away:02d}",
                "kickoff_date": kickoff.date().isoformat(),
                "kickoff_time_local": "15:00",
                "kickoff_timezone": "Europe/London",
                "status": "finished",
                "source_url": f"https://example.org/fixture/{fixture_id}",
                "retrieved_at_utc": retrieved,
                "parser_version": "1.0",
            })
            results.append({
                "source_id": SOURCE,
                "fixture_id": fixture_id,
                "home_score": str((home + round_index) % 4),
                "away_score": str((away + round_index) % 3),
                "result_status": "final",
                "source_url": f"https://example.org/result/{fixture_id}",
                "retrieved_at_utc": retrieved,
                "parser_version": "1.0",
                "source_record_id": f"result-{fixture_id}",
                "record_hash": hashlib.sha256(f"result-{fixture_id}".encode()).hexdigest(),
            })
            for team_index in (home, away):
                for stat_name, value in (
                    ("shots", 10 + (team_index + round_index) % 8),
                    ("shots_on_target", 3 + (team_index + round_index) % 4),
                ):
                    statistics.append({
                        "source_id": SOURCE,
                        "fixture_id": fixture_id,
                        "team_id": f"t{team_index:02d}",
                        "statistic": stat_name,
                        "value": str(value),
                        "source_url": f"https://example.org/stats/{fixture_id}",
                        "retrieved_at_utc": retrieved,
                        "parser_version": "1.0",
                        "source_record_id": f"stat-{fixture_id}-{team_index}-{stat_name}",
                        "record_hash": hashlib.sha256(
                            f"stat-{fixture_id}-{team_index}-{stat_name}".encode()
                        ).hexdigest(),
                    })

    _write_csv(data / "fixtures.csv", fixtures, fixture_fields)
    _write_csv(data / "results.csv", results, result_fields)
    _write_csv(data / "match_statistics.csv", statistics, statistic_fields)
    _write_csv(
        data / "teams.csv",
        [{"team_id": f"t{index:02d}", "name": f"Team {index:02d}"} for index in range(TEAM_COUNT)],
        ["team_id", "name"],
    )
    _write_csv(
        data / "seasons.csv",
        [
            {"competition_id": COMPETITION, "season_id": "2025-26", "start_date": "2025-08-01", "end_date": "2026-05-31"},
            {"competition_id": COMPETITION, "season_id": SEASON, "start_date": "2026-08-01", "end_date": "2027-05-31"},
        ],
        ["competition_id", "season_id", "start_date", "end_date"],
    )

    def team(index: int) -> dict:
        return {
            "canonical_team_id": _team_id(index),
            "canonical_name": f"Team {index:02d}",
            "identity_status": "evidence_reviewed",
            "created_at_utc": NOW,
            "created_by": "test",
            "identity_evidence_refs": ["team:evidence"],
            "reviewed_at_utc": NOW,
            "reviewer_id": "reviewer",
            "country_alpha2": "GB",
            "association_scope": "England",
            "gender": "men",
            "age_group": "senior",
            "team_scope": "first_team",
            "canonical_club_id": None,
        }

    def link(index: int) -> dict:
        return {
            "link_id": f"30000000-0000-4000-8000-{index:012d}",
            "source_id": SOURCE,
            "source_team_id": f"t{index:02d}",
            "source_competition_id": COMPETITION,
            "source_season_id": SEASON,
            "canonical_team_id": _team_id(index),
            "observed_team_name": f"Team {index:02d}",
            "link_status": "approved",
            "decision_basis": "test evidence",
            "evidence_refs": ["link:evidence"],
            "created_at_utc": NOW,
            "created_by": "test",
            "reviewer_id": "reviewer",
            "decided_at_utc": NOW,
        }

    (root / "team-registry.json").write_text(
        json.dumps({
            "registry_version": IDENTITY_REGISTRY_VERSION,
            "generated_at_utc": NOW,
            "canonical_teams": [team(index) for index in range(TEAM_COUNT)],
            "source_links": [link(index) for index in range(TEAM_COUNT)],
            "alias_evidence": [],
            "team_competition_memberships": [],
            "identity_events": [],
        }),
        encoding="utf-8",
    )
    (root / "fixture-registry.json").write_text(
        json.dumps({
            "registry_version": FIXTURE_IDENTITY_REGISTRY_VERSION,
            "generated_at_utc": NOW,
            "canonical_fixtures": [
                {
                    "canonical_fixture_id": f"fixture-{row['fixture_id']}",
                    "source_id": SOURCE,
                    "source_fixture_id": row["fixture_id"],
                    "source_record_hash": row["record_hash"],
                    "competition_id": COMPETITION,
                    "season_id": SEASON,
                    "home_canonical_team_id": _team_id(int(row["home_team_id"][1:])),
                    "away_canonical_team_id": _team_id(int(row["away_team_id"][1:])),
                    "identity_status": "evidence_reviewed",
                    "evidence_refs": ["fixture:evidence"],
                    "created_at_utc": NOW,
                    "created_by": "test",
                    "reviewer_id": "reviewer",
                    "reviewed_at_utc": NOW,
                }
                for row in fixtures
            ],
        }),
        encoding="utf-8",
    )


def _args(root: Path) -> argparse.Namespace:
    return argparse.Namespace(
        snapshot=str(root),
        engine_src=str(ENGINE_SRC),
        stage="h0",
        tactics_source="rule",
        output=str(root / "dataset.json"),
        dataset_dir=str(root / "datasets"),
        mapping_output=str(root / "mapping.json"),
        mapping_schema="ordered",
        all_stages=False,
        mapping_dir=str(root / "mappings"),
        feature_set="tactical",
        apply_package=None,
        apply_predicted_at=None,
        apply_output=None,
    )


class ComponentDifferenceLeakageTests(unittest.TestCase):
    @unittest.skipUnless(ENGINE_SRC.is_dir(), "Engine checkout is not available beside the App.")
    def test_later_result_swap_does_not_change_earlier_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _snapshot(root)
            args = _args(root)
            baseline = MODULE.build_rows(args)
            self.assertTrue(baseline)

            last_kickoff = max(row["kickoff_at"] for row in baseline)
            last_fixture = next(row for row in baseline if row["kickoff_at"] == last_kickoff)

            results_path = root / "processed" / "results.csv"
            with results_path.open(encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))
            fields = list(rows[0])
            for row in rows:
                if row["fixture_id"] == last_fixture["fixture_id"]:
                    row["home_score"] = "9"
                    row["away_score"] = "0"
            _write_csv(results_path, rows, fields)

            mutated = MODULE.build_rows(args)
            before = {
                row["fixture_id"]: row for row in baseline if row["kickoff_at"] < last_kickoff
            }
            after = {
                row["fixture_id"]: row for row in mutated if row["kickoff_at"] < last_kickoff
            }
            self.assertTrue(before)
            self.assertEqual(before, after)

            mutated_last = next(row for row in mutated if row["fixture_id"] == last_fixture["fixture_id"])
            self.assertNotEqual(mutated_last, last_fixture)


if __name__ == "__main__":
    unittest.main()
