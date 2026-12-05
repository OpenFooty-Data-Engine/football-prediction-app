"""Detect explicit provider quota exhaustion and retryable agent failures."""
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
    "Gemini account quota exhausted",
    "You exceeded your current quota",
    "quota exceeded for metric: generativelanguage.googleapis.com",
    "NVIDIA account quota exhausted",
    "NVIDIA API quota exhausted",
    "insufficient_quota",
)
RETRYABLE_STEPS = {
    "Generate bounded patch proposal",
    "Apply only exact approved target paths",
    "Run fixed offline test profile",
    "Install fixed app test dependencies",
    "Install fixed engine test dependencies",
    "Review exact tested PR SHA",
}
# Backward-compatible name used by earlier tests and callers.
AGENT_STEPS = RETRYABLE_STEPS


def contains_quota_exhaustion(logs: str) -> bool:
    """Return true only for explicit quota/manual-diagnosis markers."""
    return any(marker.casefold() in logs.casefold() for marker in QUOTA_MARKERS)


def _decode_logs(archive: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
            return "\n".join(
                bundle.read(name).decode("utf-8", "replace")
                for name in bundle.namelist()
                if not name.endswith("/")
            )
    except zipfile.BadZipFile:
        # GitHub log downloads can occasionally return readable diagnostics
        # rather than a ZIP. Never infer quota exhaustion from transport errors.
        return archive.decode("utf-8", "replace")


def inspect_run_details(repo: str, run_id: str, token: str) -> dict:
    """Inspect failed retryable stages and explicit quota markers."""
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
    failed_steps = []
    exhausted = False
    for job in jobs["jobs"]:
        if not isinstance(job, dict) or job.get("conclusion") not in {"failure", "timed_out"}:
            continue
        names = [
            str(step.get("name"))
            for step in job.get("steps", [])
            if isinstance(step, dict)
            and step.get("name") in RETRYABLE_STEPS
            and step.get("conclusion") in {"failure", "timed_out"}
        ]
        if not names:
            continue
        failed_steps.extend(names)
        # Quota only blocks a retry when patch generation itself failed.
        # A successful fallback can log an exhausted primary provider before
        # a later test/dependency failure; that warning must not suppress the
        # corrective retry for the later failure.
        if "Generate bounded patch proposal" in names:
            archive = get(f"{base}/actions/jobs/{job['id']}/logs")
            if contains_quota_exhaustion(_decode_logs(archive)):
                exhausted = True
    retryable = bool(failed_steps) and not exhausted
    return {
        "exhausted": exhausted,
        "retryable": retryable,
        "failed_steps": sorted(set(failed_steps)),
    }


def inspect_run(repo: str, run_id: str, token: str) -> bool:
    """Backward-compatible quota-only inspection API."""
    return bool(inspect_run_details(repo, run_id, token)["exhausted"])


def main() -> int:
    repo = os.environ["GITHUB_REPOSITORY"]
    run_id = os.environ["WORKFLOW_RUN_ID"]
    token = os.environ["GITHUB_TOKEN"]
    result = inspect_run_details(repo, run_id, token)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"exhausted={'true' if result['exhausted'] else 'false'}\n")
        output.write(f"retryable={'true' if result['retryable'] else 'false'}\n")
        output.write(f"failed_steps={','.join(result['failed_steps'])}\n")
    if result["exhausted"]:
        print("Provider quota/manual-diagnosis marker confirmed; suppressing automatic retry.")
    elif result["retryable"]:
        print("A retryable agent stage failed; a bounded corrective rerun is eligible.")
    else:
        print("Failure occurred outside retryable agent stages; suppressing blind rerun.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
