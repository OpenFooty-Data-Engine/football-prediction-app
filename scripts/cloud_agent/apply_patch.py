"""Apply only the exact, validated file targets supplied to the patch agent."""
import json, os, re, sys
from pathlib import Path

def allowed(repo, path):
    if not isinstance(path, str) or not path or path.startswith("/") or "\\" in path:
        return False
    if any(p in {"", ".", ".."} for p in path.split("/")):
        return False
    low = path.lower()
    denied = (".github/", "scripts/cloud_agent/", "tvd.py", "engine.py", "app.py",
        "requirements", "pyproject.toml", "setup.py", "lock", "secret", "credential",
        "migration", "database", "provider", "adapter", "collector", "collection",
        "prediction", "model", "scoring", "ledger", "workflow", "config/", "data/",
        "diagnostics/", "reports/")
    return (not any(x in low for x in denied)
        and (path.endswith(".py") or path.endswith(".md"))
        and (path.startswith("tests/") or re.fullmatch(r"test_[A-Za-z0-9_]+\.py", path)
             or path.startswith("docs/")))

def main():
    workspace = Path(os.environ["GITHUB_WORKSPACE"]).resolve()
    repo_key = os.environ["TARGET_REPOSITORY"]
    repo_dir = "football-prediction-app" if repo_key == "app" else "OpenFooty-Data-Engine"
    expected_repo = "football-prediction-app" if repo_key == "app" else "OpenFooty-Data-Engine"
    targets = [x.strip() for x in re.split(r"[\n,]+", os.environ["AGENT_TARGET_FILES"]) if x.strip()]
    payload = json.loads(Path("agent-patch.json").read_text(encoding="utf-8"))
    if payload.get("schema_version") != 1 or payload.get("target_repository") != expected_repo:
        raise SystemExit("Patch metadata mismatch")
    changes = payload.get("changes")
    if not isinstance(changes, list) or len(changes) != len(targets) or len(targets) > 5:
        raise SystemExit("Patch does not match the requested file count")
    seen, total = set(), 0
    root = (workspace / repo_dir).resolve()
    for change in changes:
        if not isinstance(change, dict) or set(change) != {"repo", "path", "content"}:
            raise SystemExit("Invalid patch entry")
        path, content = change["path"], change["content"]
        if change["repo"] != expected_repo or path not in targets or path in seen or not allowed(repo_key, path):
            raise SystemExit("Patch attempted an unapproved path")
        if not isinstance(content, str) or len(content) > 18000:
            raise SystemExit("Patch content invalid or too large")
        seen.add(path)
        total += len(content)
        destination = (root / path).resolve()
        if root not in destination.parents:
            raise SystemExit("Path escaped target repository")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(content, encoding="utf-8")
    if seen != set(targets) or total > 55000:
        raise SystemExit("Patch target set or total size mismatch")
    print(f"Applied {len(changes)} bounded patch(es) to the isolated workflow checkout.")

if __name__ == "__main__":
    main()
