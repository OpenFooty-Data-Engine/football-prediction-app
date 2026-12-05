from __future__ import annotations

import hashlib
import json
from typing import Any


def normalize_task_text(task: str) -> str:
    if not isinstance(task, str):
        raise TypeError("task must be a string")
    normalized = task.replace("\r\n", "\n").replace("\r", "\n")
    return normalized.strip()


def validate_paths(paths: list[str]) -> list[str]:
    if not isinstance(paths, list):
        raise TypeError("paths must be a list")
    seen = set()
    validated = []
    for p in paths:
        if not isinstance(p, str):
            raise TypeError("path must be a string")
        if not p:
            raise ValueError("path cannot be empty")
        if p.startswith("/") or p.startswith("\\") or ":" in p:
            raise ValueError(f"absolute paths or drive letters are not allowed: {p}")
        if "\\" in p:
            raise ValueError(f"backslash path separators are not allowed: {p}")
        segments = p.split("/")
        for seg in segments:
            if seg in (".", "..") or not seg:
                raise ValueError(f"invalid path segment '{seg}' in path: {p}")
        if p in seen:
            raise ValueError(f"duplicate path: {p}")
        seen.add(p)
        validated.append(p)
    return validated


def build_task_identity(
    repo: str,
    base: str,
    task: str,
    paths: list[str],
    *,_run_id: Any = None,
    _retry_count: Any = None,
    _timestamp: Any = None,
) -> dict[str, Any]:
    if not isinstance(repo, str) or not repo.strip():
        raise ValueError("repo must be a non-blank string")
    if not isinstance(base, str) or not base.strip():
        raise ValueError("base must be a non-blank string")
    if not isinstance(task, str) or not task.strip():
        raise ValueError("task must be a non-blank string")

    clean_repo = repo.strip()
    clean_base = base.strip()
    clean_task = normalize_task_text(task)
    if not clean_task:
        raise ValueError("task cannot be blank after normalization")

    validated_paths = validate_paths(paths)
    sorted_paths = sorted(validated_paths)

    payload = {
        "version": 1,
        "repo": clean_repo,
        "base": clean_base,
        "task": clean_task,
        "paths": sorted_paths,
    }
    return payload


def canonical_json_bytes(identity: dict[str, Any]) -> bytes:
    serialized = json.dumps(
        identity,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return serialized.encode("utf-8")


def compute_task_sha256(identity: dict[str, Any]) -> str:
    b = canonical_json_bytes(identity)
    return hashlib.sha256(b).hexdigest()
