"""Changed-path conflict detection module."""

from typing import List


class ConflictDetector:
    def __init__(self, protected_paths: List[str] = None):
        self.protected_paths = protected_paths or [
            "scripts/cloud_agent/patch_agent.py",
            "config/project_scope.json"
        ]

    def has_conflicts(self, changed_paths: List[str]) -> bool:
        for path in changed_paths:
            if path in self.protected_paths:
                return True
        return False
