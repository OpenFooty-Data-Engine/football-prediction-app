"""Read and validate engine dynamic team-strength snapshots (experimental).

The engine produces timestamped snapshots from its football-adapted Poisson
state-space model. The app may use a valid snapshot as an experimental input
and must preserve a non-Kalman prediction for comparison. This module only
reads, validates and compares; it never changes a stored forecast.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

STATE_VERSION = "dynamic-team-strength-v1"
DEFAULT_MAX_AGE_HOURS = 72.0
MAX_VARIANCE = 0.35


class DynamicStateError(ValueError):
    """Raised when a snapshot is malformed, tampered or unsupported."""


def load_dynamic_state(path: str | Path) -> dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise DynamicStateError("dynamic state snapshot must be an object")
    if data.get("state_version") != STATE_VERSION:
        raise DynamicStateError(f"unsupported dynamic state version: {data.get('state_version')}")
    stored = data.get("snapshot_sha256")
    if not stored:
        raise DynamicStateError("dynamic state snapshot hash is missing")
    if _snapshot_hash(data) != stored:
        raise DynamicStateError("dynamic state snapshot hash does not match its content")
    return data


def _snapshot_hash(data: dict[str, Any]) -> str:
    payload = {key: value for key, value in data.items() if key != "snapshot_sha256"}
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def validate_state(
    state: dict[str, Any],
    *,
    now_utc: str | None = None,
    max_age_hours: float = DEFAULT_MAX_AGE_HOURS,
) -> dict[str, Any]:
    issues: list[str] = []
    updated = _parse_utc(state.get("updated_at_utc"))
    now = _parse_utc(now_utc) if now_utc else datetime.now(timezone.utc)
    age_hours = None
    if updated is None:
        issues.append("updated_at_utc_missing")
    elif now is not None:
        age_hours = (now - updated).total_seconds() / 3600
        if age_hours > max_age_hours:
            issues.append("state_stale")
    teams = state.get("teams") or {}
    if not teams:
        issues.append("no_team_states")
    for team_id, strength in teams.items():
        if float(strength.get("attack_variance") or 0.0) > MAX_VARIANCE:
            issues.append(f"high_attack_uncertainty:{team_id}")
        if float(strength.get("defense_variance") or 0.0) > MAX_VARIANCE:
            issues.append(f"high_defense_uncertainty:{team_id}")
    return {
        "valid": not issues,
        "state_version": state.get("state_version"),
        "updated_at_utc": state.get("updated_at_utc"),
        "age_hours": None if age_hours is None else round(age_hours, 2),
        "teams": len(teams),
        "issues": issues,
    }


def team_strength(state: dict[str, Any], team_id: str) -> dict[str, Any] | None:
    team = (state.get("teams") or {}).get(team_id)
    if not isinstance(team, dict):
        return None
    return {
        "team_id": team_id,
        "attack": float(team.get("attack") or 0.0),
        "defense": float(team.get("defense") or 0.0),
        "attack_variance": float(team.get("attack_variance") or 0.0),
        "defense_variance": float(team.get("defense_variance") or 0.0),
        "matches": int(team.get("matches") or 0),
        "updated_at_utc": team.get("updated_at_utc"),
    }


def strength_difference(
    state: dict[str, Any], home_team_id: str, away_team_id: str
) -> dict[str, Any] | None:
    home = team_strength(state, home_team_id)
    away = team_strength(state, away_team_id)
    if home is None or away is None:
        return None
    home_advantage = float(state.get("home_advantage") or 0.0)
    home_net = home_advantage + home["attack"] - away["defense"]
    away_net = away["attack"] - home["defense"]
    variance = (
        home["attack_variance"]
        + away["defense_variance"]
        + away["attack_variance"]
        + home["defense_variance"]
    )
    return {
        "home_net": round(home_net, 6),
        "away_net": round(away_net, 6),
        "difference": round(home_net - away_net, 6),
        "uncertainty": round(math.sqrt(max(variance, 0.0)), 6),
        "home_matches": home["matches"],
        "away_matches": away["matches"],
        "home_advantage": round(home_advantage, 6),
        "state_version": state.get("state_version"),
        "updated_at_utc": state.get("updated_at_utc"),
        "snapshot_sha256": state.get("snapshot_sha256"),
    }


def comparison_block(
    state: dict[str, Any],
    *,
    home_team_id: str,
    away_team_id: str,
    static_difference: float | None,
    now_utc: str | None = None,
) -> dict[str, Any]:
    validation = validate_state(state, now_utc=now_utc)
    dynamic = strength_difference(state, home_team_id, away_team_id)
    block: dict[str, Any] = {
        "state_version": state.get("state_version"),
        "updated_at_utc": state.get("updated_at_utc"),
        "snapshot_sha256": state.get("snapshot_sha256"),
        "validation": validation,
        "dynamic": dynamic,
        "static_difference": static_difference,
        "activated": False,
    }
    return block


def _parse_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
