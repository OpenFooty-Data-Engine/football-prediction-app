"""Atomic checkpoint storage. The workflow archives this file between runs."""
from __future__ import annotations
import json
import os
import tempfile
from pathlib import Path
from typing import Any

class CheckpointManager:
    def __init__(self, filepath: str | Path):
        self.filepath = Path(filepath)

    def load(self) -> dict[str, Any]:
        try:
            value = json.loads(self.filepath.read_text(encoding="utf-8"))
            return value if isinstance(value, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def save(self, data: dict[str, Any]) -> None:
        self.filepath.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=self.filepath.name, dir=str(self.filepath.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2, sort_keys=True)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, self.filepath)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
