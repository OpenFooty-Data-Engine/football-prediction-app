"""Offline task-level PR lookup and task-key marker helpers.

This module deliberately performs no GitHub/network operations. The caller must
supply a complete, repository/base-scoped PR scan before a no-match is trusted.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from scripts.task_dedup.pr_registry import (
    DeduplicationStatus,
    TaskDedupError,
    find_open_pr_match,
    format_task_key_marker,
    parse_pr_body_task_keys,
)
from scripts.task_dedup.task_identity import build_task_identity, compute_task_sha256


class PublisherRegistryError(ValueError):
    """Raised when a PR scan cannot safely establish a unique task match."""


@dataclass(frozen=True)
class PublisherRegistryDecision:
    status: DeduplicationStatus
    task_key: str
    matched_pr: dict[str, Any] | None = None


def resolve_task_pr(
    identity: dict[str, Any],
    candidate_prs: list[dict[str, Any]],
    *,
    scan_complete: bool,
    expected_repo: str,
    expected_base: str,
) -> PublisherRegistryDecision:
    """Resolve one task against a complete list of PRs for expected_repo/base.

    A caller must not pass a partial page and claim completeness. Any malformed
    record, wrong repository/base, malformed marker, or ambiguous match fails
    closed. Closed and merged PRs are validated then ignored by the registry.
    """
    if scan_complete is not True:
        raise PublisherRegistryError("PR scan is incomplete; refusing a no-match decision")
    if not isinstance(expected_repo, str) or not expected_repo.strip():
        raise PublisherRegistryError("expected_repo must be non-blank")
    if not isinstance(expected_base, str) or not expected_base.strip():
        raise PublisherRegistryError("expected_base must be non-blank")
    if not isinstance(identity, dict):
        raise PublisherRegistryError("task identity must be an object")
    if set(identity) != {"schema_version", "repo", "base", "task", "paths"} or identity.get("schema_version") != 1:
        raise PublisherRegistryError("task identity does not match the canonical v1 schema")
    if identity.get("repo") != expected_repo or identity.get("base") != expected_base:
        raise PublisherRegistryError("task identity repository/base does not match lookup scope")
    try:
        canonical_identity = build_task_identity(
            identity["repo"], identity["base"], identity["task"], identity["paths"]
        )
    except (TypeError, ValueError) as exc:
        raise PublisherRegistryError(f"invalid canonical task identity: {exc}") from None
    if canonical_identity != identity:
        raise PublisherRegistryError("task identity is not in canonical form")
    if not isinstance(candidate_prs, list):
        raise PublisherRegistryError("candidate_prs must be a list")

    try:
        task_key = compute_task_sha256(identity)
    except (TypeError, ValueError) as exc:
        raise PublisherRegistryError(f"invalid canonical task identity: {exc}") from None

    seen_numbers: set[int] = set()
    normalized: list[dict[str, Any]] = []
    for index, pr in enumerate(candidate_prs):
        if not isinstance(pr, dict):
            raise PublisherRegistryError(f"PR record {index} is not an object")
        required = {"number", "state", "merged_at", "body", "base"}
        if not required.issubset(pr):
            missing = sorted(required - set(pr))
            raise PublisherRegistryError(f"PR record {index} is missing fields: {missing}")
        number = pr["number"]
        if isinstance(number, bool) or not isinstance(number, int) or number <= 0:
            raise PublisherRegistryError(f"PR record {index} has an invalid number")
        if number in seen_numbers:
            raise PublisherRegistryError(f"duplicate PR number in scan: {number}")
        seen_numbers.add(number)
        state = pr["state"]
        if not isinstance(state, str) or state.lower() not in {"open", "closed"}:
            raise PublisherRegistryError(f"PR #{number} has an invalid state")
        if pr["merged_at"] is not None and not isinstance(pr["merged_at"], str):
            raise PublisherRegistryError(f"PR #{number} has an invalid merged_at value")
        if pr["body"] is not None and not isinstance(pr["body"], str):
            raise PublisherRegistryError(f"PR #{number} has an invalid body")
        base = pr["base"]
        if not isinstance(base, dict) or not isinstance(base.get("ref"), str):
            raise PublisherRegistryError(f"PR #{number} has an invalid base reference")
        base_repo = base.get("repo")
        if not isinstance(base_repo, dict) or not isinstance(base_repo.get("full_name"), str):
            raise PublisherRegistryError(f"PR #{number} has an invalid base repository")
        if base_repo["full_name"].casefold() != expected_repo.casefold() or base["ref"] != expected_base:
            raise PublisherRegistryError(f"PR #{number} belongs to the wrong repository or base")
        normalized.append({
            "number": number,
            "state": state,
            "merged_at": pr["merged_at"],
            "body": pr["body"] or "",
            "original": pr,
        })

    registry_input = [
        {key: item[key] for key in ("number", "state", "merged_at", "body")}
        for item in normalized
    ]
    result = find_open_pr_match(registry_input, task_key)
    if result.status == DeduplicationStatus.ERROR:
        raise PublisherRegistryError(result.error_message or "task registry returned an error")
    if result.status == DeduplicationStatus.MATCH:
        number = result.matched_pr["number"]
        matched = next(item["original"] for item in normalized if item["number"] == number)
        return PublisherRegistryDecision(DeduplicationStatus.MATCH, task_key, matched)
    return PublisherRegistryDecision(DeduplicationStatus.NO_MATCH, task_key, None)


def set_task_key_marker(body: str | None, task_key: str) -> str:
    """Replace any valid task-key marker with exactly one canonical marker.

    All non-marker body lines and their line endings are retained. The marker
    is appended once, making repeated application idempotent.
    """
    if body is None:
        body = ""
    if not isinstance(body, str):
        raise PublisherRegistryError("PR body must be text or None")
    try:
        parse_pr_body_task_keys(body)
        marker = format_task_key_marker(task_key)
    except (TaskDedupError, TypeError, ValueError) as exc:
        raise PublisherRegistryError(f"cannot safely update task-key marker: {exc}") from None

    kept: list[str] = []
    for line in body.splitlines(keepends=True):
        content = line.rstrip("\r\n")
        if "task-key-v" in content.lower():
            continue
        kept.append(line)
    prefix = "".join(kept)
    if prefix and not prefix.endswith(("\n", "\r")):
        prefix += "\n"
    return prefix + marker
