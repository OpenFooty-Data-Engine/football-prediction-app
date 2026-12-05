from __future__ import annotations

import hashlib
import json
from typing import Any


def _require_nonblank_string(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-blank string")
    # Validate blankness without changing caller-supplied identifier characters.
    return value


def normalize_task_text(task_text: str) -> str:
    """Normalize only line endings and outer whitespace in task instructions."""
    if not isinstance(task_text, str):
        raise TypeError("task_text must be a string")
    return task_text.replace("\r\n", "\n").replace("\r", "\n").strip()


def validate_target_paths(target_paths: list[str]) -> list[str]:
    """Validate POSIX relative paths and return them without rewriting characters."""
    if not isinstance(target_paths, list):
        raise TypeError("target_paths must be a list")
    if not target_paths:
        raise ValueError("target_paths must contain at least one path")

    validated: list[str] = []
    seen: set[str] = set()
    for path in target_paths:
        if not isinstance(path, str):
            raise TypeError("each target path must be a string")
        if not path:
            raise ValueError("target paths cannot be empty")
        if "\x00" in path:
            raise ValueError("target paths cannot contain NUL")
        if path.startswith("/") or path.startswith("\\\\"):
            raise ValueError(f"target path must be relative: {path!r}")
        if "\\\\" in path:
            raise ValueError(f"backslashes are not valid path separators: {path!r}")

        segments = path.split("/")
        if any(segment in ("", ".", "..") for segment in segments):
            raise ValueError(f"target path contains an invalid segment: {path!r}")
        if path in seen:
            raise ValueError(f"duplicate target path: {path!r}")
        seen.add(path)
        validated.append(path)

    return validated


def build_task_identity(
    repository: str,
    target_paths: list[str],
    task_text: str,
    base_branch: str,
) -> dict[str, Any]:
    """Build the version-1 canonical identity payload.

    Repository and base-branch values are validated as nonblank but otherwise
    preserved exactly. Target paths are validated, then sorted for canonical
    ordering. Only task text receives line-ending and outer-whitespace
    normalization.
    """
    repository = _require_nonblank_string(repository, "repository")
    base_branch = _require_nonblank_string(base_branch, "base_branch")
    normalized_task = normalize_task_text(task_text)
    if not normalized_task:
        raise ValueError("task_text must be non-blank after normalization")

    paths = validate_target_paths(target_paths)
    return {
        "schema_version": 1,
        "repository": repository,
        "target_paths": sorted(paths),
        "task_text": normalized_task,
        "base_branch": base_branch,
    }


def canonical_json_bytes(identity: dict[str, Any]) -> bytes:
    """Serialize an identity payload using the versioned canonical JSON rules."""
    if not isinstance(identity, dict):
        raise TypeError("identity must be a dictionary")
    serialized = json.dumps(
        identity,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return serialized.encode("utf-8")


def task_key(
    repository: str,
    target_paths: list[str],
    task_text: str,
    base_branch: str,
) -> str:
    """Return the deterministic SHA-256 task key for validated inputs."""
    identity = build_task_identity(
        repository=repository,
        target_paths=target_paths,
        task_text=task_text,
        base_branch=base_branch,
    )
    return hashlib.sha256(canonical_json_bytes(identity)).hexdigest()


# Explicit aliases keep the payload and key APIs easy to discover.
build_task_identity_payload = build_task_identity
compute_task_key = task_key
