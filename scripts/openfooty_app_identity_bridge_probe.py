"""Manual read-only lookup for the OpenFooty Engine-to-App team identity bridge.

This probe never creates or approves bridge mappings. It returns only the four
named clubs, their App team IDs, provider links and approval-audit evidence.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

TARGET_ALIASES = {
    "everton": ("everton", "everton fc"),
    "fulham": ("fulham", "fulham fc"),
    "millwall": ("millwall", "millwall fc"),
    "sheffield united": (
        "sheffield united",
        "sheffield united fc",
        "sheffield utd",
    ),
}
ENGINE_CANONICAL_UUID_CANDIDATES = {
    "everton": "9a1b3a22-3f75-4e27-ab05-244db9bcf971",
    "fulham": "afc8affa-f823-454d-baee-826ec761f2d0",
    "millwall": "54f4c917-95c6-4237-8944-fbd086298a46",
    "sheffield united": "5978881f-513f-475f-a404-14d900cbff6c",
}
ALL_ALIASES = tuple(
    sorted({alias for aliases in TARGET_ALIASES.values() for alias in aliases})
)

SQL_SELECT_TEAMS = """
SELECT team_id, name, short_name, country, source_provider,
       provider_updated_at, collected_at
FROM football_teams
WHERE lower(btrim(name)) = ANY(%s)
   OR lower(btrim(short_name)) = ANY(%s)
ORDER BY lower(btrim(name)), source_provider, team_id
""".strip()

SQL_SELECT_LINKS = """
SELECT link_id, provider, entity_type, provider_entity_id,
       canonical_entity_id, first_seen_at, last_seen_at
FROM provider_entity_links
WHERE entity_type = 'team' AND canonical_entity_id = ANY(%s)
ORDER BY canonical_entity_id, provider, provider_entity_id
""".strip()

SQL_SELECT_APPROVAL_AUDIT = """
SELECT link_id, provider, entity_type, provider_entity_id,
       canonical_entity_id, approval_reason, recorded_at
