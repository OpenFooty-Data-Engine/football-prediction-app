"""Run only fixed, repository-specific offline CI commands; no shell is used."""
import os
import subprocess
import sys
from pathlib import Path

PROFILES = {
    "app": [
        [sys.executable, "-m", "compileall", "-q", "."],
        [sys.executable, "-m", "unittest", "discover", "-v"],
        [sys.executable, "deployment_smoke_check.py"],
    ],
    "engine": [
        [sys.executable, "-m", "pytest", "-q"],
        [sys.executable, "-m", "ruff", "check", ".", "--output-format=concise"],
    ],
}

def main():
    profile = os.environ.get("TARGET_REPOSITORY", "")
    if profile not in PROFILES:
        raise SystemExit("Unknown test profile")
    root = Path(os.environ["GITHUB_WORKSPACE"]).resolve()
    directory = "football-prediction-app" if profile == "app" else "OpenFooty-Data-Engine"
    cwd = (root / directory).resolve()
    if root not in cwd.parents:
        raise SystemExit("Test directory escaped workspace")
    for command in PROFILES[profile]:
        print("Running fixed test command:", " ".join(command), flush=True)
        result = subprocess.run(command, cwd=cwd, check=False, timeout=900)
        if result.returncode:
            raise SystemExit(result.returncode)
    print("All fixed offline CI commands passed.")

if __name__ == "__main__":
    main()
