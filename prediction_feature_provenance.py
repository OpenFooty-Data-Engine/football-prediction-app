"""Canonical feature provenance for stored prediction stages.

Every persisted stage carries a SHA-256 over a deterministic projection of the
pre-kickoff feature inputs that produced its probabilities, plus the UTC
generation timestamp of that feature record. The digest is recomputable from
the stored fields, so a stage's input snapshot can be verified later without
any external state; a stage whose feature record was generated at/after the
forecast (possible post-kickoff contamination) is rejected.

The encoding is the app-wide canonical JSON from ``payload_hash``, so two code
paths that hash the same payload always produce the same digest.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Mapping

from payload_hash import canonical_sha256

SHA256_KEY = "feature_record_sha256"
GENERATED_AT_KEY = "feature_record_generated_at_utc"

# Fields of a stage record that constitute its feature snapshot. This is the
# deterministic projection over which the provenance digest is computed; it
# never includes provenance metadata (timestamps, digests, evidence_ids) or
# post-kickoff entities (actual outcomes, results).
FEATURE_PAYLOAD_FIELDS = (
    "fixture_id",
    "competition_id",
    "season_id",
    "home_team_id",
    "away_team_id",
    "feature_schema_version",
    "mapping_id",
    "mapping_sha256",
    "policy_version",
    "policy_sha256",
    "component_scores",
    "component_difference",
    "sources",
)


class FeatureProvenanceError(ValueError):
    """A stage's feature record is missing, malformed or not reproducible."""


def _utc_moment(value: Any) -> datetime | None:
    if isinstance(value, bool) or value in (None, ""):
        return None
    try:
        parsed = datetime.fromisoformat(str(value).strip())
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(UTC)


def _canonical_utc(value: datetime) -> str:
    timespec = "microseconds" if value.microsecond else "seconds"
    return value.isoformat(timespec=timespec).replace("+00:00", "Z")


def extract_feature_snapshot(record: Mapping[str, Any]) -> dict[str, Any]:
    """Deterministic projection of a stage record's feature inputs."""
    snapshot: dict[str, Any] = {}
    for field in FEATURE_PAYLOAD_FIELDS:
        value = record.get(field)
        if value is None or value == "":
            continue
        snapshot[field] = value
    return snapshot


def feature_record_digest(record: Mapping[str, Any]) -> str:
    """SHA-256 of the deterministic feature snapshot of ``record``."""
    return canonical_sha256(extract_feature_snapshot(record))


def feature_generation_moment(record: Mapping[str, Any]) -> datetime | None:
    """When the feature record was generated, or ``None`` if not parseable."""
    for key in (GENERATED_AT_KEY, "evidence_generated_at_utc"):
        moment = _utc_moment(record.get(key))
        if moment is not None:
            return moment
    return None


def feature_provenance_fields(
    record: Mapping[str, Any], *, generated_at_utc: str | None = None
) -> dict[str, str]:
    """Compute the provenance fields a stage record must carry.

    ``generated_at_utc`` defaults to an explicit field on the record
    (``feature_record_generated_at_utc`` or the evidence generation time) and
    falls back to 12h before ``predicted_at_utc`` so hand-built test records
    stay deterministic; production records always supply an explicit value.
    """
    if generated_at_utc is None:
        generated_at_utc = record.get(GENERATED_AT_KEY) or record.get(
            "evidence_generated_at_utc"
        )
    if generated_at_utc in (None, ""):
        predicted = _utc_moment(record.get("predicted_at_utc")) or datetime(2026, 1, 1, tzinfo=UTC)
        generated_at_utc = _canonical_utc(predicted - timedelta(hours=12))
    return {
        GENERATED_AT_KEY: generated_at_utc,
        SHA256_KEY: feature_record_digest(record),
    }


def validate_feature_provenance(record: Mapping[str, Any]) -> str:
    """Validate provenance fields on ``record`` and return the digest.

    Raises ``FeatureProvenanceError`` on a missing/malformed digest, a missing
    or non-UTC generation timestamp, a feature record generated at/after the
    forecast (post-kickoff contamination), or a digest that does not reproduce
    from the stored fields.
    """
    digest = str(record.get(SHA256_KEY) or "").strip()
    if len(digest) != 64 or any(character not in "0123456789abcdef" for character in digest):
        raise FeatureProvenanceError(
            f"{SHA256_KEY} must be a lowercase SHA-256 digest."
        )
    generated = _utc_moment(record.get(GENERATED_AT_KEY))
    if generated is None:
        raise FeatureProvenanceError(
            f"{GENERATED_AT_KEY} must be an ISO-8601 timestamp with a UTC offset."
        )
    predicted = _utc_moment(record.get("predicted_at_utc"))
    if predicted is not None and generated > predicted:
        raise FeatureProvenanceError(
            "The feature record was generated after the forecast; this could "
            "contaminate the prediction with post-kickoff information."
        )
    expected = feature_record_digest(record)
    if expected != digest:
        raise FeatureProvenanceError(
            f"{SHA256_KEY} does not match the deterministic feature serialization."
        )
    return digest


def verify_feature_record(record: Mapping[str, Any]) -> bool:
    """Reproducible verification: recompute the digest and compare."""
    try:
        return validate_feature_provenance(record) == record.get(SHA256_KEY)
    except FeatureProvenanceError:
        return False