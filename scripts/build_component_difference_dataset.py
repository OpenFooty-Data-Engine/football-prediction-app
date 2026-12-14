#!/usr/bin/env python3
"""Build a chronological component-difference dataset from retained evidence.

The engine builds each team profile and strength-of-schedule feature as of the
selected stage's lead time (T-7, T-2 or T-1 hour). The app scores those profiles
with its own component logic, then fits the frozen score-to-probability mapping.
A result retrieved after the forecast time, including the target fixture's own
result, is excluded from the profiles by the engine. With
``--tactics-source rule`` the builder also ranks the whole division on as-of
shot statistics before scoring the fixture.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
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

TACTICAL_FEATURE_NAMES = {
    "playing_style": "tactical_playing_style",
    "defensive_structure": "tactical_defensive_structure",
    "attacking_approach": "tactical_attacking_approach",
    "tactical_compatibility": "tactical_compatibility",
}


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


_SOT_STAT_ALIASES = (
    "shots on goal",
    "shots on target",
    "shots_on_target",
    "shots_on_goal",
    "sot",
)
_SHOT_STAT_ALIASES = ("total shots", "total_shots", "shots", "shot")
TACTICAL_MIN_MATCHES = 3


def _stat_key(value: object) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").casefold())


def _stat_value(statistics: object, aliases: tuple[str, ...]) -> float | None:
    if not isinstance(statistics, dict):
        return None
    lookup = {_stat_key(key): value for key, value in statistics.items()}
    for alias in aliases:
        key = _stat_key(alias)
        if key not in lookup:
            continue
        try:
            value = float(lookup[key])
        except (TypeError, ValueError):
            return None
        return value if math.isfinite(value) and value >= 0 else None
    return None


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 6) if values else None


def _tactical_rates(
    profile: dict[str, Any],
    matches_by_team_fixture: dict[tuple[str, str], dict[str, Any]],
) -> dict[str, float | None]:
    """Build one team's as-of rates from its verified recent matches."""
    sot_for: list[float] = []
    sot_against: list[float] = []
    shots_for: list[float] = []
    shots_against: list[float] = []
    for match in profile.get("recent_matches") or []:
        statistics = match.get("statistics") or {}
        for_value = _stat_value(statistics, _SOT_STAT_ALIASES)
        shots_for_value = _stat_value(statistics, _SHOT_STAT_ALIASES)
        opponent_id = match.get("canonical_opponent_id")
        opponent_match = matches_by_team_fixture.get(
            (str(opponent_id), str(match.get("source_fixture_id")))
        ) or {}
        opponent_statistics = opponent_match.get("statistics") or {}
        against_value = _stat_value(opponent_statistics, _SOT_STAT_ALIASES)
        shots_against_value = _stat_value(opponent_statistics, _SHOT_STAT_ALIASES)
        if for_value is not None:
            sot_for.append(for_value)
        if against_value is not None:
            sot_against.append(against_value)
        if shots_for_value is not None:
            shots_for.append(shots_for_value)
        if shots_against_value is not None:
            shots_against.append(shots_against_value)

    shots_for_mean = _mean(shots_for)
    shots_against_mean = _mean(shots_against)
    rates: dict[str, float | None] = {
        "shots_on_target_for_per_match": _mean(sot_for),
        "shots_on_target_against_per_match": _mean(sot_against),
        "shots_for_per_match": shots_for_mean,
        "shots_against_per_match": shots_against_mean,
        "shot_share": None,
    }
    if shots_for_mean is not None and shots_against_mean is not None:
        total = shots_for_mean + shots_against_mean
        rates["shot_share"] = round(shots_for_mean / total, 6) if total > 0 else None
    return rates


