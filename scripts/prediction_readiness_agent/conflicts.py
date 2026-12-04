"""Fail-closed ownership checks for active GitHub work."""
from __future__ import annotations
from fnmatch import fnmatch
from typing import Iterable

class ConflictDetector:
    def __init__(self, protected_paths: Iterable[str] | None = None):
        self.protected_paths = tuple(protected_paths or (
            ".github/workflows/**",
            "scripts/cloud_agent/**",
            "scripts/agent_roles/**",
            "config/**",
            "engine_readiness_bridge.py",
            "engine_prediction_readiness_gate.py",
        ))

    def inspect(self, changed_paths: Iterable[str], active_prs: Iterable[dict] = ()) -> dict:
        changed = sorted(set(str(p) for p in changed_paths))
        protected = [p for p in changed if any(fnmatch(p, pattern) for pattern in self.protected_paths)]
        overlaps = []
        for pr in active_prs:
            paths = set(pr.get("changed_files", []))
            shared = sorted(set(changed) & paths)
            if shared:
                overlaps.append({"pr": pr.get("number"), "title": pr.get("title"), "paths": shared})
        return {
            "blocked": bool(protected or overlaps),
            "protected_path_changes": protected,
            "active_pr_overlaps": overlaps,
        }

    def has_conflicts(self, changed_paths: Iterable[str]) -> bool:
        return bool(self.inspect(changed_paths)["blocked"])
