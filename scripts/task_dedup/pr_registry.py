"""Task-Level Open-PR Deduplication Registry Module (Version 1).

This module provides an isolated, deterministic, offline task-level deduplication
registry for cloud agent PRs based on embedded versioned task-key markers in PR bodies.

Marker Format Specification (v1):
----------------------------------
    <!-- task-key-v1: <CANONICAL_TASK_KEY> -->

Specification Rules:
1. Version Tag: Must be 'v1'. Unrecognized or future version tags (e.g. v2) trigger fail-closed error.
2. Canonical Task Key: Stripped of leading/trailing whitespace and normalized to lowercase.
3. Syntax: Must strictly match `<!-- task-key-v1: <key> -->` (single line comment marker with non-empty key).
4. Malformed / Conflicting Markers:
   - Malformed markers (empty key, invalid payload syntax, unclosed comments matching task-key prefix) trigger validation errors (fail closed).
   - Conflicting duplicate matches across multiple open PRs or conflicting task keys within a single PR trigger fail-closed errors.
5. PR State Filtering:
   - Only PRs with state 'open' (case-insensitive) without 'merged_at' set are evaluated.
   - Closed or merged PRs are ignored during deduplication lookups.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, List, Optional

MARKER_VERSION = "v1"

_COMMENT_REGEX = re.compile(r"<!--(.*?)-->", re.DOTALL)
_MARKER_CONTENT_REGEX = re.compile(
    r"^\s*task-key-v([a-zA-Z0-9_.-]+)\s*:\s*(.*?)\s*$",
    re.IGNORECASE,
)


class DeduplicationStatus(str, Enum):
    MATCH = "MATCH"
    NO_MATCH = "NO_MATCH"
    ERROR = "ERROR"


class TaskDedupError(Exception):
    """Base exception for task deduplication failures."""
    pass


class MalformedMarkerError(TaskDedupError):
    """Raised when a task-key marker is malformed or unparseable."""
    pass


class UnsupportedVersionError(TaskDedupError):
    """Raised when a task-key marker version is unsupported."""
    pass


class ConflictingTaskKeysError(TaskDedupError):
    """Raised when a single PR body contains multiple conflicting task keys."""
    pass


@dataclass(frozen=True)
class DeduplicationResult:
    status: DeduplicationStatus
    canonical_task_key: str
    matched_pr: Optional[Dict[str, Any]] = None
    all_matched_prs: Optional[List[Dict[str, Any]]] = None
    error_message: Optional[str] = None

    @property
    def is_match(self) -> bool:
        return self.status == DeduplicationStatus.MATCH


def canonicalize_task_key(task_key: str) -> str:
    """Normalizes a task key to lowercase and strips outer whitespace."""
    if not isinstance(task_key, str):
        raise MalformedMarkerError(f"Task key must be a string, got {type(task_key).__name__}")
    normalized = task_key.strip().lower()
    if not normalized:
        raise MalformedMarkerError("Task key cannot be empty")
    if re.search(r"\s", normalized):
        raise MalformedMarkerError("Task key cannot contain internal whitespace")
    return normalized


def format_task_key_marker(task_key: str) -> str:
    """Formats a canonical task key into the versioned PR body marker string."""
    canonical = canonicalize_task_key(task_key)
    return f"<!-- task-key-{MARKER_VERSION}: {canonical} -->"


def parse_pr_body_task_keys(pr_body: str) -> List[str]:
    """Parses a PR body text for task key markers.

    Fails closed by raising MalformedMarkerError, UnsupportedVersionError,
    or ConflictingTaskKeysError if unclosed, malformed, unsupported version,
    or conflicting task-key markers are found in the PR body.
    """
    if not pr_body:
        return []

    canonical_keys: List[str] = []

    for line in pr_body.splitlines():
        if "task-key-v" not in line.lower():
            continue

        if "-->" not in line:
            raise MalformedMarkerError(f"Unclosed task-key comment marker found: '{line.strip()}'")

        comments = _COMMENT_REGEX.findall(line)
        marker_comments = [c for c in comments if "task-key-v" in c.lower()]

        if not marker_comments:
            raise MalformedMarkerError(f"Malformed task-key marker syntax: '{line.strip()}'")

        for comment_text in marker_comments:
            match = _MARKER_CONTENT_REGEX.match(comment_text)
            if not match:
                raise MalformedMarkerError(f"Malformed task-key marker syntax: '{line.strip()}'")

            ver_str, raw_key = match.groups()
            if ver_str.lower() != "1":
                raise UnsupportedVersionError(f"Unsupported task-key marker version: v{ver_str}")

            raw_key_clean = raw_key.strip()
            if (
                not raw_key_clean
                or re.search(r"\s", raw_key_clean)
                or ">" in raw_key_clean
                or "<" in raw_key_clean
            ):
                raise MalformedMarkerError(f"Malformed task key payload in marker: '{raw_key}'")

            key = canonicalize_task_key(raw_key_clean)
            canonical_keys.append(key)

    unique_keys = list(dict.fromkeys(canonical_keys))
    if len(unique_keys) > 1:
        raise ConflictingTaskKeysError(
            f"PR body contains conflicting task keys: {unique_keys}"
        )

    return unique_keys


def find_open_pr_match(
    prs: List[Dict[str, Any]],
    target_task_key: str,
) -> DeduplicationResult:
    """Searches a list of PR objects for an open PR matching target_task_key.

    Parameters:
        prs: List of PR dict objects with keys 'number', 'state', 'body', optional 'merged_at'
        target_task_key: Task key string to search for

    Returns:
        DeduplicationResult with MATCH, NO_MATCH, or ERROR status.
    """
    try:
        canonical_target = canonicalize_task_key(target_task_key)
    except TaskDedupError as err:
        return DeduplicationResult(
            status=DeduplicationStatus.ERROR,
            canonical_task_key="",
            error_message=str(err),
        )

    matching_prs: List[Dict[str, Any]] = []

    for pr in prs:
        state = str(pr.get("state", "")).lower()
        merged_at = pr.get("merged_at")

        if state != "open" or merged_at is not None:
            continue

        body = pr.get("body") or ""
        try:
            keys = parse_pr_body_task_keys(body)
        except TaskDedupError as err:
            return DeduplicationResult(
                status=DeduplicationStatus.ERROR,
                canonical_task_key=canonical_target,
                error_message=f"PR #{pr.get('number', 'unknown')} contains invalid task key marker: {err}",
            )

        if canonical_target in keys:
            matching_prs.append(pr)

    if len(matching_prs) == 1:
        return DeduplicationResult(
            status=DeduplicationStatus.MATCH,
            canonical_task_key=canonical_target,
            matched_pr=matching_prs[0],
            all_matched_prs=matching_prs,
        )
    elif len(matching_prs) > 1:
        pr_nums = [pr.get("number") for pr in matching_prs]
        return DeduplicationResult(
            status=DeduplicationStatus.ERROR,
            canonical_task_key=canonical_target,
            all_matched_prs=matching_prs,
            error_message=f"Multiple open PRs match canonical task key '{canonical_target}': PRs {pr_nums}",
        )
    else:
        return DeduplicationResult(
            status=DeduplicationStatus.NO_MATCH,
            canonical_task_key=canonical_target,
        )
