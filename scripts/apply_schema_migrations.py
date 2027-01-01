#!/usr/bin/env python3
"""List or apply pending PostgreSQL schema migrations.

Dry-run by default: prints what would run and changes nothing. Pass ``--apply``
to execute the pending migrations and record their versions.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg

from database_connection import connect as connect_database
from schema_migrations import ADVISORY_LOCK_KEY, ensure_schema, pending_migrations


def read_applied_versions(database_url: str) -> set[int]:
    """Read recorded versions; a missing table means nothing has run yet."""
    try:
        with connect_database(database_url, read_only=True) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT version FROM schema_migrations")
                return {int(row[0]) for row in cursor.fetchall()}
    except psycopg.errors.UndefinedTable:
        return set()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        # Deliberately NO ``DATABASE_URL`` fallback: that variable holds the
        # operational (canonical) credential and must never become a Prediction
        # Lab migration target. Operators pass the dedicated Lab URL explicitly.
        "--database-url",
        default=os.getenv("OPENFOOTY_PREDICTION_DATABASE_URL") or "",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply the pending migrations. Without this flag nothing is written.",
    )
    args = parser.parse_args(argv)

    if not args.database_url:
        print(
            "No Prediction Lab URL. Pass --database-url or set "
            "OPENFOOTY_PREDICTION_DATABASE_URL; refusing to fall back to "
            "DATABASE_URL (the operational database is not a Lab target).",
            file=sys.stderr,
        )
        return 2

    if not args.apply:
        pending = pending_migrations(read_applied_versions(args.database_url))
        print(f"{len(pending)} pending migration(s):")
        for migration in pending:
            print(f"  {migration.version}: {migration.name}")
        return 0

    with connect_database(args.database_url) as connection:
        with connection.cursor() as cursor:
            # Two deploys must not apply the same migration concurrently. The lock
            # is transaction-scoped, so it is released when this block commits.
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", (ADVISORY_LOCK_KEY,))
            applied = ensure_schema(cursor)
    if applied:
        print(f"Applied migrations: {', '.join(str(version) for version in applied)}")
    else:
        print("No pending migrations.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
