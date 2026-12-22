"""Fail-closed app consumer for the engine cross-source fixture identity v1 registry.

This is additive to P11: the selected v2 response remains bound to its own
source namespace and source fixture ID. This module separately proves that a
source-native SoS target and the selected canonical fixture share an approved
cross-source link.
"""
from __future__ import annotations

from collections.abc import Mapping
import json
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from openfooty_sos_freshness import assess_openfooty_sos_freshness
from jsonschema import Draft202012Validator, FormatChecker
from utc_time import StrictUtcError, strict_utc

REGISTRY_VERSION = "openfooty-cross-source-fixture-identity-v1"
PROJECT_OWNER_REVIEWER_ID = "github:jacksonader003-ship-it"


class OpenFootyCrossSourceFixtureIdentityError(ValueError):
    """Cross-source fixture identity evidence is invalid or unapproved."""


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise OpenFootyCrossSourceFixtureIdentityError(f"{field} must be non-empty")
    return value.strip()


def _utc(value: Any, field: str, *, nullable: bool = False) -> datetime | None:
    if nullable and value is None:
        return None
    raw = _text(value, field)
    try:
        return strict_utc(raw, field=field)
    except StrictUtcError as error:
        if error.reason == StrictUtcError.NOT_EXPLICIT:
            raise OpenFootyCrossSourceFixtureIdentityError(
                f"{field} must be explicit UTC ending in Z"
            ) from error
        raise OpenFootyCrossSourceFixtureIdentityError(f"{field} must be ISO-8601 UTC") from error


def _uuid(value: Any, field: str) -> str:
    raw = _text(value, field)
    try:
        canonical = str(UUID(raw))
    except (ValueError, AttributeError) as error:
        raise OpenFootyCrossSourceFixtureIdentityError(f"{field} must be a UUID") from error
    if canonical != raw:
        raise OpenFootyCrossSourceFixtureIdentityError(f"{field} must be lowercase canonical UUID")
    return raw


def _source(row: Any, field: str) -> dict[str, Any]:
    if not isinstance(row, Mapping):
        raise OpenFootyCrossSourceFixtureIdentityError(f"{field} must be an object")
    result = {
        "source_id": _text(row.get("source_id"), f"{field}.source_id"),
        "source_fixture_id": _text(row.get("source_fixture_id"), f"{field}.source_fixture_id"),
        "source_competition_id": _text(row.get("source_competition_id"), f"{field}.source_competition_id"),
        "source_season_id": _text(row.get("source_season_id"), f"{field}.source_season_id"),
        "source_record_sha256": _text(row.get("source_record_sha256"), f"{field}.source_record_sha256"),
        "source_retrieved_at_utc": _utc(row.get("source_retrieved_at_utc"), f"{field}.source_retrieved_at_utc"),
        "source_kickoff_at_utc": _utc(row.get("source_kickoff_at_utc"), f"{field}.source_kickoff_at_utc", nullable=True),
        "source_kickoff_timezone": row.get("source_kickoff_timezone"),
        "source_kickoff_timezone_basis": row.get("source_kickoff_timezone_basis"),
    }
    digest = result["source_record_sha256"]
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise OpenFootyCrossSourceFixtureIdentityError(f"{field}.source_record_sha256 must be lowercase SHA-256")
    if result["source_kickoff_timezone_basis"] == "SOURCE_REPORTED":
        _text(result["source_kickoff_timezone"], f"{field}.source_kickoff_timezone")
    elif result["source_kickoff_timezone_basis"] == "CROSS_SOURCE_COMPETITION_ASSUMPTION":
        if result["source_kickoff_timezone"] is not None:
            raise OpenFootyCrossSourceFixtureIdentityError(
                f"{field} assumed timezone cannot be labelled source-reported"
            )
    else:
        raise OpenFootyCrossSourceFixtureIdentityError(
            f"{field}.source_kickoff_timezone_basis is unsupported"
        )
    return result


