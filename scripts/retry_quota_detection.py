"""Detect explicit Workers AI quota exhaustion and extract failures for corrective retries."""
from __future__ import annotations
import io
import json
import os
import urllib.request
import zipfile
from scripts.retry_run_logs import safe_urlopen
QUOTA_MARKERS = ("CLOUDFLARE_ACCOUNT_QUOTA_EXHAUSTED", "CLOUDFLARE_MANUAL_DIAGNOSIS_REQUIRED")
AGENT_STEPS = {"Generate bounded patch proposal", "Review exact tested PR SHA"}
def extract_failure(logs: str) -> str | None:
    for line in logs.splitlines():
        if "FAILED_STEP:" in line:
            return line.split("FAILED_STEP:")[1].strip()
    return None
def contains_quota_exhaustion(logs: str) -> bool:
    return any(marker in logs for marker in QUOTA_MARKERS)
def inspect_run(repo: str, run_id: str, token: str) -> dict:
    base = f"https://api.github.com/repos/{repo}"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    def get(url: str) -> bytes:
        request = urllib.request.Request(url, headers=headers)
        with safe_urlopen(request, timeout=45) as response:
            return response.read()
    jobs = json.loads(get(f"{base}/actions/runs/{run_id}/jobs?per_page=100"))
    res = {"exhausted": False, "failure": None}
    for job in jobs.get("jobs", []):
        failed_step = next((s for s in job.get("steps", []) if s.get("conclusion") == "failure" and s.get("name") in AGENT_STEPS), None)
        if not failed_step: continue
        archive = get(f"{base}/actions/jobs/{job['id']}/logs")
        try:
            with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
                logs = "\n".join(bundle.read(name).decode("utf-8", "replace") for name in bundle.namelist())
        except zipfile.BadZipFile:
            logs = archive.decode("utf-8", "replace")
        if contains_quota_exhaustion(logs): res["exhausted"] = True
        res["failure"] = extract_failure(logs) or failed_step.get("name")
    return res
def main() -> int:
    repo, run_id, token = os.environ["GITHUB_REPOSITORY"], os.environ["WORKFLOW_RUN_ID"], os.environ["GITHUB_TOKEN"]
    data = inspect_run(repo, run_id, token)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
        out.write(f"exhausted={'true' if data['exhausted'] else 'false'}\n")
    return 0
if __name__ == "__main__": raise SystemExit(main())
