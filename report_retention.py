"""Bounded retention for report archives committed to GitHub.

An archive is a rolling window: the current state of a report is its
``latest.json``, so the timestamped copies only need to cover recent runs.
Pruning removes files from the working tree, not from history - a deleted
archive stays readable in the commit that introduced it.

A few families are permanent records rather than logs and are exempt; see
``EVIDENCE_REPORTS``. Everything else is capped at ``ARCHIVE_LIMIT``. Without
that cap a family written on a schedule grows without bound: one report had
587 archives before this policy existed.
"""
from __future__ import annotations

import re

import requests

ARCHIVE_LIMIT = 50
MAX_DELETIONS_PER_RUN = 10
# Permanent records. Their archives are evidence, so they are never pruned.
EVIDENCE_REPORTS = (
    "competition_readiness",
    "fixture_history",
    "fixture_history_diagnostics",
)

_ARCHIVE_NAME = re.compile(r"^\d{8}T\d+Z\.json$")


def should_prune(report_name: str) -> bool:
    """True when a family's archives are a rolling window rather than evidence."""
    return str(report_name) not in EVIDENCE_REPORTS


def select_expired_archives(
    names,
    keep: int = ARCHIVE_LIMIT,
    max_deletions: int = MAX_DELETIONS_PER_RUN,
):
    """Return the oldest timestamped archive names beyond ``keep``."""
    archives = sorted(name for name in names if _ARCHIVE_NAME.match(str(name)))
    excess = max(0, len(archives) - max(0, keep))
    return archives[: min(excess, max(0, max_deletions))]


def list_report_archives(owner_repo: str, headers: dict, report_name: str, http=requests):
    """Return ``{name: blob_sha}`` for one report's archive directory."""
    directory = f"reports/{report_name}/archive"
    listing = http.get(
        f"https://api.github.com/repos/{owner_repo}/contents/{directory}",
        headers=headers,
        timeout=20,
    )
    if listing.status_code != 200:
        return {}, listing.status_code
    entries = {
        entry["name"]: entry.get("sha")
        for entry in listing.json()
        if entry.get("type") == "file"
    }
    return entries, 200


def prune_report_archives(
    owner_repo: str,
    headers: dict,
    report_name: str,
    keep: int = ARCHIVE_LIMIT,
    max_deletions: int = MAX_DELETIONS_PER_RUN,
    http=requests,
):
    """Delete the oldest archives of one report, at most ``max_deletions`` per call.

    Returns a summary instead of raising: retention must never break the
    upload that triggered it.
    """
    directory = f"reports/{report_name}/archive"
    entries, status = list_report_archives(owner_repo, headers, report_name, http=http)
    if status != 200:
        return {"deleted": [], "errors": [], "status": status}

    expired = select_expired_archives(
        entries, keep=keep, max_deletions=max_deletions
    )

    deleted: list[str] = []
    errors: list[str] = []
    for name in expired:
        response = http.delete(
            f"https://api.github.com/repos/{owner_repo}/contents/{directory}/{name}",
            headers=headers,
            json={"message": f"Prune archived {report_name} log", "sha": entries[name]},
            timeout=20,
        )
        if response.status_code in (200, 204):
            deleted.append(name)
        elif response.status_code == 404:
            deleted.append(name)
        else:
            errors.append(f"{name}: HTTP {response.status_code}")
    return {"deleted": deleted, "errors": errors, "status": 200}
