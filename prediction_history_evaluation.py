"""Evaluate the frozen mapping on retained component-difference rows.

The engine owns evidence. This module joins historical evidence rows to their
verified results and delegates scoring to prediction_evaluation. It does not
change the mapping or feed results back into the prediction model.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from prediction_evaluation import evaluate_prediction_ledger
from probability_mapping import build_probability_mapper

RESULT_VERIFICATION = "exact_provider_fixture_team_competition_season_and_90_minute_score"


def build_ledger(
    rows: Iterable[Mapping[str, Any]], mapping: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """Turn retained evidence rows into the app's pre-match evaluation ledger."""
    mapper = build_probability_mapper(mapping)
    ledger: list[dict[str, Any]] = []
    for row in rows:
        probabilities = mapper(float(row["difference"]))
        fixture_id = str(row["fixture_id"])
        ledger.append({
            "fixture_id": f"espn:{fixture_id}",
            "fixture_provider": "espn",
            "competition": row["competition_id"],
            "season": row["season_id"],
            "home_team": row["home_team"],
            "away_team": row["away_team"],
            "kickoff_at": row["kickoff_at"],
            "predicted_at": row["predicted_at"],
            "model_home_win": round(probabilities["home"] * 100.0, 6),
            "model_draw": round(probabilities["draw"] * 100.0, 6),
            "model_away_win": round(probabilities["away"] * 100.0, 6),
            "actual_home_goals": int(row["home_score"]),
            "actual_away_goals": int(row["away_score"]),
            "actual_result_provider": "espn",
            "actual_result_fixture_id": fixture_id,
            "actual_result_verification": RESULT_VERIFICATION,
            "actual_result_verified_at": row.get("result_retrieved_at") or row["kickoff_at"],
        })
    return ledger


def evaluate_dataset(
    rows: Iterable[Mapping[str, Any]], mapping: Mapping[str, Any]
) -> dict[str, Any]:
    """Score the frozen mapping against completed historical evidence rows."""
    return evaluate_prediction_ledger(build_ledger(rows, mapping))
