#!/usr/bin/env python3
"""Report what bounded retention would delete from a report archive.

Dry-run by default. Pass ``--apply`` to delete the selected files.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from report_retention import (
    ARCHIVE_LIMIT,
    MAX_DELETIONS_PER_RUN,
    list_report_archives,
    prune_report_archives,
    select_expired_archives,
)

OWNER_REPO = "OpenFooty-Data-Engine/football-prediction-app"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--report",
        default="streamlit_runtime_logs",
        help="Any report family under reports/.",
    )
    parser.add_argument("--keep", type=int, default=ARCHIVE_LIMIT)
    parser.add_argument("--max-deletions", type=int, default=MAX_DELETIONS_PER_RUN)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Delete the selected archives. Without this flag the script only lists them.",
    )
    args = parser.parse_args(argv)

    token = os.getenv("GITHUB_REPORT_TOKEN") or os.getenv("GITHUB_TOKEN") or ""
    if not token:
        print("Set GITHUB_REPORT_TOKEN or GITHUB_TOKEN first.", file=sys.stderr)
        return 2
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    if args.apply:
        result = prune_report_archives(
            OWNER_REPO,
            headers,
            args.report,
            keep=args.keep,
            max_deletions=args.max_deletions,
        )
        print(json.dumps(result, indent=2))
        return 1 if result["errors"] else 0

    entries, status = list_report_archives(OWNER_REPO, headers, args.report)
    if status != 200:
        print(f"Archive listing failed (HTTP {status}).", file=sys.stderr)
        return 1
    expired = select_expired_archives(
        entries, keep=args.keep, max_deletions=args.max_deletions
    )
    print(
        f"{len(entries)} archived {args.report} files; "
        f"{len(expired)} would be deleted with keep={args.keep}:"
    )
    for name in expired:
        print(f"  {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
