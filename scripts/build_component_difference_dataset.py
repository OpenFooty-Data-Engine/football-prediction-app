#!/usr/bin/env python3
"""Build a chronological component-difference dataset from retained evidence.

The engine builds each team profile and strength-of-schedule feature as of one
hour before kickoff. The app scores those profiles with its own component
logic, then fits the frozen score-to-probability mapping. A result retrieved
after the forecast time, including the target fixture's own result, is excluded
from the profiles by the engine.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from probability_mapping_ordered import STAGE_LEAD_HOURS, STAGES


def _utc(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _stamp(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


V3_TERMS = (
    "recent_form",
    "goals_scored",
    "goals_conceded",
    "home_away",
    "strength_of_schedule",
    "tactical_playing_style",
    "tactical_defensive_structure",
    "tactical_attacking_approach",
    "tactical_compatibility",
    "player_availability",
)


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _outcome(home_score: int, away_score: int) -> str:
    if home_score > away_score:
        return "home"
    if home_score < away_score:
        return "away"
    return "draw"


def _previous_season(seasons: list[dict[str, str]], season_id: str) -> str | None:
    current = next((row for row in seasons if row["season_id"] == season_id), None)
    if current is None:
        return None
    candidates = [
        row for row in seasons
        if row["competition_id"] == current["competition_id"]
        and row["end_date"] < current["start_date"]
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda row: row["end_date"])["season_id"]


def build_rows(args: argparse.Namespace) -> list[dict[str, Any]]:
    sys.path.insert(0, str(Path(args.engine_src).resolve()))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from openfooty.prediction_evidence_package import (
        build_strength_of_schedule_evidence,
    )
    from openfooty.team_history_profiles import build_team_history_profile

    from engine import TACTICAL_WEIGHTS, component_difference, component_scores
    from prediction_evidence_consumer import _team_profile

    snapshot = Path(args.snapshot)
    data = snapshot / "processed"
    fixtures = _read_csv(data / "fixtures.csv")
    results = _read_csv(data / "results.csv")
    statistics = _read_csv(data / "match_statistics.csv")
    team_rows = _read_csv(data / "teams.csv")
    teams = {row["team_id"]: row["name"] for row in team_rows}
    seasons = _read_csv(data / "seasons.csv")
    results_by_fixture = {row["fixture_id"]: row for row in results}
    team_registry = json.loads((snapshot / "team-registry.json").read_text(encoding="utf-8"))
    fixture_registry = json.loads((snapshot / "fixture-registry.json").read_text(encoding="utf-8"))
    canonical_fixtures = {
        row["source_fixture_id"]: row["canonical_fixture_id"]
        for row in fixture_registry["canonical_fixtures"]
    }
    links = {
        (
            row["source_id"], row["source_team_id"],
            row["source_competition_id"], row["source_season_id"],
        ): row["canonical_team_id"]
        for row in team_registry["source_links"]
        if row.get("link_status") == "approved"
    }

    rows: list[dict[str, Any]] = []
    skipped = {"no_result": 0, "no_identity": 0, "incomplete": 0, "sos_missing": 0}
    for index, fixture in enumerate(fixtures, start=1):
        if fixture["status"] != "finished":
            continue
        result = results_by_fixture.get(fixture["fixture_id"])
        if result is None:
            skipped["no_result"] += 1
            continue
        season = fixture["season_id"]
        previous = _previous_season(seasons, season)
        home_name = teams.get(fixture["home_team_id"])
        away_name = teams.get(fixture["away_team_id"])
        home_id = links.get(("espn", fixture["home_team_id"], fixture["competition_id"], season))
        away_id = links.get(("espn", fixture["away_team_id"], fixture["competition_id"], season))
        if not (previous and home_name and away_name and home_id and away_id):
            skipped["no_identity"] += 1
            continue
        kickoff = _utc(f"{fixture['kickoff_date']}T{fixture['kickoff_time_local']}:00Z")
        predicted = kickoff - timedelta(hours=STAGE_LEAD_HOURS[args.stage])
        predicted_iso = _stamp(predicted)
        profile_home, _, _ = build_team_history_profile(
            canonical_team_id=home_id,
            team_name=home_name,
            source_id=fixture["source_id"],
            competition_id=fixture["competition_id"],
            season_id=season,
            selected_kickoff_utc=predicted_iso,
            fixtures=fixtures,
            results=results,
            statistics=statistics,
            teams=team_rows,
            team_registry=team_registry,
            history_season_ids=[season, previous],
        )
        profile_away, _, _ = build_team_history_profile(
            canonical_team_id=away_id,
            team_name=away_name,
            source_id=fixture["source_id"],
            competition_id=fixture["competition_id"],
            season_id=season,
            selected_kickoff_utc=predicted_iso,
            fixtures=fixtures,
            results=results,
            statistics=statistics,
            teams=team_rows,
            team_registry=team_registry,
            history_season_ids=[season, previous],
        )
        if not profile_home or not profile_away:
            skipped["incomplete"] += 1
            continue
        if profile_home["history_match_count"] < 10 or profile_away["history_match_count"] < 10:
            skipped["incomplete"] += 1
            continue
        response = {
            "fixture": {
                "competition_id": fixture["competition_id"],
                "season_id": season,
                "kickoff": {"kickoff_at_utc": _stamp(kickoff)},
                "canonical_identity": {
                    "fixture_id": canonical_fixtures[fixture["fixture_id"]],
                    "home_team_id": home_id,
                    "away_team_id": away_id,
                },
                "source_identity": {
                    "source_id": fixture["source_id"],
                    "source_fixture_id": fixture["fixture_id"],
                    "source_record_hash": fixture["record_hash"],
                },
                "provenance": {
                    "source_url": fixture["source_url"],
                    "retrieved_at_utc": fixture["retrieved_at_utc"],
                },
            },
        }
        sos, _, _, _ = build_strength_of_schedule_evidence(
            response,
            data_dir=data,
            team_registry_path=snapshot / "team-registry.json",
            now=predicted,
            as_of_utc=predicted_iso,
        )
        if not sos or not sos.get("home_team") or not sos.get("away_team"):
            skipped["sos_missing"] += 1
            continue
        home = _team_profile("home", profile_home, sos["home_team"])
        away = _team_profile("away", profile_away, sos["away_team"])
        difference = component_difference(home, away)
        scores = component_scores(home, away)
        home_parts = scores["home"]["tactical_subcomponents"]
        away_parts = scores["away"]["tactical_subcomponents"]
        features = {key: value for key, value in (difference.get("terms") or {}).items() if key != "tactical"}
        for key in ("playing_style", "defensive_structure", "attacking_approach", "tactical_compatibility"):
            home_value = home_parts.get(key)
            away_value = away_parts.get(key)
            features[f"tactical_{key}"] = (
                round(TACTICAL_WEIGHTS[key] * (float(home_value) - float(away_value)), 6)
                if home_value is not None and away_value is not None else None
            )
        missing = set(difference.get("missing_components") or [])
        if difference.get("difference") is None or missing - {"player_availability"}:
            skipped["incomplete"] += 1
            continue
        rows.append({
            "fixture_id": fixture["fixture_id"],
            "competition_id": fixture["competition_id"],
            "stage": args.stage,
            "kickoff_at": _stamp(kickoff),
            "predicted_at": predicted_iso,
            "season_id": season,
            "home_team": home_name,
            "away_team": away_name,
            "difference": round(float(difference["difference"]), 6),
            "terms": dict(difference.get("terms") or {}),
            "features": features,
            "outcome": _outcome(int(result["home_score"]), int(result["away_score"])),
            "home_score": int(result["home_score"]),
            "away_score": int(result["away_score"]),
            "result_retrieved_at": result.get("retrieved_at_utc"),
            "home_matches": profile_home["history_match_count"],
            "away_matches": profile_away["history_match_count"],
            "sos_complete": bool(
                sos["home_team"].get("opponent_ratings_complete")
                and sos["away_team"].get("opponent_ratings_complete")
            ),
        })
        if index % 50 == 0:
            print(f"processed {index} fixtures, kept {len(rows)}", file=sys.stderr)
    rows.sort(key=lambda row: row["kickoff_at"])
    print(json.dumps({"rows": len(rows), "skipped": skipped}, sort_keys=True), file=sys.stderr)
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", default="/tmp/espn_snapshot")
    parser.add_argument("--engine-src", default="/workspace/repos/engine/src")
    parser.add_argument("--output", default="/tmp/espn_snapshot/component-dataset.json")
    parser.add_argument("--mapping-output", default="/tmp/espn_snapshot/probability-mapping.json")
    parser.add_argument("--mapping-schema", choices=("v1", "v2", "ordered"), default="v1")
    parser.add_argument("--stage", choices=STAGES, default="h0")
    parser.add_argument("--mapping-dir", default="/tmp/espn_snapshot/mappings")
    parser.add_argument("--tactics-source", choices=("profile", "rule"), default="profile")
    parser.add_argument("--feature-set", choices=("component", "tactical"), default="component")
    parser.add_argument("--apply-package", default=None)
    parser.add_argument("--apply-predicted-at", default=None)
    parser.add_argument("--apply-output", default=None)
    args = parser.parse_args()
    if args.tactics_source == "rule":
        raise SystemExit("Rule-based tactics land in M5; use --tactics-source profile for now.")

    rows = build_rows(args)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(rows, indent=2), encoding="utf-8")

    if args.mapping_schema == "ordered":
        from probability_mapping_ordered import fit_ordered_mapping, save_ordered_mapping, stage_mapping_path
        mapping = fit_ordered_mapping(rows, stage=args.stage)
        mapping_path = save_ordered_mapping(mapping, stage_mapping_path(args.stage, args.mapping_dir))
    else:
        from probability_mapping import fit_probability_mapping, fit_probability_mapping_v2
        feature_terms = V3_TERMS if args.feature_set == "tactical" else None
        fit = fit_probability_mapping_v2 if args.mapping_schema == "v2" else fit_probability_mapping
        mapping = fit(rows, train_fraction=0.9, **({"feature_terms": feature_terms} if feature_terms else {}))
        mapping_path = Path(args.mapping_output)
        mapping_path.write_text(json.dumps(mapping, indent=2), encoding="utf-8")
    print(json.dumps({
        "rows": len(rows),
        "mapping_version": mapping["mapping_version"],
        "train_rows": mapping["training"]["train_rows"],
        "validation_rows": mapping["training"]["validation_rows"],
        "train_period": mapping["training"]["train_period"],
        "validation_period": mapping["training"]["validation_period"],
        "validation_metrics": mapping["training"]["metrics"].get("validation", mapping["training"]["metrics"].get("fitted")),
        "mapping_path": str(mapping_path),
    }, indent=2, sort_keys=True))

    if args.apply_package:
        from prediction_evidence_consumer import consume_prediction_evidence_package
        package = json.loads(Path(args.apply_package).read_text(encoding="utf-8"))
        record = consume_prediction_evidence_package(
            package,
            stage="early",
            predicted_at_utc=args.apply_predicted_at,
            probability_mapping=mapping,
        )
        if args.apply_output:
            Path(args.apply_output).write_text(json.dumps(record, indent=2), encoding="utf-8")
        print(json.dumps({
            "fixture_id": record["fixture_id"],
            "status": record["status"],
            "flags": record["flags"],
            "probabilities": record["probabilities"],
            "probability_sum": round(sum((record["probabilities"] or {}).values()), 9),
            "component_difference": (record["component_difference"] or {}).get("difference"),
        }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
