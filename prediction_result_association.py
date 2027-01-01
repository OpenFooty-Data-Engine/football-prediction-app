"""Actual-result association for prediction stages.

Every evaluated prediction stage must be scored against the correct actual
fixture result. This module associates stages with results in a way that is
append-only and versioned:

* stable fixture identity (fixture UUID + kickoff),
* result provenance (source id/url, observed time and a deterministic digest),
* protection against duplicate associations (a stage/result version pair may
  be elected at most once),
* explicit handling of corrected results (a correction is a new result
  version, never an in-place rewrite),
* immutable historical snapshots (a fixture-level evaluation snapshot carries
  its own digest; a later correction cannot silently change it).

SCORES_ONLY stages carry no probabilities and are never eligible for
probability-based scoring; ``probability_evaluable`` and the reasons returned
by ``scoring_exclusion_reason`` make that exclusion explicit.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Iterable, Mapping

from payload_hash import canonical_sha256

SCORES_ONLY_STAGE = "SCORES_ONLY"
MALFORMED_PROBABILITIES = "MALFORMED_PROBABILITIES"
NO_RESULT = "NO_RESULT"
KICKOFF_MISMATCH = "KICKOFF_MISMATCH"
DUPLICATE_ASSOCIATION = "DUPLICATE_ASSOCIATION"

PROBABILITY_SUM_TOLERANCE = 1e-6

# Deterministic projection of a result row: the fields that define what
# actually happened and where it came from. Never includes evaluation-only
# metadata.
RESULT_PAYLOAD_FIELDS = (
    "fixture_id",
    "home_score",
    "away_score",
    "result_basis",
    "recorded_at",
    "evidence_id",
    "source_url",
    "observed_at",
)


class ResultAssociationError(ValueError):
    """A result could not be safely associated with a prediction stage."""


def _score(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def stable_fixture_key(fixture_id: Any, kickoff_at_utc: Any) -> str:
    """Stable identity for a fixture: canonical UUID plus kickoff time.

    A fixture is the same fixture only when the identity and the kickoff agree,
    so a replayed or moved fixture cannot alias a stored stage.
    """
    fixture = str(fixture_id or "").strip()
    if not fixture:
        raise ResultAssociationError("A fixture identity is required.")
    kickoff = str(kickoff_at_utc or "").strip()
    return f"{fixture}:{kickoff}" if kickoff else fixture


def result_record_digest(result: Mapping[str, Any]) -> str:
    """Deterministic digest over the result provenance payload."""
    payload = {
        field: result.get(field) for field in RESULT_PAYLOAD_FIELDS if result.get(field) is not None
    }
    return canonical_sha256(payload)


def _outcome(home_goals: int, away_goals: int) -> str:
    if home_goals > away_goals:
        return "home"
    if home_goals < away_goals:
        return "away"
    return "draw"


def _recorded_at_utc(result: Mapping[str, Any]) -> datetime | None:
    value = result.get("recorded_at") or result.get("valid_at")
    if isinstance(value, bool) or value in (None, ""):
        return None
    try:
        parsed = datetime.fromisoformat(str(value).strip())
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(UTC)


def _utc_text(moment: datetime) -> str:
    timespec = "microseconds" if moment.microsecond else "seconds"
    return moment.isoformat(timespec=timespec).replace("+00:00", "Z")


def elect_latest_result(results: Iterable[Mapping[str, Any]]) -> dict[str, Any] | None:
    """Pick the most recently recorded result, requiring score consistency.

    Mirrors the ledger's verification rule: among results recorded at the same
    latest time the scores must agree, otherwise the result is ambiguous and
    ``None`` is returned (no silent pick).
    """
    rows = [dict(row) for row in results]
    latest_at = max((_recorded_at_utc(row) for row in rows), default=None)
    if latest_at is None:
        return None
    latest = [row for row in rows if _recorded_at_utc(row) == latest_at]
    scores = {
        (_score(row.get("home_score")), _score(row.get("away_score")))
        for row in latest
        if _score(row.get("home_score")) is not None
        and _score(row.get("away_score")) is not None
    }
    if len(scores) != 1:
        return None
    return latest[0]


@dataclass(frozen=True)
class ResultAssociation:
    """One append-only, versioned association of a stage to an actual result."""

    fixture_id: str
    stage: str
    fixture_key: str
    result_version: int
    actual_outcome: str
    home_goals: int
    away_goals: int
    result_source_id: str
    result_source_url: str
    result_record_hash: str
    result_observed_at_utc: str

    @classmethod
    def from_result(
        cls,
        *,
        fixture_id: str,
        stage: str,
        kickoff_at_utc: Any,
        result: Mapping[str, Any],
        result_source_id: str | None = None,
        result_version: int = 1,
    ) -> "ResultAssociation":
        """Build one association from a result row, validating the score."""
        home_goals = _score(result.get("home_score"))
        away_goals = _score(result.get("away_score"))
        if home_goals is None or away_goals is None:
            raise ResultAssociationError(
                "An actual result must carry integer home and away scores."
            )
        return cls(
            fixture_id=str(fixture_id),
            stage=str(stage),
            fixture_key=stable_fixture_key(fixture_id, kickoff_at_utc),
            result_version=result_version,
            actual_outcome=_outcome(home_goals, away_goals),
            home_goals=home_goals,
            away_goals=away_goals,
            result_source_id=str(result_source_id or result.get("evidence_id") or ""),
            result_source_url=str(result.get("source_url") or ""),
            result_record_hash=result_record_digest(result),
            result_observed_at_utc=str(result.get("recorded_at") or "").strip(),
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "fixture_id": self.fixture_id,
            "stage": self.stage,
            "fixture_key": self.fixture_key,
            "result_version": self.result_version,
            "actual_outcome": self.actual_outcome,
            "home_goals": self.home_goals,
            "away_goals": self.away_goals,
            "result_source_id": self.result_source_id,
            "result_source_url": self.result_source_url,
            "result_record_hash": self.result_record_hash,
            "result_observed_at_utc": self.result_observed_at_utc,
        }


def _kickoff_matches(stage: Mapping[str, Any], fixture: Mapping[str, Any]) -> bool:
    stage_kickoff = str(stage.get("kickoff_at_utc") or "").strip()
    fixture_kickoff = str(fixture.get("kickoff_utc") or "").strip()
    return bool(stage_kickoff) and stage_kickoff == fixture_kickoff


def _valid_probability_triple(probabilities: Any) -> bool:
    if not isinstance(probabilities, Mapping) or not probabilities:
        return False
    if "home" in probabilities:
        keys = ("home", "draw", "away")
    elif "home_win" in probabilities:
        keys = ("home_win", "draw", "away_win")
    else:
        return False
    values = [probabilities.get(key) for key in keys]
    if not all(
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and 0.0 <= value <= 1.0
        for value in values
    ):
        return False
    return abs(sum(values) - 1.0) <= PROBABILITY_SUM_TOLERANCE


def scoring_exclusion_reason(stage: Mapping[str, Any]) -> str | None:
    """Why a stage is not eligible for probability-based scoring, or ``None``.

    SCORES_ONLY stages carry no probabilities at all; a partial or otherwise
    malformed triple is likewise ineligible and never silently scored.
    """
    probabilities = stage.get("probabilities")
    if not _valid_probability_triple(probabilities):
        return SCORES_ONLY_STAGE if not probabilities else MALFORMED_PROBABILITIES
    return None


def probability_evaluable(stage: Mapping[str, Any]) -> bool:
    """True when the stage carries a non-empty probability triple."""
    return scoring_exclusion_reason(stage) is None


def build_associations(
    stages: Iterable[Mapping[str, Any]],
    fixtures: Mapping[str, Mapping[str, Any]],
    results_by_fixture: Mapping[str, list[dict[str, Any]]],
) -> tuple[list[ResultAssociation], dict[str, list[str]]]:
    """Elect associations for every stage that has a fixture and a result.

    Returns ``(associations, exclusions)`` where ``exclusions`` maps a fixture
    id to the reasons its stages were skipped (kickoff mismatch, missing or
    ambiguous result). A stage/result version that would be elected twice with
    different outcomes raises ``ResultAssociationError`` (duplicate protection).
    """
    associations: list[ResultAssociation] = []
    exclusions: dict[str, list[str]] = {}
    seen: dict[tuple[str, str, int], str] = {}
    for stage in stages:
        fixture_id = str(stage.get("fixture_id") or "").strip()
        stage_name = str(stage.get("stage") or "").strip()
        if not fixture_id or not stage_name:
            continue
        fixture = fixtures.get(fixture_id)
        if fixture is None or not _kickoff_matches(stage, fixture):
            exclusions.setdefault(fixture_id, []).append(KICKOFF_MISMATCH)
            continue
        result = elect_latest_result(results_by_fixture.get(fixture_id, []))
        if result is None:
            exclusions.setdefault(fixture_id, []).append(NO_RESULT)
            continue
        association = ResultAssociation.from_result(
            fixture_id=fixture_id,
            stage=stage_name,
            kickoff_at_utc=stage.get("kickoff_at_utc"),
            result=result,
        )
        key = (association.fixture_id, association.stage, association.result_version)
        if key in seen:
            if seen[key] != association.result_record_hash:
                raise ResultAssociationError(
                    f"{DUPLICATE_ASSOCIATION}: {key[0]}:{key[1]} resolved to two "
                    "different results at the same version."
                )
            # An identical re-election (e.g. a duplicated stage row) must not
            # produce a second association for the same version.
            continue
        seen[key] = association.result_record_hash
        associations.append(association)
    return associations, exclusions


def apply_result_correction(
    associations: Iterable[ResultAssociation],
    *,
    fixture_id: str,
    stage: str,
    result: Mapping[str, Any],
    kickoff_at_utc: Any,
) -> list[ResultAssociation]:
    """Append a corrected result as a new version, never rewriting history.

    The existing association for the stage keeps its row (and its snapshot);
    the corrected result is appended with ``result_version + 1``. Re-applying
    the same result is idempotent and does not bump the version.
    """
    current = [
        association
        for association in associations
        if association.fixture_id == fixture_id and association.stage == stage
    ]
    latest = max(current, key=lambda association: association.result_version, default=None)
    version = (latest.result_version + 1) if latest else 1
    corrected = ResultAssociation.from_result(
        fixture_id=str(fixture_id),
        stage=str(stage),
        kickoff_at_utc=kickoff_at_utc,
        result=result,
        result_version=version,
    )
    if latest is not None and latest.result_record_hash == corrected.result_record_hash:
        return list(associations)
    return [*list(associations), corrected]


def evaluation_snapshot(
    fixture_rows: Iterable[Mapping[str, Any]],
    *,
    scorer_version: str,
    model_version: str,
    window_start_utc: str,
    window_end_utc: str,
) -> dict[str, Any]:
    """Build an immutable fixture-level evaluation snapshot with its digest.

    The payload is deep-copied and digests are computed over the deterministic
    serialization, so any later mutation of the snapshot is detectable.
    """
    import copy as _copy

    payload = {
        "scorer_version": scorer_version,
        "model_version": model_version,
        "window_start_utc": window_start_utc,
        "window_end_utc": window_end_utc,
        "fixture_rows": _copy.deepcopy([dict(row) for row in fixture_rows]),
    }
    return {
        **payload,
        "snapshot_sha256": canonical_sha256(payload),
        "snapshot_created_at_utc": _utc_text(datetime.now(UTC)),
    }


def verify_snapshot(snapshot: Mapping[str, Any]) -> bool:
    """Reproducible verification of an immutable evaluation snapshot."""
    payload = {
        "scorer_version": snapshot.get("scorer_version"),
        "model_version": snapshot.get("model_version"),
        "window_start_utc": snapshot.get("window_start_utc"),
        "window_end_utc": snapshot.get("window_end_utc"),
        "fixture_rows": snapshot.get("fixture_rows") or [],
    }
    return canonical_sha256(payload) == snapshot.get("snapshot_sha256")


def as_snapshot_rows_dict(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "scorer_version": snapshot.get("scorer_version"),
        "model_version": snapshot.get("model_version"),
        "window_start_utc": snapshot.get("window_start_utc"),
        "window_end_utc": snapshot.get("window_end_utc"),
        "snapshot_sha256": snapshot.get("snapshot_sha256"),
        "payload_json": snapshot.get("fixture_rows") or [],
    }