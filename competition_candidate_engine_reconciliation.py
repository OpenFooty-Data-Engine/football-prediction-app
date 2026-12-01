"""Reconcile retained crosswalk candidates against the pinned engine catalogue.

This is a read-only evidence comparison. Exact title-label overlap is only a
manual-review hint; it never creates a canonical competition or season join.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

DEFAULT_OUTPUT_DIR = "reports/competition_candidate_reconciliation"


def _normalise_label(value: Any) -> str:
    return re.sub(r"\\s+", " ", re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold())).strip()


def _contains_exact_label(candidate: Any, official_title: Any) -> bool:
    label = _normalise_label(candidate)
    title = _normalise_label(official_title)
    return bool(label and title and f" {label} " in f" {title} ")


def build_candidate_engine_reconciliation(
    crosswalk_report: Mapping[str, Any],
    engine_catalogue: Mapping[str, Any],
    *,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    """Compare retained candidate evidence with engine labels without linking IDs."""
    catalogue = crosswalk_report.get("provider_independent_catalogue")
    if not isinstance(catalogue, Mapping):
        catalogue = {}
    candidates = catalogue.get("canonical_seed_review_candidates")
    if not isinstance(candidates, list):
        candidates = []
    engine_rows = engine_catalogue.get("competitions")
    if not isinstance(engine_rows, list):
        engine_rows = []

    output_rows: list[dict[str, Any]] = []
    for candidate in candidates:
        if not isinstance(candidate, Mapping):
            continue
        candidate_name = candidate.get("competition_name")
        sources = candidate.get("sources")
        if not isinstance(sources, list):
            sources = []
        season_evidence = candidate.get("season_evidence")
        if not isinstance(season_evidence, Mapping):
            season_evidence = {}
        season_records = season_evidence.get("season_records")
        if not isinstance(season_records, list):
            season_records = []
        shared_years = sorted({
            int(year)
            for year in season_evidence.get("shared_start_years", [])
            if isinstance(year, int) and not isinstance(year, bool)
        }) if isinstance(season_evidence.get("shared_start_years"), list) else []

        title_overlaps = [
            {
                "engine_competition_id": row.get("competition_id"),
                "engine_season_id": row.get("season_id"),
                "official_title": row.get("official_title"),
                "official_authority": row.get("official_authority"),
                "engine_season_label": row.get("season"),
            }
            for row in engine_rows
            if isinstance(row, Mapping)
            and _contains_exact_label(candidate_name, row.get("official_title"))
        ]
        engine_start_years = {
            int(str(row.get("season") or "").split("/", 1)[0])
            for row in engine_rows
            if isinstance(row, Mapping)
            and str(row.get("season") or "").split("/", 1)[0].isdigit()
        }
        season_year_overlap = bool(set(shared_years) & engine_start_years)
        provider_evidence = []
        for source in sources:
            if not isinstance(source, Mapping):
                continue
            provider_seasons = source.get("seasons")
            if not isinstance(provider_seasons, list):
                provider_seasons = []
            provider_evidence.append({
                "provider": source.get("provider"),
                "provider_competition_id": source.get("provider_competition_id"),
                "competition_name": source.get("competition_name"),
                "country": source.get("country"),
                "competition_type": source.get("competition_type"),
                "observation_count": source.get("observation_count"),
                "seasons": [dict(row) for row in provider_seasons if isinstance(row, Mapping)],
            })

        if len(title_overlaps) == 1:
            overlap_status = "ONE_EXACT_TITLE_LABEL_OVERLAP_MANUAL_REVIEW_ONLY"
        elif len(title_overlaps) > 1:
            overlap_status = "MULTIPLE_EXACT_TITLE_LABEL_OVERLAPS_AMBIGUOUS"
        else:
            overlap_status = "NO_EXACT_TITLE_LABEL_OVERLAP"

        output_rows.append({
            "candidate_competition_name": candidate_name,
            "candidate_country": candidate.get("country"),
            "candidate_provider_count": candidate.get("provider_count", len(provider_evidence)),
            "candidate_providers": list(candidate.get("providers") or []),
            "competition_type_evidence": dict(candidate.get("competition_type_evidence") or {}),
            "season_evidence_status": season_evidence.get("status"),
            "shared_start_years": shared_years,
            "provider_season_records": [dict(row) for row in season_records if isinstance(row, Mapping)],
            "provider_evidence": provider_evidence,
            "engine_title_overlap_status": overlap_status,
            "engine_title_overlaps": title_overlaps,
            "country_alignment_status": "NOT_COMPARABLE_ENGINE_CATALOGUE_HAS_AUTHORITY_NOT_COUNTRY",
            "season_alignment_status": (
                "START_YEAR_OVERLAP_ONLY_NOT_EXACT_SEASON_IDENTITY"
                if season_year_overlap else "NO_SHARED_START_YEAR_EVIDENCE"
            ),
            "provider_independence_status": "NOT_ASSESSED",
            "review_status": "MANUAL_REVIEW_REQUIRED",
            "canonical_engine_competition_id": None,
            "canonical_engine_season_id": None,
            "canonical_join_approved": False,
            "automatic_approval": False,
            "provider_links_created": False,
        })

    output_rows.sort(key=lambda row: _normalise_label(row.get("candidate_competition_name")))
    overlap_count = sum(bool(row["engine_title_overlaps"]) for row in output_rows)
    return {
        "schema_version": 1,
        "report_type": "competition_candidate_engine_reconciliation",
        "generated_at_utc": generated_at_utc or datetime.now(timezone.utc).isoformat(),
        "source_crosswalk_audit_generated_at": crosswalk_report.get("generated_at_utc"),
        "engine_catalogue_generated_at": engine_catalogue.get("generated_at_utc"),
        "engine_catalogue_version": engine_catalogue.get("catalogue_version"),
        "summary": {
            "candidate_count": len(output_rows),
            "candidates_with_exact_title_label_overlap": overlap_count,
            "candidates_without_exact_title_label_overlap": len(output_rows) - overlap_count,
            "provider_independence_assessed": 0,
            "approved_canonical_joins": 0,
            "automatic_approvals": 0,
            "provider_links_created": 0,
        },
        "policy": {
            "exact_title_overlap_is_not_identity_proof": True,
            "country_must_be_explicitly_comparable": True,
            "provider_native_ids_are_evidence_only": True,
            "shared_start_year_is_not_exact_season_identity": True,
            "provider_independence_requires_upstream_lineage": True,
            "no_imputation": True,
            "canonical_or_provider_writes": False,
        },
        "candidates": output_rows,
    }


def write_candidate_engine_reconciliation(
    crosswalk_path: str = "reports/free_fixture_crosswalk_audit/latest.json",
    engine_catalogue_path: str = "config/engine_competition_season_scope_catalogue_2026-11-30.json",
    output_dir: str = DEFAULT_OUTPUT_DIR,
) -> dict[str, Any]:
    crosswalk_report = json.loads(Path(crosswalk_path).read_text(encoding="utf-8"))
    engine_catalogue = json.loads(Path(engine_catalogue_path).read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc)
    report = build_candidate_engine_reconciliation(
        crosswalk_report, engine_catalogue, generated_at_utc=now.isoformat()
    )
    destination = Path(output_dir)
    archive = destination / "archive"
    archive.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(report, indent=2, sort_keys=True) + "\\n"
    (destination / "latest.json").write_text(encoded, encoding="utf-8")
    (archive / f"{now.strftime('%Y%m%dT%H%M%SZ')}.json").write_text(encoded, encoding="utf-8")

    lines = [
        "# Competition candidate / engine catalogue reconciliation",
        "",
        f"Generated: {report['generated_at_utc']}",
        f"Crosswalk source: {report['source_crosswalk_audit_generated_at']}",
        f"Engine catalogue: {report['engine_catalogue_version']}",
        "",
        "| Measure | Count |",
        "|---|---:|",
    ]
    for key, value in report["summary"].items():
        lines.append(f"| {key} | {value} |")
    lines.extend(["", "## Candidate review", ""])
    for row in report["candidates"]:
        lines.append(f"### {row['candidate_competition_name']} — {row['candidate_country']}")
        lines.append(f"- Engine title overlap: {row['engine_title_overlap_status']}")
        for overlap in row["engine_title_overlaps"]:
            lines.append(
                f"- Potential catalogue row only: {overlap['engine_competition_id']} / "
                f"{overlap['engine_season_id']} — {overlap['official_title']}"
            )
        lines.append(f"- Season evidence: {row['season_alignment_status']}")
        lines.append(f"- Provider independence: {row['provider_independence_status']}")
        lines.append("- Canonical join approved: false")
        lines.append("")
    (destination / "latest.md").write_text("\\n".join(lines) + "\\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    result = write_candidate_engine_reconciliation()
    print(json.dumps(result["summary"], sort_keys=True))
