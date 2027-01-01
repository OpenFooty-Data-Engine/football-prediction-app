"""Consume the engine's single-fixture prediction evidence package.

The app owns readiness, component scoring and stage management. This module
never invents evidence, never redistributes weights, and never presents a
composite score as a calibrated probability when no mapping is fitted.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from engine import component_difference, component_scores
from prediction_policy import load_policy, policy_sha256
from prediction_stage_readiness import assess_stage_readiness
from prediction_stage_store import canonical_utc_timestamp
from probability_mapping import ProbabilityMappingError, build_probability_mapper
from probability_mapping_ordered import (
    MAPPING_SCHEMA_VERSION as ORDERED_MAPPING_SCHEMA_VERSION,
)
from probability_mapping_ordered import (
    STAGE_TO_HORIZON,
    OrderedMappingError,
    build_ordered_mapper,
)
from tactical_indicators import analyze_tactics

STAGE_TO_ORDERED_MAPPING = STAGE_TO_HORIZON

PACKAGE_VERSION = "openfooty-prediction-evidence-package-v1"
MODEL_VERSION = "V1"
UNMAPPED_STAGE_ID = "unmapped:scores-only"
UNMAPPED_STAGE_SHA256 = hashlib.sha256(UNMAPPED_STAGE_ID.encode("utf-8")).hexdigest()

class PredictionEvidenceError(ValueError):
    """The engine evidence package cannot be safely consumed."""


from payload_hash import canonical_sha256 as _canonical_sha256
from prediction_feature_provenance import feature_provenance_fields


def _utc(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise PredictionEvidenceError(f"{field} must be an ISO-8601 UTC timestamp.")
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError as error:
        raise PredictionEvidenceError(f"{field} is invalid.") from error
    if parsed.tzinfo is None or parsed.utcoffset() != UTC.utcoffset(parsed):
        raise PredictionEvidenceError(f"{field} must use UTC.")
    return parsed.astimezone(UTC)


def _schema_validate(package: Mapping[str, Any]) -> None:
    from jsonschema import Draft202012Validator, FormatChecker

    schema_path = Path(__file__).resolve().parent / "contracts" / "prediction-evidence-package.v1.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(dict(package))


def validate_prediction_evidence_package(
    package: Mapping[str, Any], *, expected_fixture_id: str | None = None
) -> dict[str, Any]:
    """Validate the package shape, hash and exact fixture binding."""
    if not isinstance(package, Mapping):
        raise PredictionEvidenceError("Evidence package must be a JSON object.")
    _schema_validate(package)
    if package.get("contract_version") != PACKAGE_VERSION:
        raise PredictionEvidenceError("Unsupported evidence package contract version.")
    fixture = package.get("fixture")
    if fixture is not None:
        if not isinstance(fixture, Mapping):
            raise PredictionEvidenceError("fixture must be an object or null.")
        if expected_fixture_id is not None and fixture.get("fixture_id") != expected_fixture_id:
            raise PredictionEvidenceError("Evidence package fixture does not match the requested fixture.")
        if not isinstance(fixture.get("fixture_id"), str) or not fixture["fixture_id"].strip():
            raise PredictionEvidenceError("fixture_id is required.")
        if not isinstance(fixture.get("kickoff_at_utc"), str):
            raise PredictionEvidenceError("fixture kickoff_at_utc is required.")
        _utc(fixture["kickoff_at_utc"], "fixture.kickoff_at_utc")
    expected_hash = package.get("package_sha256")
    if not isinstance(expected_hash, str) or len(expected_hash) != 64:
        raise PredictionEvidenceError("package_sha256 is required.")
    body = {key: value for key, value in package.items() if key != "package_sha256"}
    if _canonical_sha256(body) != expected_hash:
        raise PredictionEvidenceError("package_sha256 does not match the package content.")
    readiness = package.get("readiness")
    if not isinstance(readiness, Mapping) or readiness.get("status") not in {"FULL", "LIMITED", "BLOCKED"}:
        raise PredictionEvidenceError("Package readiness is missing or invalid.")
    response = package.get("response_v2")
    if not isinstance(response, Mapping):
        raise PredictionEvidenceError("response_v2 is required.")
    if response.get("contract_version") != "openfooty-prediction-data-v2":
        raise PredictionEvidenceError("response_v2 must use the exact v2 contract version.")
    if not isinstance(fixture, Mapping):
        # A missing canonical fixture is valid only for an explicitly blocked
        # Engine package. Such a package can be recorded as BLOCKED, never scored.
        if package.get("response_status") != "BLOCKED" or readiness.get("status") != "BLOCKED":
            raise PredictionEvidenceError(
                "A canonical fixture is required unless the evidence package is BLOCKED."
            )
        return dict(package)
    response_fixture = response.get("fixture")
    canonical = (
        response_fixture.get("canonical_identity")
        if isinstance(response_fixture, Mapping) else None
    )
    if not isinstance(canonical, Mapping):
        raise PredictionEvidenceError("response_v2 canonical fixture identity is required.")
    identity_pairs = (
        ("fixture_id", "fixture_id"),
        ("home_team_id", "home_team_id"),
        ("away_team_id", "away_team_id"),
    )
    for package_field, response_field in identity_pairs:
        if canonical.get(response_field) != fixture.get(package_field):
            raise PredictionEvidenceError(
                f"Evidence package and response_v2 disagree on {package_field}."
            )
    for field in ("competition_id", "season_id"):
        if response_fixture.get(field) != fixture.get(field):
            raise PredictionEvidenceError(
                f"Evidence package and response_v2 disagree on {field}."
            )
    return dict(package)


def _points(match: Mapping[str, Any]) -> int:
    goals_for = match.get("goals_for")
    goals_against = match.get("goals_against")
    if goals_for is None or goals_against is None:
        raise PredictionEvidenceError("A recent match has no verified score.")
    if goals_for > goals_against:
        return 3
    if goals_for == goals_against:
        return 1
    return 0


def _venue_rating(matches: list[Mapping[str, Any]], venue: str) -> float | None:
    venue_matches = [match for match in matches if match.get("venue") == venue][:10]
    if not venue_matches:
        return None
    weights = [1.5 if index < 5 else 1.0 for index in range(len(venue_matches))]
    weighted = sum(_points(match) * weight for match, weight in zip(venue_matches, weights))
    return round(weighted / sum(weights) / 3 * 100, 1)


def _opponent_strength_map(sos_team: Mapping[str, Any] | None) -> dict[str, float]:
    if not isinstance(sos_team, Mapping):
        return {}
    output = {}
    for row in sos_team.get("opponents", []):
        if not isinstance(row, Mapping):
            continue
        rating = row.get("opponent_strength") or {}
        value = rating.get("weighted_points_rate")
        if value is None:
            continue
        output[str(row.get("team_match_id"))] = round(float(value) * 100, 1)
    return output


TACTICAL_BASES = {"measured", "provisional", "rule_scored"}
TACTICAL_FIELDS = (
    "playing_style",
    "defensive_structure",
    "attacking_approach",
    "tactical_compatibility",
)


def _engine_tactics(
    profile: Mapping[str, Any],
) -> tuple[dict[str, float | None] | None, dict[str, Any], bool]:
    """Return Engine tactical values, evidence, and whether a tactics block exists."""
    if "tactics" not in profile:
        return None, {}, False
    tactics = profile.get("tactics")
    if not isinstance(tactics, Mapping):
        return None, {"basis": "unavailable", "source": "engine", "reason": "malformed tactics block"}, True
    basis = tactics.get("assessment_basis")
    if basis == "unavailable":
        return None, {
            "basis": "unavailable",
            "source": "engine",
            "reason": tactics.get("reason") or "engine reported tactics unavailable",
        }, True
    if basis not in TACTICAL_BASES:
        return None, {
            "basis": "unavailable",
            "source": "engine",
            "reason": f"unsupported tactics assessment_basis: {basis!r}",
        }, True
    values: dict[str, float] = {}
    for name in TACTICAL_FIELDS:
        value = tactics.get(name)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None, {
                "basis": "unavailable",
                "source": "engine",
                "reason": f"incomplete engine tactics: {name}",
            }, True
        if not 0.0 <= float(value) <= 100.0:
            return None, {
                "basis": "unavailable",
                "source": "engine",
                "reason": f"engine tactics out of range: {name}",
            }, True
        values[name] = float(value)
    return values, {
        "basis": basis,
        "source": "engine_rule_score",
        "rules_version": tactics.get("rules_version"),
        "matches_reviewed": tactics.get("matches_reviewed"),
        "cross_division": bool(tactics.get("cross_division", False)),
    }, True


def _team_profile(
    side: str,
    v2_profile: Mapping[str, Any],
    sos_team: Mapping[str, Any] | None,
) -> dict[str, Any]:
    if not isinstance(v2_profile, Mapping):
        raise PredictionEvidenceError(f"{side} team profile is missing.")
    # Contract v2 carries history oldest-to-newest; the app analyzers consume
    # newest-first so the 60/40 recency policy is not reversed.
    matches = list(reversed(v2_profile.get("recent_matches", [])))
    strengths = _opponent_strength_map(sos_team)
    model_matches = [
        {
            "fixture_id": match.get("source_fixture_id"),
            "kickoff_at": match.get("kickoff_at_utc"),
            "venue": match.get("venue"),
            "goals_for": match.get("goals_for"),
            "goals_against": match.get("goals_against"),
            "opponent_strength": strengths.get(str(match.get("source_fixture_id"))),
            "statistics": match.get("statistics") or {},
        }
        for match in matches
    ]
    engine_tactics, tactical_evidence, present = _engine_tactics(v2_profile)
    if not present:
        fallback = analyze_tactics(model_matches)
        engine_tactics = {
            "playing_style": fallback["playing_style"],
            "defensive_structure": fallback["defensive_structure"],
            "attacking_approach": fallback["attacking_approach"],
            "tactical_compatibility": None,
        }
        tactical_evidence = {
            **fallback,
            "basis": "app_fallback",
            "source": "tactical_indicators",
            "fallback": True,
        }
    elif engine_tactics is None:
        engine_tactics = {name: None for name in TACTICAL_FIELDS}
    venue = "home" if side == "home" else "away"
    return {
        "id": v2_profile.get("canonical_team_id"),
        "name": v2_profile.get("team_name"),
        "matches": model_matches,
        "home_rating": _venue_rating(model_matches, "home"),
        "away_rating": _venue_rating(model_matches, "away"),
        **engine_tactics,
        "player_availability": None,
        "tactical_evidence": tactical_evidence,
        "model_role": side,
        "venue": venue,
    }


def _readiness_evidence(
    package: Mapping[str, Any], *, predicted_at_utc: str, mapping_fitted: bool
) -> dict[str, Any]:
    fixture = package.get("fixture") or {}
    coverage = package.get("coverage") or {}
    evidence: dict[str, Any] = {
        "fixture_ok": (
            package.get("response_status") == "DATA_AVAILABLE"
            and fixture.get("identity_status") == "evidence_reviewed"
            and bool(fixture.get("fixture_id"))
        ),
        "kickoff": fixture.get("kickoff_at_utc"),
        "predicted_at": predicted_at_utc,
        "lifecycle_status": fixture.get("lifecycle_status"),
        "kickoff_may_move": bool(fixture.get("kickoff_may_move")),
        "mapping_fitted": mapping_fitted,
    }
    availability_evidence = package.get("availability") or {}
    for side in ("home", "away"):
        team = coverage.get(side) or {}
        availability = availability_evidence.get(side) or {}
        availability_status = availability.get("status") or team.get("availability_status") or "unknown"
        evidence[side] = {
            "matches": team.get("recent_matches"),
            "venue": team.get("venue_matches"),
            "rated_opps": team.get("rated_opponents"),
            "tactics": team.get("tactical_status") if team.get("tactical_status") in TACTICAL_BASES else None,
            "tactics_matches_reviewed": team.get("tactical_matches"),
            "availability": None if availability_status == "unknown" else availability_status,
            "xi": int(team.get("starting_xi_count") or 0) >= 11,
            "missing_results": int(team.get("missing_results") or 0) > 0,
        }
    return evidence


def _sources(package: Mapping[str, Any]) -> list[dict[str, Any]]:
    fixture = package.get("fixture") or {}
    source = fixture.get("source") or {}
    return [{
        "source_id": source.get("source_id"),
        "source_fixture_id": source.get("source_fixture_id"),
        "source_url": source.get("source_url"),
        "retrieved_at_utc": source.get("retrieved_at_utc"),
        "record_hash": source.get("record_hash"),
        "snapshot_files": dict((package.get("source_snapshot") or {}).get("files") or {}),
    }]


def _validated_probabilities(candidate: Any) -> dict[str, float]:
    if not isinstance(candidate, Mapping) or set(candidate) != {"home", "draw", "away"}:
        raise PredictionEvidenceError("A probability mapping must return home, draw and away.")
    values = {}
    for key in ("home", "draw", "away"):
        value = candidate[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
            raise PredictionEvidenceError(f"Probability {key} must be a number between 0 and 1.")
        values[key] = float(value)
    if abs(sum(values.values()) - 1.0) > 1e-6:
        raise PredictionEvidenceError("Home, draw and away probabilities must sum to one.")
    return values


def consume_prediction_evidence_package(
    package: Mapping[str, Any],
    *,
    stage: str,
    predicted_at_utc: str,
    expected_fixture_id: str | None = None,
    probability_mapper: Any = None,
    probability_mapping: Mapping[str, Any] | None = None,
    mapping_version: str | None = None,
) -> dict[str, Any]:
    """Return one immutable-ready forecast record for one stage.

    ``probability_mapper`` is the app's fitted score-to-probability layer. When
    it is absent the record is ``SCORES_ONLY`` and no probability is emitted.
    A frozen mapping document may be supplied instead; its version is recorded.
    """
    if probability_mapping is not None and probability_mapper is not None:
        raise PredictionEvidenceError(
            "Provide either probability_mapping or probability_mapper, not both."
        )
    if probability_mapping is not None:
        if probability_mapping.get("mapping_schema_version") == ORDERED_MAPPING_SCHEMA_VERSION:
            expected_stage = STAGE_TO_ORDERED_MAPPING.get(stage)
            if expected_stage is not None and probability_mapping.get("stage") != expected_stage:
                raise PredictionEvidenceError(
                    f"The {stage} forecast cannot use the {probability_mapping.get('stage')} mapping."
                )
            try:
                probability_mapper = build_ordered_mapper(probability_mapping)
            except OrderedMappingError as error:
                raise PredictionEvidenceError(str(error)) from error
        else:
            try:
                probability_mapper = build_probability_mapper(probability_mapping)
            except ProbabilityMappingError as error:
                raise PredictionEvidenceError(str(error)) from error
        if mapping_version is None:
            mapping_version = probability_mapping["mapping_version"]
    elif probability_mapper is not None and mapping_version is None:
        mapping_version = getattr(probability_mapper, "mapping_version", None)

    validated = validate_prediction_evidence_package(
        package, expected_fixture_id=expected_fixture_id
    )
    predicted = _utc(predicted_at_utc, "predicted_at_utc")
    mapping_available = callable(probability_mapper)
    evidence = _readiness_evidence(
        validated, predicted_at_utc=predicted_at_utc, mapping_fitted=mapping_available
    )
    readiness = assess_stage_readiness(evidence, stage=stage)
    response = validated["response_v2"]
    model_readiness = response.get("model_readiness")
    approved_model_contract = (
        response.get("prediction_action_ready") is True
        and isinstance(model_readiness, Mapping)
        and model_readiness.get("status") == "approved"
        and isinstance(model_readiness.get("approved_evidence_ref"), str)
        and bool(model_readiness["approved_evidence_ref"].strip())
    )
    if not approved_model_contract:
        readiness["blockers"] = sorted(
            set(readiness["blockers"] + ["MODEL_INPUT_CONTRACT_NOT_APPROVED"])
        )
        readiness["status"] = "BLOCKED"
        readiness["evidence_level"] = "blocked"
    sos_as_of = (validated.get("strength_of_schedule") or {}).get("as_of_kickoff_utc")
    if sos_as_of is not None:
        try:
            sos_as_of_dt = _utc(sos_as_of, "as_of_kickoff_utc")
        except PredictionEvidenceError:
            readiness["blockers"] = sorted(set(readiness["blockers"] + ["EVIDENCE_AS_OF_INVALID"]))
            readiness["status"] = "BLOCKED"
            readiness["evidence_level"] = "blocked"
        else:
            if sos_as_of_dt > predicted:
                readiness["flags"] = sorted(set(readiness["flags"] + ["EVIDENCE_AFTER_FORECAST"]))
                if readiness["status"] in {"FULL", "LIMITED"}:
                    readiness["status"] = "LIMITED"
                    readiness["evidence_level"] = "limited"

    profiles = None
    scores = None
    difference = None
    if (
        approved_model_contract
        and validated.get("response_status") == "DATA_AVAILABLE"
        and isinstance(validated.get("fixture"), Mapping)
    ):
        team_profiles = response.get("team_profiles") or {}
        sos = validated.get("strength_of_schedule") or {}
        home = _team_profile("home", team_profiles.get("home"), sos.get("home_team"))
        away = _team_profile("away", team_profiles.get("away"), sos.get("away_team"))
        profiles = {"home": home, "away": away}
        availability_evidence = validated.get("availability") or {}
        try:
            scores = component_scores(home, away)
            difference = component_difference(
                home,
                away,
                availability={
                    "as_of_utc": predicted.isoformat(),
                    "home": availability_evidence.get("home"),
                    "away": availability_evidence.get("away"),
                },
            )
        except (ValueError, TypeError, KeyError) as error:
            raise PredictionEvidenceError(
                f"Team profiles could not be scored: {error}"
            ) from error
        readiness["flags"] = sorted(
            set(readiness["flags"]) | set(difference.get("availability_flags") or [])
        )

    probabilities = None
    if mapping_available and scores is not None and readiness["status"] != "BLOCKED":
        probabilities = _validated_probabilities(probability_mapper({
            "component_scores": scores,
            "component_difference": difference,
            "fixture": validated.get("fixture"),
        }))

    fixture = validated.get("fixture") or {}
    coverage = validated.get("coverage") or {}
    tactics_basis = {
        side: {
            "status": (coverage.get(side) or {}).get("tactical_status"),
            "matches_reviewed": (coverage.get(side) or {}).get("tactical_matches"),
            "metrics": (
                (profiles or {}).get(side, {}).get("tactical_evidence", {}).get("available_metrics")
            ),
        }
        for side in ("home", "away")
    }
    missing_components = difference["missing_components"] if difference else []
    if readiness["status"] == "BLOCKED":
        explanation = "Blocked: " + ", ".join(readiness["blockers"])
    elif readiness["status"] == "SCORES_ONLY":
        explanation = (
            "Component scores only; no fitted score-to-probability mapping is available. "
            f"Missing components: {', '.join(missing_components) or 'none'}."
        )
    else:
        explanation = (
            f"{readiness['status']} {stage} forecast from verified fixture evidence; "
            f"availability and tactics are reported as evidence, not assumed. "
            f"Missing components: {', '.join(missing_components) or 'none'}."
        )
        if probabilities is not None:
            explanation += " Probabilities come from the app's fitted mapping."
    policy = load_policy()
    mapping_sha256 = (
        probability_mapping.get("mapping_sha256")
        if isinstance(probability_mapping, Mapping) else None
    )
    source_rows = _sources(validated)
    schedule_evidence = (
        ((validated.get("response_v2") or {}).get("fixture") or {}).get("schedule_evidence")
        or {}
    )
    evidence_ids = sorted({
        value
        for value in (
            *[
                f"{row.get('source_id')}:{row.get('source_fixture_id')}"
                for row in source_rows
                if row.get("source_id") and row.get("source_fixture_id")
            ],
            *(schedule_evidence.get("evidence_refs") or []),
        )
        if isinstance(value, str) and value.strip()
    }) or [f"package:{validated['package_sha256']}"]
    feature_schema_version = (
        ((validated.get("response_v2") or {}).get("contract_version"))
        or validated.get("contract_version")
    )
    record = {
        "fixture_id": fixture.get("fixture_id"),
        "competition_id": fixture.get("competition_id"),
        "season_id": fixture.get("season_id"),
        "home_team_id": fixture.get("home_team_id"),
        "away_team_id": fixture.get("away_team_id"),
        "home_team": fixture.get("home_team"),
        "away_team": fixture.get("away_team"),
        "model_version": MODEL_VERSION,
        "mapping_version": mapping_version,
        "mapping_id": mapping_version or UNMAPPED_STAGE_ID,
        "mapping_sha256": mapping_sha256 or UNMAPPED_STAGE_SHA256,
        "feature_schema_version": feature_schema_version or PACKAGE_VERSION,
        "evidence_ids": evidence_ids,
        "policy_version": policy["policy_version"],
        "policy_sha256": policy_sha256(),
        "stage": stage,
        "predicted_at_utc": predicted.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "evidence_generated_at_utc": validated["generated_at_utc"],
        "kickoff_at_utc": canonical_utc_timestamp(fixture.get("kickoff_at_utc")),
        "status": readiness["status"],
        "flags": readiness["flags"],
        "blockers": readiness["blockers"],
        "evidence_level": readiness["evidence_level"],
        "probabilities": probabilities,
        "component_scores": scores,
        "component_difference": difference,
        "tactics_basis": tactics_basis,
        "sources": source_rows,
        "explanation": explanation,
        "readiness": readiness,
        "package_sha256": validated["package_sha256"],
        "package_contract_version": validated["contract_version"],
        "weights_redistributed": False,
        "missing_data_imputed": any(
            flag.endswith(":IMPUTED")
            for flag in ((difference or {}).get("availability_flags") or [])
        ),
    }
    record.update(feature_provenance_fields(record))
    record["record_sha256"] = _canonical_sha256(record)
    return record


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", required=True)
    parser.add_argument("--stage", required=True)
    parser.add_argument("--predicted-at-utc", required=True)
    parser.add_argument("--probabilities", help="Optional fixed home,draw,away probabilities for CLI checks.")
    parser.add_argument("--mapping-version")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    package = json.loads(Path(args.package).read_text(encoding="utf-8"))
    mapper = None
    if args.probabilities:
        home, draw, away = (float(value) for value in args.probabilities.split(","))

        def mapper(_evidence):
            return {"home": home, "draw": draw, "away": away}
    record = consume_prediction_evidence_package(
        package,
        stage=args.stage,
        predicted_at_utc=args.predicted_at_utc,
        probability_mapper=mapper,
        mapping_version=args.mapping_version,
    )
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "fixture_id": record["fixture_id"],
        "stage": record["stage"],
        "status": record["status"],
        "record_sha256": record["record_sha256"],
        "output": str(output),
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
