#!/usr/bin/env python3
"""Read-only pre-flight check for WS2 Prediction Lab (canonical) separation.

The canonical database must no longer carry the application's prediction
stores. Legacy app versions created `public.prediction_ledger` /
`public.prediction_stages` (and the app's `public.schema_migrations` runner
log) co-located in the canonical `openfooty` database. The Prediction Lab now
uses its own database via `OPENFOOTY_PREDICTION_DATABASE_URL`.

This script never mutates anything. It verifies the preconditions and prints
the exact DDL the operator may run (DROP DDL) once approval is given.

Exit codes: 0 all-PASS (separation ready), 1 a precondition FAILED, 2 error.
"""
from __future__ import annotations

import argparse
import sys

import psycopg

LEGACY_LEDGER = "public.prediction_ledger"
LEGACY_STAGES = "public.prediction_stages"
LEGACY_RUNNER_LOG = "public.schema_migrations"
LAB_TABLES = ("prediction_ledger", "prediction_stages")

# Operator DDL printed at the end. Kept as a constant so tests can drift-guard
# it: exactly the two legacy stores + the app's own runner log, all in the
# public schema of the canonical database (the engine's openfooty.* ledger is
# never referenced here).
RECOMMENDED_DROP_DDL = (
    'DROP TABLE IF EXISTS "public"."schema_migrations";',
    'DROP TABLE IF EXISTS "public"."prediction_ledger";',
    'DROP TABLE IF EXISTS "public"."prediction_stages";',
)

DISALLOWED = {"write", "insert", "update", "delete", "drop", "apply", "truncate", "create role"}


def _connect(url: str, *, read_only: bool) -> psycopg.Connection:
    conn = psycopg.connect(url, connect_timeout=20)
    conn.read_only = read_only
    return conn


def _table_counts(conn: psycopg.Connection) -> dict[str, int | None]:
    with conn.cursor() as cursor:
        out: dict[str, int | None] = {}
        for name in (LEGACY_LEDGER, LEGACY_STAGES):
            cursor.execute(
                "SELECT to_regclass(%s)",
                (name,),
            )
            reg = cursor.fetchone()[0]
            if not reg:
                out[name] = None
                continue
            cursor.execute(f'SELECT count(*) FROM "{name.split(".")[0]}"."{name.split(".")[1]}"')
            out[name] = cursor.fetchone()[0]
        return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--canonical-url", required=True, help="canonical database URL (read-only use)")
    parser.add_argument("--lab-url", required=True, help="Prediction Lab database URL")
    args = parser.parse_args()

    failures: list[str] = []
    passed = 0

    def check(label: str, ok: bool, detail: str = "") -> None:
        nonlocal passed, failures
        if ok:
            passed += 1
            print("  PASS " + label)
        else:
            failures.append(f"{label}: {detail}")

    with _connect(args.canonical_url, read_only=True) as canonical:
        counts = _table_counts(canonical)
        for name, count in counts.items():
            if count is None:
                print(f"  INFO {name}: absent (already separated)")
            else:
                print(f"  INFO {name}: present, rows={count}")

    with _connect(args.lab_url, read_only=True) as lab:
        with lab.cursor() as cursor:
            for table in LAB_TABLES:
                cursor.execute("SELECT to_regclass(%s)", (table,))
                check(
                    f"lab {table} present",
                    cursor.fetchone()[0] is not None,
                    "the Lab must own its store before canonical tables are removed",
                )

    absent_ok = all(count in (None, 0) for count in counts.values())
    check(
        "canonical legacy stores empty/absent",
        absent_ok,
        "canonical public.prediction_ledger/prediction_stages must be empty",
    )

    if not failures:
        print()
        print("Operator DROP DDL (do not run from this script; run after approval):")
        print()
        for statement in RECOMMENDED_DROP_DDL:
            print(statement)
        print("-- Re-creation is never needed: the Lab owns its stores now.")

    print(f"\n{passed} passed, {len(failures)} failed")
    for failure in failures:
        print("  FAIL " + failure)
    return 1 if failures else 0


if __name__ == "__main__":
    for token in DISALLOWED:
        if token in " ".join(sys.argv[1:]):
            print("refusing: this tool is read-only; no operation flags are accepted")
            raise SystemExit(2)
    raise SystemExit(main())