def validate_cross_source_fixture_identity_registry(registry: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(registry, Mapping) or registry.get("registry_version") != REGISTRY_VERSION:
        raise OpenFootyCrossSourceFixtureIdentityError("unsupported cross-source identity registry")
    schema_path = (
        Path(__file__).resolve().parent
        / "contracts"
        / "cross-source-fixture-identity.v1.schema.json"
    )
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    errors = list(Draft202012Validator(
        schema, format_checker=FormatChecker()
    ).iter_errors(dict(registry)))
    if errors:
        raise OpenFootyCrossSourceFixtureIdentityError(
            f"cross-source identity schema validation failed: {errors[0].message}"
        )
    _utc(registry.get("generated_at_utc"), "generated_at_utc")
    links = registry.get("links")
    if not isinstance(links, list):
        raise OpenFootyCrossSourceFixtureIdentityError("links must be an array")
    source_keys: set[tuple[str, str]] = set()
    canonical_ids: set[str] = set()
    approved = 0
    for i, link in enumerate(links):
        field = f"links[{i}]"
        if not isinstance(link, Mapping):
            raise OpenFootyCrossSourceFixtureIdentityError(f"{field} must be an object")
        a, b = _source(link.get("source_a"), f"{field}.source_a"), _source(link.get("source_b"), f"{field}.source_b")
        if a["source_id"] == b["source_id"]:
            raise OpenFootyCrossSourceFixtureIdentityError(f"{field} must retain distinct source namespaces")
        for source in (a, b):
            key = (source["source_id"], source["source_fixture_id"])
            if key in source_keys:
                raise OpenFootyCrossSourceFixtureIdentityError(f"duplicate source fixture identity: {key}")
            source_keys.add(key)
        _text(link.get("canonical_competition_id"), f"{field}.canonical_competition_id")
        _text(link.get("canonical_season_id"), f"{field}.canonical_season_id")
        _uuid(link.get("canonical_home_team_id"), f"{field}.canonical_home_team_id")
        _uuid(link.get("canonical_away_team_id"), f"{field}.canonical_away_team_id")
        if link["canonical_home_team_id"] == link["canonical_away_team_id"]:
            raise OpenFootyCrossSourceFixtureIdentityError(f"{field} home/away team IDs must differ")
        decision, status = link.get("kickoff_decision"), link.get("identity_status")
        assumption_review = link.get("kickoff_assumption_review_status")
        has_timezone_assumption = (
            a["source_kickoff_timezone_basis"] == "CROSS_SOURCE_COMPETITION_ASSUMPTION"
            or b["source_kickoff_timezone_basis"] == "CROSS_SOURCE_COMPETITION_ASSUMPTION"
        )
        if has_timezone_assumption:
            if assumption_review not in {"UNREVIEWED", "REVIEWED"}:
                raise OpenFootyCrossSourceFixtureIdentityError(
                    f"{field} must explicitly record timezone assumption review state"
                )
        elif assumption_review != "NOT_REQUIRED":
            raise OpenFootyCrossSourceFixtureIdentityError(
                f"{field} without timezone assumptions must use NOT_REQUIRED"
            )
        if decision not in {"EXACT_UTC_MATCH", "KICKOFF_CONFLICT", "KICKOFF_UNVERIFIABLE"}:
            raise OpenFootyCrossSourceFixtureIdentityError(f"{field} has unsupported kickoff decision")
        if status not in {"candidate", "approved", "blocked"}:
            raise OpenFootyCrossSourceFixtureIdentityError(f"{field} has unsupported identity status")
        ka, kb = a["source_kickoff_at_utc"], b["source_kickoff_at_utc"]
        if decision == "EXACT_UTC_MATCH" and (ka is None or kb is None or ka != kb):
            raise OpenFootyCrossSourceFixtureIdentityError(f"{field} exact kickoff claim is false")
        if decision == "KICKOFF_CONFLICT" and (ka is None or kb is None or ka == kb):
            raise OpenFootyCrossSourceFixtureIdentityError(f"{field} kickoff conflict claim is false")
        if decision == "KICKOFF_UNVERIFIABLE" and ka is not None and kb is not None:
            raise OpenFootyCrossSourceFixtureIdentityError(f"{field} kickoff is verifiable")
        canonical_fixture_id = link.get("canonical_fixture_id")
        reviewers, reviewed_at = link.get("reviewer_ids"), link.get("reviewed_at_utc")
        evidence = link.get("evidence_refs")
        if not isinstance(evidence, list) or any(not isinstance(x, str) or not x.strip() for x in evidence):
            raise OpenFootyCrossSourceFixtureIdentityError(f"{field}.evidence_refs must be an array of non-empty strings")
        if status == "approved":
            if has_timezone_assumption and assumption_review != "REVIEWED":
                raise OpenFootyCrossSourceFixtureIdentityError(
                    f"{field} approved link requires explicit review of kickoff timezone assumption"
                )
            if decision != "EXACT_UTC_MATCH":
                raise OpenFootyCrossSourceFixtureIdentityError(f"{field} approved link must have exact kickoff")
            canonical_fixture_id = _uuid(canonical_fixture_id, f"{field}.canonical_fixture_id")
            if canonical_fixture_id in canonical_ids:
                raise OpenFootyCrossSourceFixtureIdentityError("duplicate approved canonical fixture ID")
            canonical_ids.add(canonical_fixture_id)
            if (
                not evidence
                or not isinstance(reviewers, list)
                or len(reviewers) != 1
                or reviewers[0] != PROJECT_OWNER_REVIEWER_ID
            ):
                raise OpenFootyCrossSourceFixtureIdentityError(
                    f"{field} approval requires evidence and the authenticated project owner"
                )
            _utc(reviewed_at, f"{field}.reviewed_at_utc")
            approved += 1
        elif canonical_fixture_id is not None or reviewers is not None or reviewed_at is not None:
            raise OpenFootyCrossSourceFixtureIdentityError(f"{field} unapproved link cannot carry canonical ID or review metadata")
        if status == "candidate" and decision != "EXACT_UTC_MATCH":
            raise OpenFootyCrossSourceFixtureIdentityError(f"{field} candidate requires exact kickoff")
        if status == "blocked" and decision == "EXACT_UTC_MATCH":
            raise OpenFootyCrossSourceFixtureIdentityError(f"{field} exact link cannot be blocked")
    return {"valid": True, "link_count": len(links), "approved_link_count": approved, "writes_performed": 0}


def assess_approved_cross_source_sos_binding(
    *,
    registry: Mapping[str, Any],
    sos_feature: Mapping[str, Any],
    selected_fixture: Mapping[str, Any],
    assessment_time_utc: str,
) -> dict[str, Any]:
    """Require an approved exact link joining SoS source record to selected response."""
    summary = validate_cross_source_fixture_identity_registry(registry)
    freshness = assess_openfooty_sos_freshness(
        sos_feature=sos_feature,
        selected_fixture=selected_fixture,
        assessment_time_utc=assessment_time_utc,
    )
    target = sos_feature.get("target_fixture") if isinstance(sos_feature, Mapping) else None
    canonical = selected_fixture.get("canonical_identity") if isinstance(selected_fixture, Mapping) else None
    source_identity = selected_fixture.get("source_identity") if isinstance(selected_fixture, Mapping) else None
    kickoff = selected_fixture.get("kickoff") if isinstance(selected_fixture, Mapping) else None
    if not all(isinstance(x, Mapping) for x in (target, canonical, source_identity, kickoff)):
        raise OpenFootyCrossSourceFixtureIdentityError("SoS target and selected fixture identities are required")
    sos_source = {
        "source_id": _text(target.get("source_id"), "sos.target_fixture.source_id"),
        "source_fixture_id": _text(target.get("source_record_id"), "sos.target_fixture.source_record_id"),
        "source_record_sha256": _text(target.get("record_hash"), "sos.target_fixture.record_hash"),
        "source_competition_id": _text(target.get("competition_id"), "sos.target_fixture.competition_id"),
        "source_season_id": _text(target.get("season_id"), "sos.target_fixture.season_id"),
        "source_kickoff_at_utc": _utc(target.get("kickoff_utc"), "sos.target_fixture.kickoff_utc"),
    }
    if len(sos_source["source_record_sha256"]) != 64 or any(c not in "0123456789abcdef" for c in sos_source["source_record_sha256"]):
        raise OpenFootyCrossSourceFixtureIdentityError("SoS target record hash must be lowercase SHA-256")
    selected_source_id = _text(source_identity.get("source_id"), "selected.source_identity.source_id")
    selected_source_fixture_id = _text(source_identity.get("source_fixture_id"), "selected.source_identity.source_fixture_id")
    selected_source_hash = _text(source_identity.get("source_record_hash"), "selected.source_identity.source_record_hash")
    if len(selected_source_hash) != 64 or any(c not in "0123456789abcdef" for c in selected_source_hash):
        raise OpenFootyCrossSourceFixtureIdentityError("selected source record hash must be lowercase SHA-256")
    selected_kickoff = _utc(kickoff.get("kickoff_at_utc"), "selected.kickoff.kickoff_at_utc")
    canonical_fixture_id = _uuid(canonical.get("fixture_id"), "selected.canonical_identity.fixture_id")
    home_id = _uuid(canonical.get("home_team_id"), "selected.canonical_identity.home_team_id")
    away_id = _uuid(canonical.get("away_team_id"), "selected.canonical_identity.away_team_id")
    competition_id = _text(selected_fixture.get("competition_id"), "selected.competition_id")
    season_id = _text(selected_fixture.get("season_id"), "selected.season_id")

    matches = []
    for link in registry["links"]:
        if link.get("identity_status") != "approved":
            continue
        sources = (link["source_a"], link["source_b"])
        has_sos = any(
            row.get("source_id") == sos_source["source_id"]
            and row.get("source_fixture_id") == sos_source["source_fixture_id"]
            and row.get("source_record_sha256") == sos_source["source_record_sha256"]
            and row.get("source_competition_id") == sos_source["source_competition_id"]
            and row.get("source_season_id") == sos_source["source_season_id"]
            and _utc(row.get("source_kickoff_at_utc"), "registry.source_kickoff_at_utc", nullable=True) == sos_source["source_kickoff_at_utc"]
            for row in sources
        )
        has_selected = any(
            row.get("source_id") == selected_source_id
            and row.get("source_fixture_id") == selected_source_fixture_id
            and row.get("source_record_sha256") == selected_source_hash
            and _utc(row.get("source_kickoff_at_utc"), "registry.selected_kickoff", nullable=True) == selected_kickoff
            for row in sources
        )
        if has_sos and has_selected:
            matches.append(link)
    if len(matches) != 1:
        raise OpenFootyCrossSourceFixtureIdentityError(
            "No unique approved cross-source link binds the SoS source record to the selected fixture"
        )
    link = matches[0]
    if (
        link["canonical_fixture_id"] != canonical_fixture_id
        or link["canonical_competition_id"] != competition_id
        or link["canonical_season_id"] != season_id
        or link["canonical_home_team_id"] != home_id
        or link["canonical_away_team_id"] != away_id
        or link["kickoff_decision"] != "EXACT_UTC_MATCH"
    ):
        raise OpenFootyCrossSourceFixtureIdentityError("Approved cross-source link canonical fixture tuple mismatch")
    return {
        "status": "APPROVED_EXACT_MATCH",
        "canonical_fixture_id": canonical_fixture_id,
        "source_a": {"source_id": sos_source["source_id"], "source_fixture_id": sos_source["source_fixture_id"]},
        "source_b": {"source_id": selected_source_id, "source_fixture_id": selected_source_fixture_id},
        "registry_summary": summary,
        "feature_eligible": False,
        "freshness_assessed": True,
        "freshness": freshness,
        "writes_performed": 0,
    }
