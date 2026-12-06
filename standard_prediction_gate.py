"""Fail-closed action gate for standard predictions across fixture providers.

The gate is pure and offline. It validates an explicitly selected fixture,
cross-provider corroboration where applicable, freshness and existing model
readiness. It never invokes the model, repairs data or writes the ledger.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any

FIXTURE_MAX_AGE_SECONDS = 24 * 60 * 60
CROSS_PROVIDER_KICKOFF_TOLERANCE_SECONDS = 5 * 60


def _utc_datetime(value: Any) -> datetime | None:
    if isinstance(value, bool) or value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _normalise_fixture_id(value: Any) -> str:
    # Keep provider namespaces intact: provider-a:123 and provider-b:123
    # are distinct source identities even when their suffixes are identical.
    return str(value or "").strip()


def _fixture_ids_match(left: Any, right: Any, *, provider: str | None = None) -> bool:
    left_id = _normalise_fixture_id(left)
    right_id = _normalise_fixture_id(right)
    if not left_id or not right_id:
        return False
    if left_id == right_id:
        return True
    prefix = f"{provider}:" if provider else None
    if prefix and left_id.startswith(prefix):
        return left_id[len(prefix):] == right_id and ":" not in right_id
    if prefix and right_id.startswith(prefix):
        return right_id[len(prefix):] == left_id and ":" not in left_id
    return False


def _prediction_fixture_kickoff(fixture: Mapping[str, Any]) -> datetime | None:
    supplied = [
        fixture.get(key)
        for key in ("starting_at_timestamp", "starting_at")
        if fixture.get(key) not in (None, "")
    ]
    if not supplied:
        return None
    parsed = [_utc_datetime(value) for value in supplied]
    if any(value is None for value in parsed):
        return None
    if len(parsed) == 2 and abs((parsed[0] - parsed[1]).total_seconds()) > 1:
        return None
    return parsed[0]

def _history_freshness_blockers(report: Mapping[str, Any]) -> list[str]:
    blockers: list[str] = []
    teams = report.get("teams")
    if not isinstance(teams, Mapping):
        return ["prediction_history_freshness_report_missing"]
    for side in ("home", "away"):
        team = teams.get(side)
        checks = team.get("checks") if isinstance(team, Mapping) else None
        check = next(
            (
                item for item in checks
                if isinstance(item, Mapping)
                and item.get("check") == "history_evidence_freshness"
            ),
            None,
        ) if isinstance(checks, list) else None
        if not isinstance(check, Mapping) or check.get("status") != "pass":
            blockers.append(f"{side}_history_evidence_freshness_not_verified")
    return blockers

def assess_standard_prediction_action(
    *,
    fixture_provider: str | None,
    selected_fixture_id: str | None,
    prediction_fixture: Mapping[str, Any] | None,
    fixture_readiness: Mapping[str, Any] | None,
    selected_match_diagnostic: Mapping[str, Any] | None,
    input_quality_report: Mapping[str, Any] | None,
    component_readiness: Mapping[str, Any] | None,
    engine_competition_gate: Mapping[str, Any] | None,
    now_utc: str | None = None,
) -> dict[str, Any]:
    """Allow prediction only with exact selected, future and fresh fixture evidence."""
    blockers: list[str] = []
    provider = str(fixture_provider or "").strip().casefold()
    selected_id = _normalise_fixture_id(selected_fixture_id)
    if not provider:
        blockers.append("fixture_provider_missing")
    if not selected_id:
        blockers.append("explicit_fixture_selection_missing")
    if not isinstance(prediction_fixture, Mapping):
        blockers.append("selected_prediction_fixture_missing")
        prediction_fixture = {}
    prediction_id = _normalise_fixture_id(prediction_fixture.get("id"))
    if not prediction_id:
        blockers.append("selected_prediction_fixture_id_missing")
    elif selected_id and not _fixture_ids_match(selected_id, prediction_id, provider=provider):
        blockers.append("selected_prediction_fixture_identity_mismatch")

    current = _utc_datetime(now_utc) if now_utc else datetime.now(timezone.utc)
    if current is None:
        blockers.append("prediction_gate_clock_invalid_or_timezone_missing")
        current = datetime.now(timezone.utc)

    readiness = fixture_readiness if isinstance(fixture_readiness, Mapping) else {}
    # Require explicit verification status and 'verified' flag for schedule/identity proof
    if readiness.get("verified") is not True or readiness.get("status") != "verified":
        blockers.append("exact_fixture_identity_or_schedule_not_verified")
    freshness = str(readiness.get("source_freshness") or "unknown")
    if freshness != "fresh":
        blockers.append(
            "fixture_source_stale" if freshness == "stale"
            else "fixture_source_freshness_unknown"
        )

    readiness_kickoff = _utc_datetime(readiness.get("kickoff_utc"))
    if readiness_kickoff is None:
        blockers.append("verified_fixture_kickoff_invalid_or_timezone_missing")
    elif readiness_kickoff <= current:
        blockers.append("verified_fixture_kickoff_not_future")

    fetched_at = _utc_datetime(readiness.get("source_fetched_at"))
    if fetched_at is None:
        blockers.append("fixture_detail_fetch_timestamp_missing_or_invalid")
    elif fetched_at > current:
        blockers.append("fixture_detail_fetch_timestamp_in_future")
    elif (current - fetched_at).total_seconds() > FIXTURE_MAX_AGE_SECONDS:
        blockers.append("fixture_detail_fetch_timestamp_stale")

    selected_kickoff = _prediction_fixture_kickoff(prediction_fixture)
    if selected_kickoff is None:
        blockers.append("selected_fixture_kickoff_invalid_or_timezone_missing")
    elif selected_kickoff <= current:
        blockers.append("selected_fixture_kickoff_not_future")
    elif readiness_kickoff is not None and abs(
        (selected_kickoff - readiness_kickoff).total_seconds()
    ) > CROSS_PROVIDER_KICKOFF_TOLERANCE_SECONDS:
        blockers.append("selected_fixture_kickoff_conflicts_with_verified_fixture")

    readiness_fixture_id = _normalise_fixture_id(readiness.get("fixture_id"))
    if not readiness_fixture_id:
        blockers.append("verified_fixture_id_missing")

    # Product Rule Implementation: Single provider is sufficient if its data is valid.
    # Cross-provider corroboration is only required if the provider is NOT 'sportmonks' AND
    # the diagnostic data is present and required for identity/kickoff checks.
    if provider != "sportmonks":
        diagnostic = (
            selected_match_diagnostic
            if isinstance(selected_match_diagnostic, Mapping) else {}
        )
        # Check for required corroboration fields only if the provider isn't sportmonks
        if diagnostic.get("verified") is not True:
            blockers.append("cross_provider_fixture_corroboration_not_verified")
        if diagnostic.get("canonical_team_season_match") is not True:
            blockers.append("cross_provider_team_season_identity_not_verified")
        if diagnostic.get("sportmonks_kickoff_corroborated_within_5_minutes") is not True:
            blockers.append("cross_provider_kickoff_not_corroborated_within_5_minutes")
        diagnostic_selected_id = _normalise_fixture_id(diagnostic.get("selected_fixture_id"))
        if not diagnostic_selected_id:
            blockers.append("cross_provider_selected_fixture_identity_missing")
        elif diagnostic_selected_id and selected_id and not _fixture_ids_match(diagnostic_selected_id, selected_id, provider=provider):
            blockers.append("cross_provider_selected_fixture_identity_mismatch")
        diagnostic_sportmonks_id = _normalise_fixture_id(
            diagnostic.get("sportmonks_fixture_id")
        )
        if (
            not diagnostic_sportmonks_id
            or not readiness_fixture_id
            or not _fixture_ids_match(diagnostic_sportmonks_id, readiness_fixture_id, provider="sportmonks")
        ):
            blockers.append("cross_provider_corroborating_fixture_identity_mismatch")
    else:
        # Sportmonks specific check remains as it relies on its own ID matching the selected ID
        if readiness_fixture_id and selected_id and not _fixture_ids_match(readiness_fixture_id, selected_id, provider="sportmonks"):
            blockers.append("sportmonks_fixture_identity_mismatch")

    if not isinstance(input_quality_report, Mapping):
        blockers.append("prediction_input_quality_report_missing")
    else:
        if input_quality_report.get("prediction_allowed") is not True:
            blockers.append("prediction_input_quality_gate_blocked")
        blockers.extend(_history_freshness_blockers(input_quality_report))

    if (
        not isinstance(component_readiness, Mapping)
        or component_readiness.get("eligible") is not True
    ):
        blockers.append("model_component_readiness_not_eligible")
    if (
        not isinstance(engine_competition_gate, Mapping)
        or engine_competition_gate.get("prediction_ready") is not True
    ):
        blockers.append("engine_competition_season_not_prediction_ready")

    unique_blockers = sorted(set(blockers))
    enabled = not unique_blockers
    return {
        "applicable": True,
        "status": "eligible" if enabled else "blocked",
        "prediction_action_enabled": enabled,
        "fixture_provider": provider or None,
        "selected_fixture_id": selected_fixture_id,
        "prediction_fixture_id": prediction_fixture.get("id"),
        "fixture_readiness_status": readiness.get("status"),
        "fixture_source_freshness": freshness,
        "blockers": unique_blockers,
        "engine_competition_gate": dict(engine_competition_gate or {}),
        "missing_data_imputed": False,
        "weights_redistributed": False,
        "model_invoked": False,
        "ledger_write_performed": False,
    }
