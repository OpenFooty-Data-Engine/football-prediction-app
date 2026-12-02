"""Read-only export of app competition/season and provider-link evidence."""
from __future__ import annotations
import argparse
import json
import os
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable
from provider_data_storage import _connect

EXPORT_VERSION = "app-canonical-scope-evidence-export-v1"
LEAGUES_SQL = """SELECT league_id, name, country, competition_type, source_provider, provider_updated_at, collected_at FROM football_leagues ORDER BY league_id"""
SEASONS_SQL = """SELECT season_id, league_id, name, start_date, end_date, is_current, source_provider, provider_updated_at, collected_at FROM football_seasons ORDER BY league_id, season_id"""
APPROVAL_AUDIT_SQL = """SELECT audit_id, link_id, provider, entity_type, provider_entity_id, canonical_entity_id, approval_reason, recorded_at FROM provider_entity_link_approval_audit ORDER BY provider, entity_type, recorded_at, audit_id"""
ENTITY_LINKS_SQL = """
SELECT link.link_id, link.provider, link.entity_type, link.provider_entity_id,
       link.canonical_entity_id, link.first_seen_at, link.last_seen_at,
       (SELECT COUNT(*) FROM provider_entity_link_approval_audit audit
         WHERE audit.link_id=link.link_id AND audit.provider=link.provider
           AND audit.entity_type=link.entity_type
           AND audit.provider_entity_id=link.provider_entity_id
           AND audit.canonical_entity_id=link.canonical_entity_id) AS approval_audit_count,
       (SELECT MAX(audit.recorded_at) FROM provider_entity_link_approval_audit audit
         WHERE audit.link_id=link.link_id AND audit.provider=link.provider
           AND audit.entity_type=link.entity_type
           AND audit.provider_entity_id=link.provider_entity_id
           AND audit.canonical_entity_id=link.canonical_entity_id) AS latest_approval_audit_at,
       (SELECT array_agg(DISTINCT audit.approval_reason) FROM provider_entity_link_approval_audit audit
         WHERE audit.link_id=link.link_id AND audit.provider=link.provider
           AND audit.entity_type=link.entity_type
           AND audit.provider_entity_id=link.provider_entity_id
           AND audit.canonical_entity_id=link.canonical_entity_id) AS approval_reasons
FROM provider_entity_links link
WHERE link.entity_type IN ('league','season','team')
ORDER BY link.entity_type, link.provider, link.provider_entity_id
"""

def _json_value(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    return value

def _rows(cursor) -> list[dict[str, Any]]:
    names = [column.name for column in cursor.description]
    return [{name: _json_value(value) for name, value in zip(names, row)} for row in cursor.fetchall()]

def build_app_canonical_scope_export(connection, *, generated_at_utc: str) -> dict[str, Any]:
    if not isinstance(generated_at_utc, str) or not generated_at_utc.endswith("Z"):
        raise ValueError("generated_at_utc must be explicit UTC ending in Z")
    try:
        instant = datetime.fromisoformat(generated_at_utc[:-1] + "+00:00")
    except ValueError as error:
        raise ValueError("generated_at_utc must be ISO-8601 UTC") from error
    if instant.utcoffset() != timezone.utc.utcoffset(instant):
        raise ValueError("generated_at_utc must be UTC")
    with connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        cursor.execute(LEAGUES_SQL)
        leagues = _rows(cursor)
        cursor.execute(SEASONS_SQL)
        seasons = _rows(cursor)
        cursor.execute(ENTITY_LINKS_SQL)
        links = _rows(cursor)
        cursor.execute(APPROVAL_AUDIT_SQL)
        approval_audit = _rows(cursor)
    for row in links:
        count = int(row.get("approval_audit_count") or 0)
        row["review_evidence_status"] = (
            "NO_APPROVAL_AUDIT" if count == 0
            else "AUDIT_PRESENT_REVIEWER_IDENTITY_NOT_RECORDED"
        )
        row["owner_review_verified"] = False
    return {
        "schema_version": EXPORT_VERSION,
        "generated_at_utc": generated_at_utc,
        "database_access": "READ_ONLY_TRANSACTION",
        "repository_namespace": "football_repository",
        "counts": {"league_rows": len(leagues), "season_rows": len(seasons), "provider_entity_link_rows": len(links), "approval_audit_rows": len(approval_audit)},
        "leagues": leagues, "seasons": seasons, "provider_entity_links": links, "approval_audit": approval_audit,
        "limitations": [
            "IDs are preserved exactly as stored; provider-shaped IDs are not renamed as app-owned canonical IDs.",
            "Legacy approval audit rows do not record reviewer identities and cannot prove single project-owner review.",
            "No app-to-engine competition or season crosswalk is inferred or approved.",
            "Names, season labels, date ranges and neighbouring seasons are not identity join keys.",
        ],
        "writes_performed": 0, "provider_requests_performed": 0,
    }

def export_from_database(database_url: str, *, generated_at_utc: str, connection_factory: Callable[[str], Any] = _connect) -> dict[str, Any]:
    if not database_url:
        raise ValueError("PROVIDER_DATABASE_URL is required.")
    with connection_factory(database_url) as connection:
        return build_app_canonical_scope_export(connection, generated_at_utc=generated_at_utc)

def main() -> int:
    parser = argparse.ArgumentParser(description="Export app canonical competition/season evidence read-only.")
    parser.add_argument("--output", default="reports/openfooty_crosswalk/app_canonical_scope_evidence_export.json")
    args = parser.parse_args()
    generated = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    report = export_from_database(os.environ.get("PROVIDER_DATABASE_URL"), generated_at_utc=generated)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "counts": report["counts"], "writes_performed": 0}, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
