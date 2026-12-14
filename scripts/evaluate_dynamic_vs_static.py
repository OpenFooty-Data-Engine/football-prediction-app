#!/usr/bin/env python3
"""Compare the dynamic team-strength model with the static mapping on history.

For each completed match the dynamic state is updated in chronological order.
The pre-match expected goals come from the state before the update, so no
future information leaks. The static probabilities come from the frozen
mapping applied to the stored component difference.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))

from openfooty.dynamic_team_strength import DynamicTeamStrengthState, update_with_match
from probability_mapping import build_probability_mapper, load_probability_mapping

OUTCOMES = ("home", "draw", "away")


def _kickoff_utc(fixture: dict) -> str | None:
    date = (fixture.get("kickoff_date") or "").strip()
    local = (fixture.get("kickoff_time_local") or "").strip()
    zone = (fixture.get("kickoff_timezone") or "").strip()
    if not date or not local or not zone:
        return None
    try:
        local_dt = datetime.fromisoformat(f"{date}T{local}")
        return local_dt.replace(tzinfo=ZoneInfo(zone)).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    except (ValueError, KeyError):
        return None


def _poisson(k: int, rate: float) -> float:
    return math.exp(-rate) * rate ** k / math.factorial(k)


def _outcome_probabilities(home_rate: float, away_rate: float, max_goals: int = 10) -> dict[str, float]:
    home = draw = away = 0.0
    for goals_home in range(max_goals + 1):
        for goals_away in range(max_goals + 1):
            probability = _poisson(goals_home, home_rate) * _poisson(goals_away, away_rate)
            if goals_home > goals_away:
                home += probability
            elif goals_home == goals_away:
                draw += probability
            else:
                away += probability
    total = home + draw + away
    if total <= 0:
        return {"home": 1 / 3, "draw": 1 / 3, "away": 1 / 3}
    return {"home": home / total, "draw": draw / total, "away": away / total}


def _score(probabilities: dict[str, float], outcome: str) -> tuple[bool, float, float]:
    correct = max(OUTCOMES, key=lambda key: probabilities.get(key, 0.0)) == outcome
    brier = sum((probabilities.get(key, 0.0) - (1.0 if key == outcome else 0.0)) ** 2 for key in OUTCOMES)
    log_loss = -math.log(max(probabilities.get(outcome, 0.0), 1e-12))
    return correct, brier, log_loss


def _summary(scored: list[dict]) -> dict:
    count = len(scored)
    if not count:
        return {"matches": 0}
    return {
        "matches": count,
        "accuracy_pct": round(100.0 * sum(1 for row in scored if row["correct"]) / count, 4),
        "multiclass_brier": round(sum(row["brier"] for row in scored) / count, 6),
        "log_loss": round(sum(row["log_loss"] for row in scored) / count, 6),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--mapping", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    snapshot = Path(args.snapshot)
    fixtures = {
        row["fixture_id"]: row
        for row in csv.DictReader((snapshot / "processed" / "fixtures.csv").open(encoding="utf-8"))
    }
    results = {
        row["fixture_id"]: row
        for row in csv.DictReader((snapshot / "processed" / "results.csv").open(encoding="utf-8"))
        if (row.get("result_status") or "").lower() in {"completed", "final", "ft"}
    }

    dataset_rows = json.loads(Path(args.dataset).read_text(encoding="utf-8"))
    mapping = load_probability_mapping(args.mapping)
    mapper = build_probability_mapper(mapping)

    observations = []
    for fixture_id, fixture in fixtures.items():
        result = results.get(fixture_id)
        if result is None:
            continue
        kickoff = _kickoff_utc(fixture)
        if kickoff is None:
            continue
        try:
            observations.append(
                {
                    "fixture_id": fixture_id,
                    "home_team_id": fixture["home_team_id"],
                    "away_team_id": fixture["away_team_id"],
                    "home_goals": int(result["home_score"]),
                    "away_goals": int(result["away_score"]),
                    "kickoff_at_utc": kickoff,
                }
            )
        except (KeyError, TypeError, ValueError):
            continue
    observations.sort(key=lambda observation: observation["kickoff_at_utc"])

    static_by_fixture = {
        str(row["fixture_id"]): row
        for row in dataset_rows
        if row.get("difference") is not None
    }

    state = DynamicTeamStrengthState()
    dynamic_scored: list[dict] = []
    static_scored: list[dict] = []
    compared: list[dict] = []
    for observation in observations:
        home_rate = min(
            6.0,
            math.exp(
                state.league_mu
                + state.home_advantage
                + state.team(observation["home_team_id"]).attack
                - state.team(observation["away_team_id"]).defense
            ),
        )
        away_rate = min(
            6.0,
            math.exp(
                state.league_mu
                + state.team(observation["away_team_id"]).attack
                - state.team(observation["home_team_id"]).defense
            ),
        )
        outcome = (
            "home" if observation["home_goals"] > observation["away_goals"]
            else "away" if observation["home_goals"] < observation["away_goals"]
            else "draw"
        )
        dynamic_probabilities = _outcome_probabilities(home_rate, away_rate)

        static_row = static_by_fixture.get(observation["fixture_id"])
        if static_row is not None:
            correct, brier, log_loss = _score(dynamic_probabilities, outcome)
            dynamic_scored.append({"correct": correct, "brier": brier, "log_loss": log_loss})
            static_probabilities = mapper(static_row)
            static_correct, static_brier, static_log_loss = _score(static_probabilities, outcome)
            static_scored.append(
                {"correct": static_correct, "brier": static_brier, "log_loss": static_log_loss}
            )
            compared.append(
                {
                    "fixture_id": observation["fixture_id"],
                    "outcome": outcome,
                    "dynamic_home": round(dynamic_probabilities["home"], 6),
                    "static_home": round(static_probabilities["home"], 6),
                }
            )

        update_with_match(
            state,
            home_team_id=observation["home_team_id"],
            away_team_id=observation["away_team_id"],
            home_goals=observation["home_goals"],
            away_goals=observation["away_goals"],
            match_id=observation["fixture_id"],
            kickoff_at_utc=observation["kickoff_at_utc"],
        )

    result = {
        "dynamic": _summary(dynamic_scored),
        "static": _summary(static_scored),
        "compared_matches": len(compared),
        "rows": compared[:50],
        "state_version": "dynamic-team-strength-v1",
        "updated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({key: result[key] for key in ("dynamic", "static", "compared_matches")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
