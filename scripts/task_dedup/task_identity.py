from __future__ import annotations

import hashlib
import json
from typing import Any


def _require_nonblank_string(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-blank string")
    return value


def normalize_task_text(task: str) -> str:
    if not isinstance(task, str):
        raise TypeError("task must be a string")
    return task.replace("\r\n", "\n").replace("\r", "\n").strip()


def validate_paths(paths: list[str]) -> list[str]:
    if not isinstance(paths, list):
        raise TypeError("paths must be a list")
    if not paths:
        raise ValueError("paths must contain at least one path")

    seen: set[str] = set()
    validated: list[str] = []
    for path in paths:
        if not isinstance(path, str):
            raise TypeError("path must be a string")
        if not path:
            raise ValueError("path cannot be empty")
        if "\x00" in path:
            raise ValueError("path cannot contain NUL")
        if path.startswith("/"):
            raise ValueError(f"path must be relative: {path!r}")
        if "\\" in path:
            raise ValueError(f"backslashes are not valid path separators: {path!r}")
        if any(segment in ("", ".", "..") for segment in path.split("/")):
            raise ValueError(f"path contains an invalid segment: {path!r}")
        if path in seen:
            raise ValueError(f"duplicate path: {path!r}")
        seen.add(path)
        validated.append(path)
    return validated


def build_task_identity(
    repo: str,
    base: str,
    task: str,
    paths: list[str],
) -> dict[str, Any]:
    """Build the version-1 canonical identity payload."""
    repo = _require_nonblank_string(repo, "repo")
    base = _require_nonblank_string(base, "base")
    normalized_task = normalize_task_text(task)
    if not normalized_task:
        raise ValueError("task must be non-blank after normalization")
    sorted_paths = sorted(validate_paths(paths))
    return {
        "schema_version": 1,
        "repo": repo,
        "base": base,
        "task": normalized_task,
        "paths": sorted_paths,
    }


def canonical_json_bytes(identity: dict[str, Any]) -> bytes:
    if not isinstance(identity, dict):
        raise TypeError("identity must be a dictionary")
    serialized = json.dumps(
        identity,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return serialized.encode("utf-8")


def compute_task_sha256(identity: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_json_bytes(identity)).hexdigest()


def task_key(
    repository: str,
    target_paths: list[str],
    task_text: str,
    base_branch: str,
) -> str:
    """Validate, canonicalize and hash one complete task identity."""
    payload = build_task_identity(
        repo=repository,
        base=base_branch,
        task=task_text,
        paths=target_paths,
    )
    return compute_task_sha256(payload)


build_task_identity_payload = build_task_identity
compute_task_key = task_key
