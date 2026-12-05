"""Detect explicit Workers AI quota exhaustion before retrying agent jobs."""
from __future__ import annotations

import io
import json
import os
import urllib.request
import zipfile

from scripts.retry_run_logs import safe_urlopen

QUOTA_MARKERS = (
    "CLOUDFLARE_ACCOUNT_QUOTA_EXHAUSTED",
    "CLOUDFLARE_MANUAL_DIAGNOSIS_REQUIRED",
)
AGENT_STEPS = {
    "Generate bounded patch proposal",
    "Review exact tested PR SHA",
}


def contains_quota_exhaustion(logs: str) -> bool:
    """Return true only for explicit quota/manual-diagnosis markers."""
    return any(marker in logs for marker in QUOTA_MARKERS)


def inspect_run(repo: str, run_id: str, token: str) -> bool:
    """Inspect failed agent job logs; never infer quota exhaustion from HTTP errors."""
    base = f"https://api.github.com/repos/{repo}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    def get(url: str) -> bytes:
        request = urllib.request.Request(url, headers=headers)
        with safe_urlopen(request, timeout=45) as response:
            return response.read()

    jobs = json.loads(get(f"{base}/actions/runs/{run_id}/jobs?per_page=100"))
    if not isinstance(jobs, dict) or not isinstance(jobs.get("jobs"), list):
        raise RuntimeError("GitHub returned malformed workflow-job data")
    for job in jobs["jobs"]:
        if not isinstance(job, dict):
            continue
        failed_agent_step = any(
            step.get("name") in AGENT_STEPS and step.get("conclusion") == "failure"
            for step in job.get("steps", [])
            if isinstance(step, dict)
        )
        if not failed_agent_step:
            continue
        archive = get(f"{base}/actions/jobs/{job['id']}/logs")
        try:
            with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
                logs = "\n".join(
                    bundle.read(name).decode("utf-8", "replace")
                    for name in bundle.namelist()
                )
        except zipfile.BadZipFile:
            # GitHub log downloads can occasionally return a plain-text diagnostic
            # or an intermediary response instead of the ZIP archive. Inspect
            # readable text for an explicit quota marker; never fail the retry
            # workflow merely because the transport body is not a ZIP.
            logs = archive.decode("utf-8", "replace")
        if contains_quota_exhaustion(logs):
            return True
    return False


def main() -> int:
    repo = os.environ["GITHUB_REPOSITORY"]
    run_id = os.environ["WORKFLOW_RUN_ID"]
    token = os.environ["GITHUB_TOKEN"]
    exhausted = inspect_run(repo, run_id, token)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"exhausted={'true' if exhausted else 'false'}\n")
    if exhausted:
        print("Workers AI account quota exhaustion confirmed; suppressing futile automatic retry.")
    else:
        print("No explicit Workers AI quota marker found; bounded automatic retry remains eligible.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
