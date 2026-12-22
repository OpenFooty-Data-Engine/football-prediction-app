"""Read-only validation for the separate OpenFooty unmatched-candidate sidecar.

This diagnostic contract is deliberately not a fixture-selection catalogue.
It exposes no conversion path to picker rows, predictions or ledger entries.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date
from typing import Any, Mapping
from utc_time import StrictUtcError, strict_utc

CONTRACT_VERSION = "openfooty-unmatched-candidate-report-v1"


class OpenFootyUnmatchedReportError(ValueError):
    """An unmatched-candidate diagnostic report is invalid or mis-correlated."""


def _required_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise OpenFootyUnmatchedReportError(f"{field} must be a non-empty string")
    return value.strip()


def _canonical_bytes(value: Any) -> bytes:
    try:
        return json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise OpenFootyUnmatchedReportError("report must contain JSON-safe values") from exc


def _reject_canonical_fields(value: Any, path: str = "candidate") -> None:
    if isinstance(value, Mapping):
        for key, child in value.items():
            if str(key).startswith("canonical_") or key in {
                "selection_ready", "fixture_id", "home_team_id", "away_team_id",
            }:
                raise OpenFootyUnmatchedReportError(
                    f"{path}.{key} is forbidden in a non-selectable diagnostic candidate"
                )
            _reject_canonical_fields(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _reject_canonical_fields(child, f"{path}[{index}]")


def validate_unmatched_candidate_report(
    report: Mapping[str, Any], *, expected_request_id: str,
    expected_calendar_window: Mapping[str, Any], expected_scope: Mapping[str, Any],
) -> dict[str, Any]:
    """Validate request correlation, evidence provenance, counts, pagination and hash."""
    if not isinstance(report, Mapping):
        raise OpenFootyUnmatchedReportError("report must be an object")
    detached = json.loads(_canonical_bytes(dict(report)))
    if detached.get("contract_version") != CONTRACT_VERSION:
        raise OpenFootyUnmatchedReportError("unsupported unmatched-candidate report version")
    if detached.get("request_id") != expected_request_id:
        raise OpenFootyUnmatchedReportError("report request_id does not match the app request")
    if detached.get("source_calendar_window") != dict(expected_calendar_window):
        raise OpenFootyUnmatchedReportError("report calendar window does not match the app request")
    if detached.get("scope") != {
        "competition_ids": sorted(expected_scope.get("competition_ids", [])),
        "season_ids": sorted(expected_scope.get("season_ids", [])),
    }:
        raise OpenFootyUnmatchedReportError("report competition/season scope does not match the app request")
    generated = _required_text(detached.get("generated_at_utc"), "generated_at_utc")
    try:
        strict_utc(generated, field="generated_at_utc")
    except StrictUtcError as error:
        if error.reason == StrictUtcError.NOT_EXPLICIT:
            raise OpenFootyUnmatchedReportError(
                "generated_at_utc must be UTC and end in Z"
            ) from error
        raise OpenFootyUnmatchedReportError(
            "generated_at_utc is not a valid ISO-8601 UTC timestamp"
        ) from error
    try:
        start = date.fromisoformat(expected_calendar_window["start_date"])
        end = date.fromisoformat(expected_calendar_window["end_date"])
    except (ValueError, KeyError, TypeError) as exc:
        raise OpenFootyUnmatchedReportError("request window is invalid") from exc
    if end < start:
        raise OpenFootyUnmatchedReportError("request calendar window is inverted")

    _required_text(detached.get("engine_report_ref"), "engine_report_ref")
    _required_text(detached.get("engine_report_version"), "engine_report_version")
    artifact = detached.get("retained_source_artifact")
    if not isinstance(artifact, Mapping):
        raise OpenFootyUnmatchedReportError("retained_source_artifact is required")
    _required_text(str(artifact.get("artifact_id")), "artifact_id")
    _required_text(str(artifact.get("run_id")), "run_id")
    source_hash = _required_text(artifact.get("sha256"), "retained artifact sha256")
    if len(source_hash) != 64 or any(char not in "0123456789abcdef" for char in source_hash):
        raise OpenFootyUnmatchedReportError("retained artifact sha256 must be lowercase SHA-256")

    candidates = detached.get("candidates")
    summary = detached.get("summary")
    pagination = detached.get("pagination")
    if not isinstance(candidates, list) or not isinstance(summary, Mapping) or not isinstance(pagination, Mapping):
        raise OpenFootyUnmatchedReportError("candidates, summary and pagination are required")
    total = summary.get("total_unmatched")
    if not isinstance(total, int) or isinstance(total, bool) or total < 0:
        raise OpenFootyUnmatchedReportError("summary.total_unmatched must be a non-negative integer")
    counts = summary.get("counts_by_disposition")
    if not isinstance(counts, Mapping) or any(
        not isinstance(value, int) or isinstance(value, bool) or value < 0
        for value in counts.values()
    ):
        raise OpenFootyUnmatchedReportError("counts_by_disposition must contain non-negative integers")
    if sum(counts.values()) != total:
        raise OpenFootyUnmatchedReportError("disposition counts do not reconcile to total_unmatched")

    page_size = pagination.get("page_size")
    offset = pagination.get("offset")
    returned = pagination.get("returned_count")
    page_total = pagination.get("total_count")
    complete = pagination.get("complete")
    next_cursor = pagination.get("next_cursor")
    if not all(isinstance(value, int) and not isinstance(value, bool) and value >= 0
               for value in (page_size, offset, returned, page_total)):
        raise OpenFootyUnmatchedReportError("pagination counts must be non-negative integers")
    if page_size < 1 or page_size > 500 or returned != len(candidates) or page_total != total:
        raise OpenFootyUnmatchedReportError("pagination counts do not match the candidate page")
    if offset + returned > total:
        raise OpenFootyUnmatchedReportError("pagination page exceeds total candidate count")
    expected_complete = offset + returned >= total
    if complete is not expected_complete:
        raise OpenFootyUnmatchedReportError("pagination completeness flag is inconsistent")
    expected_cursor = None if expected_complete else f"offset:{offset + returned}"
    if next_cursor != expected_cursor:
        raise OpenFootyUnmatchedReportError("pagination cursor is inconsistent")

    keys: list[str] = []
    for index, candidate in enumerate(candidates):
        if not isinstance(candidate, Mapping):
            raise OpenFootyUnmatchedReportError(f"candidates[{index}] must be an object")
        _reject_canonical_fields(candidate, f"candidates[{index}]")
        keys.append(_required_text(candidate.get("candidate_key"), f"candidates[{index}].candidate_key"))
        for field in ("source_namespace", "source_native_fixture_id", "source_record_hash",
                      "primary_disposition", "review_status"):
            _required_text(candidate.get(field), f"candidates[{index}].{field}")
        digest = candidate["source_record_hash"]
        if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
            raise OpenFootyUnmatchedReportError(f"candidates[{index}].source_record_hash is invalid")
        blockers = candidate.get("blocker_codes")
        refs = candidate.get("source_evidence_refs")
        if not isinstance(blockers, list) or not blockers or any(not isinstance(x, str) or not x for x in blockers):
            raise OpenFootyUnmatchedReportError(f"candidates[{index}].blocker_codes is required")
        if not isinstance(refs, list) or any(not isinstance(x, str) or not x for x in refs):
            raise OpenFootyUnmatchedReportError(f"candidates[{index}].source_evidence_refs is invalid")
        labels = candidate.get("display_labels")
        if not isinstance(labels, Mapping):
            raise OpenFootyUnmatchedReportError(f"candidates[{index}].display_labels is required")
    if keys != sorted(keys) or len(keys) != len(set(keys)):
        raise OpenFootyUnmatchedReportError("candidate keys must be unique and stably sorted")

    supplied_hash = _required_text(detached.get("payload_sha256"), "payload_sha256")
    unsigned = dict(detached)
    unsigned.pop("payload_sha256", None)
    expected_hash = hashlib.sha256(_canonical_bytes(unsigned)).hexdigest()
    if supplied_hash != expected_hash:
        raise OpenFootyUnmatchedReportError("payload_sha256 does not match report contents")
    return {
        "valid": True,
        "request_id": expected_request_id,
        "total_unmatched": total,
        "returned_count": returned,
        "complete": complete,
        "diagnostic_only": True,
        "picker_rows_created": 0,
        "prediction_inputs_created": 0,
        "ledger_writes_performed": 0,
    }
