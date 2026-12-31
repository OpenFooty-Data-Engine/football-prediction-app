"""Read-only readiness check for the credential the app uses.

Run this where the credential already lives, so the value never has to be
copied anywhere:

    OPENFOOTY_APP_READONLY_DATABASE_URL='postgresql://...' \\
        python scripts/check_neon_readonly.py

It answers the question the app cannot: is the database reachable, does the
role hold SELECT on each object the app reads, and does the data contain
fixtures the app could show. It never prints the URL, the password or row
contents, and it only issues SELECT and catalogue queries.
"""
from __future__ import annotations

import argparse
import os
import sys

VIEWS = (
    "openfooty.v_prediction_fixtures",
    "openfooty.v_prediction_results",
    "openfooty.v_prediction_team_statistics",
    "openfooty.v_prediction_player_statistics",
    "openfooty.v_prediction_availability",
    "openfooty.v_prediction_tactical_assessments",
    "openfooty.v_prediction_tactical_profiles",
    "openfooty.v_prediction_data_readiness",
)
# Phase 2 (WS2): the prediction stores are owned by the separate Lab
# database (OPENFOOTY_PREDICTION_DATABASE_URL), never co-located in the
# canonical DB. Their canonical presence is legacy contamination.
LEGACY_OBJECTS = ("public.prediction_stages", "public.prediction_ledger")


def _connect(url: str):
    import psycopg

    return psycopg.connect(url, connect_timeout=20)


def _scalar(cursor, sql: str):
    cursor.execute(sql)
    row = cursor.fetchone()
    return row[0] if row else None


def _object_report(cursor, name: str) -> dict:
    schema, _, relation = name.partition(".")
    exists = _scalar(
        cursor,
        "select count(*) from pg_class c join pg_namespace n on n.oid = c.relnamespace "
        f"where n.nspname = '{schema}' and c.relname = '{relation}'",
    )
    if not exists:
        return {"name": name, "exists": False}
    readable = _scalar(
        cursor, f"select has_table_privilege(current_user, '{name}', 'SELECT')"
    )
    rows = None
    if readable:
        rows = _scalar(cursor, f"select count(*) from {name}")
    return {"name": name, "exists": True, "readable": bool(readable), "rows": rows}


def run(url: str) -> int:
    try:
        connection = _connect(url)
    except Exception as error:
        diag = getattr(error, "diag", None)
        print("CONNECT: FAILED")
        print(f"  error: {type(error).__name__}")
        print(f"  sqlstate: {getattr(diag, 'sqlstate', None) or 'not provided'}")
        # The server's own sentence names the role, never the password.
        for line in str(error).splitlines():
            if "authentication failed" in line or "does not exist" in line:
                print(f"  server: {line.strip()[:200]}")
                break
        print()
        print("A password failure and a missing role are reported identically by")
        print("Neon's pooler. Confirm the role exists on this branch and reset its")
        print("password in the console, then re-run this check.")
        return 2

    problems = 0
    with connection:
        with connection.cursor() as cursor:
            print("CONNECT: OK")
            print(f"  user: {_scalar(cursor, 'select current_user')}")
            print(f"  database: {_scalar(cursor, 'select current_database()')}")
            print(f"  server: {str(_scalar(cursor, 'select version()')).split(',')[0]}")
            print(f"  search_path: {_scalar(cursor, 'show search_path')}")
            print()

            print("OBJECTS")
            for name in VIEWS:
                report = _object_report(cursor, name)
                if not report["exists"]:
                    problems += 1
                    print(f"  MISSING     {name}")
                elif not report["readable"]:
                    problems += 1
                    print(f"  NO SELECT   {name}")
                else:
                    print(f"  ok          {name}  rows={report['rows']}")
            print()

            print("LEGACY CO-LOCATED STORES (WS2)")
            for name in LEGACY_OBJECTS:
                report = _object_report(cursor, name)
                if not report["exists"]:
                    print(f"  absent      {name}  (separated)")
                elif not report["readable"]:
                    print(f"  ok          {name}  (not readable by this role)")
                elif report["rows"] in (0, None):
                    print(f"  ok          {name}  rows={report['rows']}  (empty; operator may drop)")
                else:
                    problems += 1
                    print(f"  CONTAMINATED {name}  rows={report['rows']}  (Lab must use its own DB)")
            print()

            print("FIXTURES")
            try:
                total = _scalar(cursor, "select count(*) from openfooty.v_prediction_fixtures")
                newest = _scalar(
                    cursor, "select max(kickoff_utc) from openfooty.v_prediction_fixtures"
                )
                upcoming = _scalar(
                    cursor,
                    "select count(*) from openfooty.v_prediction_fixtures "
                    "where kickoff_utc > now()",
                )
                print(f"  total: {total}")
                print(f"  newest kickoff: {newest}")
                print(f"  kickoff after now(): {upcoming}")
                if not upcoming:
                    print(
                        "  note: the app filters on kickoff after now, so it will show "
                        "no upcoming fixtures until newer rows exist."
                    )
            except Exception as error:
                problems += 1
                print(f"  could not read fixtures: {type(error).__name__}")

    print()
    print("RESULT:", "ok" if not problems else f"{problems} problem(s)")
    return 0 if not problems else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-url",
        default=os.environ.get("OPENFOOTY_APP_READONLY_DATABASE_URL")
        or os.environ.get("DATABASE_URL", ""),
        help="Read-only URL. Defaults to the environment; never printed.",
    )
    args = parser.parse_args(argv)
    url = str(args.database_url or "").strip()
    if not url:
        print(
            "No database URL. Set OPENFOOTY_APP_READONLY_DATABASE_URL or pass "
            "--database-url.",
            file=sys.stderr,
        )
        return 2
    return run(url)


if __name__ == "__main__":
    sys.exit(main())