FROM provider_entity_link_approval_audit
WHERE entity_type = 'team' AND canonical_entity_id = ANY(%s)
ORDER BY canonical_entity_id, recorded_at, link_id
""".strip()


def _iso(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat()
    return value


def _safe_team_row(row: dict[str, Any]) -> dict[str, Any]:
    allowed = (
        "team_id",
        "name",
        "short_name",
        "country",
        "source_provider",
        "provider_updated_at",
        "collected_at",
    )
    return {key: _iso(row.get(key)) for key in allowed}


def _safe_link_row(row: dict[str, Any]) -> dict[str, Any]:
    allowed = (
        "link_id",
        "provider",
        "entity_type",
        "provider_entity_id",
        "canonical_entity_id",
        "first_seen_at",
        "last_seen_at",
    )
    return {key: _iso(row.get(key)) for key in allowed}


def _safe_audit_row(row: dict[str, Any]) -> dict[str, Any]:
    allowed = (
        "link_id",
        "provider",
        "entity_type",
        "provider_entity_id",
        "canonical_entity_id",
        "approval_reason",
        "recorded_at",
    )
    return {key: _iso(row.get(key)) for key in allowed}


def build_report(
    team_rows: list[dict[str, Any]],
    link_rows: list[dict[str, Any]],
    approval_rows: list[dict[str, Any]],
    retrieved_at_utc: datetime | None = None,
) -> dict[str, Any]:
    retrieved_at_utc = retrieved_at_utc or datetime.now(timezone.utc)
    teams: list[dict[str, Any]] = []

    for canonical_name, aliases in TARGET_ALIASES.items():
        alias_set = set(aliases)
        matched = [
            row
            for row in team_rows
            if str(row.get("name") or "").strip().lower() in alias_set
            or str(row.get("short_name") or "").strip().lower() in alias_set
        ]
        by_team_id: dict[str, list[dict[str, Any]]] = {}
        for row in matched:
            team_id = str(row.get("team_id") or "").strip()
            if team_id:
                by_team_id.setdefault(team_id, []).append(row)

        candidate_ids = sorted(by_team_id)
        if not candidate_ids:
            status = "not_found"
        elif len(candidate_ids) == 1:
            status = "single_candidate"
        else:
            status = "ambiguous_multiple_app_team_ids"

        links = [
            row for row in link_rows
            if str(row.get("canonical_entity_id") or "") in candidate_ids
        ]
        audits = [
            row for row in approval_rows
            if str(row.get("canonical_entity_id") or "") in candidate_ids
        ]

        teams.append(
            {
                "team": canonical_name,
                "engine_canonical_uuid_candidate": ENGINE_CANONICAL_UUID_CANDIDATES[
                    canonical_name
                ],
                "app_team_id_status": status,
                "app_team_id_candidate_count": len(candidate_ids),
                "app_team_id_candidates": [
                    {
                        "team_id": team_id,
                        "records": [
                            _safe_team_row(row) for row in by_team_id[team_id]
                        ],
                    }
                    for team_id in candidate_ids
                ],
                "provider_link_evidence": [
                    _safe_link_row(row) for row in links
                ],
                "provider_link_approval_audit_evidence": [
                    _safe_audit_row(row) for row in audits
                ],
                "openfooty_app_bridge_mapping_approved": False,
            }
        )

    return {
        "schema_version": 1,
        "status": "complete",
        "source": "read_only_cockroachdb_probe",
        "retrieved_at_utc": retrieved_at_utc.astimezone(timezone.utc).isoformat(),
        "target_names": list(TARGET_ALIASES),
        "read_only_transaction": True,
        "writes_performed": False,
        "bridge_mappings_created": 0,
        "owner_approvals_performed": 0,
        "teams": teams,
        "limitations": [
            "Provider-link rows and approval-audit rows are evidence only.",
            "This probe does not approve or populate the OpenFooty App identity bridge.",
            "A single App team_id candidate still requires owner review against canonical identity evidence.",
        ],
    }


def run_probe(
    database_url: str | None,
    connect: Callable[[str], Any] | None = None,
    retrieved_at_utc: datetime | None = None,
) -> dict[str, Any]:
    if not database_url or not database_url.strip():
        raise ValueError("PROVIDER_DATABASE_URL is required")

    if connect is None:
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise RuntimeError("psycopg is not installed") from exc

        def connect(url: str) -> Any:
            return psycopg.connect(
                url,
                row_factory=dict_row,
                connect_timeout=10,
            )

    connection = connect(database_url)
    cursor = None
    try:
        cursor = connection.cursor()
        cursor.execute("SET TRANSACTION READ ONLY")
        cursor.execute("SET statement_timeout = '10s'")
        cursor.execute(SQL_SELECT_TEAMS, (list(ALL_ALIASES), list(ALL_ALIASES)))
        team_rows = list(cursor.fetchall())

        candidate_ids = sorted(
            {
                str(row.get("team_id") or "").strip()
                for row in team_rows
                if str(row.get("team_id") or "").strip()
            }
        )
        link_rows: list[dict[str, Any]] = []
        approval_rows: list[dict[str, Any]] = []
        if candidate_ids:
            cursor.execute(SQL_SELECT_LINKS, (candidate_ids,))
            link_rows = list(cursor.fetchall())
            cursor.execute(SQL_SELECT_APPROVAL_AUDIT, (candidate_ids,))
            approval_rows = list(cursor.fetchall())

        return build_report(
            team_rows,
            link_rows,
            approval_rows,
            retrieved_at_utc=retrieved_at_utc,
        )
    finally:
        if cursor is not None:
            cursor.close()
        try:
            connection.rollback()
        finally:
            connection.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    try:
        report = run_probe(os.environ.get("PROVIDER_DATABASE_URL"))
    except Exception as exc:  # Do not print exception text; it may contain a URL.
        report = {
            "schema_version": 1,
            "status": "error",
            "error_type": type(exc).__name__,
            "diagnostic": "Read-only identity probe failed; connection details suppressed.",
            "writes_performed": False,
            "bridge_mappings_created": 0,
            "owner_approvals_performed": 0,
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        print(json.dumps({"status": "error", "error_type": type(exc).__name__}))
        return 1

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "status": report["status"],
                "team_count": len(report["teams"]),
                "writes_performed": False,
                "bridge_mappings_created": 0,
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
