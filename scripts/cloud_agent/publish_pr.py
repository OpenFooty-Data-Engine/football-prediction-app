"""Publish a validated patch as a non-draft PR; a separate gate handles merging."""
import base64
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.github.com"

def request(token, method, url, body=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
        "User-Agent": "OpenFooty-Bounded-Agent",
    })
    try:
        with urllib.request.urlopen(req, timeout=45) as response:
            raw = response.read()
            return json.loads(raw.decode("utf-8")) if raw else {}
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"GitHub API operation failed with HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"GitHub API operation failed ({type(exc).__name__})") from None

def safe(path):
    if not isinstance(path, str) or not path or path.startswith("/") or "\\" in path:
        return False
    if any(x in {"", ".", ".."} for x in path.split("/")):
        return False
    low = path.lower()
    denied = (
        ".github/", "scripts/cloud_agent/", "tvd.py", "engine.py", "app.py",
        "requirements", "pyproject.toml", "setup.py", "lock", "secret", "credential",
        "migration", "database", "provider", "adapter", "collector", "collection",
        "prediction", "model", "scoring", "ledger", "workflow", "config/", "data/",
        "diagnostics/", "reports/",
    )
    return (
        not any(x in low for x in denied)
        and path.endswith(".py")
        and (path.startswith("tests/") or re.fullmatch(r"test_[A-Za-z0-9_]+\.py", path) is not None)
    )

def main():
    token = os.environ.get("GH_AGENT_TOKEN", "").strip()
    repo_key = os.environ.get("TARGET_REPOSITORY", "")
    full_repo = (
        "OpenFooty-Data-Engine/football-prediction-app" if repo_key == "app"
        else "OpenFooty-Data-Engine/OpenFooty-Data-Engine" if repo_key == "engine"
        else ""
    )
    expected = "football-prediction-app" if repo_key == "app" else "OpenFooty-Data-Engine"
    targets = [x.strip() for x in re.split(r"[,\n]+", os.environ.get("AGENT_TARGET_FILES", "")) if x.strip()]
    patch = json.loads(Path("agent-patch.json").read_text(encoding="utf-8"))
    changes = patch.get("changes")
    if not token or not full_repo or patch.get("target_repository") != expected:
        raise SystemExit("Publishing configuration or patch metadata invalid")
    if not isinstance(changes, list) or len(changes) != len(targets) or not targets or len(targets) > 5:
        raise SystemExit("Patch does not match target file list")
    seen = set()
    for item in changes:
        if (
            not isinstance(item, dict) or set(item) != {"repo", "path", "content"}
            or item["repo"] != expected or item["path"] not in targets
            or item["path"] in seen or not safe(item["path"])
            or not isinstance(item["content"], str) or len(item["content"]) > 18000
        ):
            raise SystemExit("Refusing to publish an unapproved patch")
        seen.add(item["path"])
    if seen != set(targets):
        raise SystemExit("Patch target set mismatch")

    run_id = os.environ.get("GITHUB_RUN_ID", "")
    if not run_id.isdigit():
        raise SystemExit("Invalid workflow run identifier")
    base = request(token, "GET", f"{API}/repos/{full_repo}/git/ref/heads/main")
    if not base or not base.get("object", {}).get("sha"):
        raise SystemExit("Could not resolve main branch")
    branch = f"agent/cloud-{run_id}"
    request(token, "POST", f"{API}/repos/{full_repo}/git/refs",
            {"ref": f"refs/heads/{branch}", "sha": base["object"]["sha"]})
    for item in changes:
        path = item["path"]
        current = request(token, "GET", f"{API}/repos/{full_repo}/contents/{path}?ref=main")
        body = {
            "message": f"Cloud agent: update {path}",
            "content": base64.b64encode(item["content"].encode("utf-8")).decode("ascii"),
            "branch": branch,
        }
        if current and current.get("sha"):
            body["sha"] = current["sha"]
        request(token, "PUT", f"{API}/repos/{full_repo}/contents/{path}", body)

    title = "Cloud agent proposal: " + re.sub(r"\s+", " ", patch.get("summary", "bounded offline change")).strip()[:55]
    body = (
        "## Cloud-agent proposal\n\n"
        + patch.get("summary", "Bounded offline change.")[:2000]
        + "\n\n### Scope controls\n"
        + "- Only explicitly supplied target files were eligible.\n"
        + "- No collection, fixture discovery, predictions, training, or model-weight changes were enabled.\n"
        + "- The model process had no GitHub token or repository-write API.\n"
        + "- Automatic merge is attempted only after exact changed-file validation and successful PR checks.\n\n"
        + "### Changed files\n" + "\n".join(f"- {x}" for x in targets)
        + "\n\n### Validation\nThe fixed offline test profile passed before this PR was created.\n"
        + f"\nWorkflow run: {run_id}\n"
    )
    pr = request(token, "POST", f"{API}/repos/{full_repo}/pulls", {
        "title": title, "head": branch, "base": "main", "body": body,
        "draft": False, "maintainer_can_modify": False,
    })
    if not pr or not pr.get("html_url") or not pr.get("number"):
        raise SystemExit("GitHub did not confirm pull-request creation")
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as stream:
            stream.write(f"pr_number={pr['number']}\n")
    print("Pull request created:", pr["html_url"])
    print("The separate auto-merge gate must validate the PR and all checks.")

if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Publication failed safely: {exc}", file=sys.stderr)
        raise SystemExit(1)
