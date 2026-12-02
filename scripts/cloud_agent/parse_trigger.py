"""Validate manual inputs or a tightly allowlisted owner PR-comment command."""
from __future__ import annotations
import json
import os
import re
import sys
from pathlib import Path

OWNER = "jacksonader003-ship-it"
TASK = ("Strengthen deterministic offline regression coverage for the selected "
        "coordination invariant. Preserve all existing assertions and fail-closed behavior.")
MAX_TARGETS = 5

def safe_target(path: str) -> bool:
    if not path or len(path) > 220 or path.startswith(("/", "\\")) or "\\" in path:
        return False
    if any(part in {"", ".", ".."} for part in path.split("/")):
        return False
    low = path.lower()
    forbidden = (".github/", "scripts/cloud_agent/", "tvd.py", "engine.py", "app.py",
        "requirements", "pyproject.toml", "setup.py", "lock", "secret", "credential",
        "migration", "database", "provider", "adapter", "collector", "collection",
        "prediction", "model", "scoring", "ledger", "workflow", "config/", "data/",
        "diagnostics/", "reports/")
    return (not any(token in low for token in forbidden) and path.endswith(".py")
        and (path.startswith("tests/") or re.fullmatch(r"test_[A-Za-z0-9_]+\.py", path) is not None))

def parse_owner_command(body: str) -> tuple[str, str]:
    match = re.fullmatch(r"/cloud-agent run (app|engine) ([A-Za-z0-9_./,-]+)", body.strip())
    if not match:
        raise ValueError("Command syntax is invalid")
    return match.group(1), match.group(2)

def parse_targets(raw: str) -> list[str]:
    targets = [part.strip() for part in re.split(r"[,\n]+", raw) if part.strip()]
    if not targets or len(targets) > MAX_TARGETS or len(set(targets)) != len(targets):
        raise ValueError("Supply one to five unique target files")
    if not all(safe_target(path) for path in targets):
        raise ValueError("Only safe Python test files may be targeted")
    return targets

def emit(values: dict[str, str]) -> None:
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as stream:
        for key, value in values.items():
            if "\n" in value or "\r" in value:
                raise ValueError("Multiline workflow outputs are not permitted")
            stream.write(f"{key}={value}\n")

def main() -> int:
    if os.environ.get("EVENT_NAME") == "workflow_dispatch":
        task = os.environ.get("DISPATCH_TASK", "").strip()
        repo = os.environ.get("DISPATCH_REPOSITORY", "").strip()
        raw = os.environ.get("DISPATCH_FILES", "")
    else:
        event = json.loads(Path(os.environ["EVENT_PATH"]).read_text(encoding="utf-8"))
        if event.get("repository", {}).get("full_name") != "OpenFooty-Data-Engine/football-prediction-app":
            raise ValueError("Comment trigger came from an unexpected repository")
        if event.get("sender", {}).get("login") != OWNER:
            raise ValueError("Only the repository owner may trigger the cloud agent")
        if not event.get("issue", {}).get("pull_request"):
            raise ValueError("Command must be posted on a pull request")
        repo, raw = parse_owner_command(event.get("comment", {}).get("body", ""))
        task = TASK
    if not task or len(task) > 1800 or repo not in {"app", "engine"}:
        raise ValueError("Task or target repository is invalid")
    targets = parse_targets(raw)
    emit({"task": task, "target_repository": repo, "target_files": ",".join(targets)})
    print(f"Validated owner-authorized request for {repo}: {len(targets)} test file(s).")
    return 0

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"Request rejected safely: {exc}", file=sys.stderr)
        raise SystemExit(2)