def build_rows(args: argparse.Namespace, *, stage: str | None = None) -> list[dict[str, Any]]:
    stage = stage or args.stage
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
        home_id = links.get((fixture["source_id"], fixture["home_team_id"], fixture["competition_id"], season))
        away_id = links.get((fixture["source_id"], fixture["away_team_id"], fixture["competition_id"], season))
        if not (previous and home_name and away_name and home_id and away_id):
            skipped["no_identity"] += 1
            continue
        kickoff = _utc(f"{fixture['kickoff_date']}T{fixture['kickoff_time_local']}:00Z")
        predicted = kickoff - timedelta(hours=STAGE_LEAD_HOURS[stage])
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
        if args.tactics_source == "rule":
            from openfooty.tactical_rule_score import (
                build_rule_scored_tactics,
                v3_tactics_block,
            )

            division = {
                canonical_id: teams.get(source_team_id) or source_team_id
                for source_team_id in {row["team_id"] for row in team_rows}
                if (canonical_id := links.get(
                    (
                        fixture["source_id"],
                        source_team_id,
                        fixture["competition_id"],
                        season,
                    )
                ))
            }
            division[home_id] = home_name
            division[away_id] = away_name
            profiles = {home_id: profile_home, away_id: profile_away}
            for canonical_id, team_name in division.items():
                if canonical_id in profiles:
                    continue
                team_profile, _, _ = build_team_history_profile(
                    canonical_team_id=canonical_id,
                    team_name=team_name,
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
                if team_profile:
                    profiles[canonical_id] = team_profile
            matches_by_team_fixture = {
                (canonical_id, str(match.get("source_fixture_id"))): match
                for canonical_id, team_profile in profiles.items()
                for match in team_profile.get("recent_matches") or []
            }
            team_rates = {
                canonical_id: _tactical_rates(team_profile, matches_by_team_fixture)
                for canonical_id, team_profile in profiles.items()
                if int(team_profile.get("history_match_count") or 0) >= TACTICAL_MIN_MATCHES
            }
            assessment = build_rule_scored_tactics(
                home_team_id=home_id,
                away_team_id=away_id,
                team_rates=team_rates,
                matches_reviewed=min(
                    profile_home["history_match_count"],
                    profile_away["history_match_count"],
                ),
            )
            profile_home["tactics"] = v3_tactics_block(assessment, "home")
            profile_away["tactics"] = v3_tactics_block(assessment, "away")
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
            features[TACTICAL_FEATURE_NAMES[key]] = (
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
            "stage": stage,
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


STAGE_TO_PUBLIC = {"h7": "early", "h2": "updated", "h0": "final"}


def _summary(rows: list[dict[str, Any]], mapping: dict[str, Any], mapping_path: Path) -> dict[str, Any]:
    return {
        "rows": len(rows),
        "mapping_version": mapping["mapping_version"],
        "train_rows": mapping["training"]["train_rows"],
        "validation_rows": mapping["training"]["validation_rows"],
        "train_period": mapping["training"]["train_period"],
        "validation_period": mapping["training"]["validation_period"],
        "validation_metrics": mapping["training"]["metrics"].get(
            "validation", mapping["training"]["metrics"].get("fitted")
        ),
        "mapping_path": str(mapping_path),
    }


def _fit_and_save(rows: list[dict[str, Any]], args: argparse.Namespace, stage: str) -> tuple[dict[str, Any], Path]:
    if args.mapping_schema == "ordered":
        from probability_mapping_ordered import (
            fit_ordered_mapping,
            save_ordered_mapping,
            stage_mapping_path,
        )

        mapping = fit_ordered_mapping(rows, stage=stage)
        mapping_path = save_ordered_mapping(mapping, stage_mapping_path(stage, args.mapping_dir))
        return mapping, mapping_path

    from probability_mapping import fit_probability_mapping, fit_probability_mapping_v2

    feature_terms = V3_TERMS if args.feature_set == "tactical" else None
    fit = fit_probability_mapping_v2 if args.mapping_schema == "v2" else fit_probability_mapping
    mapping = fit(
        rows,
        train_fraction=0.9,
        **({"feature_terms": feature_terms} if feature_terms else {}),
    )
    mapping_path = Path(args.mapping_output)
    mapping_path.parent.mkdir(parents=True, exist_ok=True)
    mapping_path.write_text(json.dumps(mapping, indent=2), encoding="utf-8")
    return mapping, mapping_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", default="/tmp/espn_snapshot")
    parser.add_argument("--engine-src", default="/workspace/repos/engine/src")
    parser.add_argument("--output", default="/tmp/espn_snapshot/component-dataset.json")
    parser.add_argument("--dataset-dir", default="/tmp/espn_snapshot/datasets")
    parser.add_argument("--mapping-output", default="/tmp/espn_snapshot/probability-mapping.json")
    parser.add_argument("--mapping-schema", choices=("v1", "v2", "ordered"), default="v1")
    parser.add_argument("--stage", choices=STAGES, default="h0")
    parser.add_argument("--all-stages", action="store_true")
    parser.add_argument("--mapping-dir", default="/tmp/espn_snapshot/mappings")
    parser.add_argument("--tactics-source", choices=("profile", "rule"), default="profile")
    parser.add_argument("--feature-set", choices=("component", "tactical"), default="component")
    parser.add_argument("--apply-package", default=None)
    parser.add_argument("--apply-predicted-at", default=None)
    parser.add_argument("--apply-output", default=None)
    args = parser.parse_args()
    if args.all_stages and args.mapping_schema != "ordered":
        raise SystemExit("--all-stages requires --mapping-schema ordered.")
    if args.all_stages and args.apply_package:
        raise SystemExit("--apply-package is a single-stage operation.")

    if args.all_stages:
        dataset_dir = Path(args.dataset_dir)
        dataset_dir.mkdir(parents=True, exist_ok=True)
        datasets = {}
        for stage in STAGES:
            rows = build_rows(args, stage=stage)
            datasets[stage] = rows
            (dataset_dir / f"component-dataset-{stage}.json").write_text(
                json.dumps(rows, indent=2), encoding="utf-8"
            )
        summaries = []
        for stage, rows in datasets.items():
            mapping, mapping_path = _fit_and_save(rows, args, stage)
            summaries.append({"stage": stage, **_summary(rows, mapping, mapping_path)})
        print(json.dumps(summaries, indent=2, sort_keys=True))
        return 0

    rows = build_rows(args)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    mapping, mapping_path = _fit_and_save(rows, args, args.stage)
    print(json.dumps(_summary(rows, mapping, mapping_path), indent=2, sort_keys=True))

    if args.apply_package:
        from prediction_evidence_consumer import consume_prediction_evidence_package
        package = json.loads(Path(args.apply_package).read_text(encoding="utf-8"))
        record = consume_prediction_evidence_package(
            package,
            stage=STAGE_TO_PUBLIC[args.stage],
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
