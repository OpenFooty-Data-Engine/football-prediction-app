"""Fetch bounded, sanitized failure evidence from the previous agent attempt."""
from __future__ import annotations

import io
import json
import os
import re
import sys
import zipfile
from pathlib import Path
from urllib.request import Request

APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))
from scripts.retry_run_logs import safe_urlopen

OWNER_LOGIN = "jacksonader003-ship-it"
WORKFLOW_PROFILES = {
    ".github/workflows/cloud-ai-agent-pr-only.yml": {
        "name": "Cloud AI Agent - bounded PR proposal",
        "job": "Propose, validate, check and conditionally merge a bounded PR",
        "events": {"issue_comment", "workflow_dispatch", "schedule"},
        "steps": {
            "Generate bounded patch proposal",
            "Apply only exact approved target paths",
            "Run fixed offline test profile",
            "Install fixed app test dependencies",
            "Install fixed engine test dependencies",
        },
    },
    ".github/workflows/agent-lineup-qa.yml": {
        "name": "Agent Role - Lineup QA Helper",
        "job": "Read-only lineup QA",
        "events": {"workflow_run"},
        "steps": {"Review exact tested PR SHA"},
    },
}
EXPECTED_JOB = WORKFLOW_PROFILES[".github/workflows/cloud-ai-agent-pr-only.yml"]["job"]
RETRYABLE_STEPS = WORKFLOW_PROFILES[".github/workflows/cloud-ai-agent-pr-only.yml"]["steps"]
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
MAX_LOG_ARCHIVE_BYTES = 20 * 1024 * 1024
MAX_LOG_MEMBER_BYTES = 8 * 1024 * 1024
MAX_SUMMARY_CHARS = 12000
ERROR_PATTERN = re.compile(
    r"Traceback|AssertionError|NameError|ModuleNotFoundError|ImportError|"
    r"FAILED\b|ERROR:|FAIL:|InvalidModelResponse|ProviderConfigurationError|"
    r"QuotaExceeded|HTTPError|SyntaxError|TypeError|No module named|"
    r"Error: Process completed|timed out",
    re.IGNORECASE,
)


def _api_bytes(url: str, token: str) -> bytes:
    request = Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    with safe_urlopen(request, timeout=45) as response:
        data = response.read(MAX_LOG_ARCHIVE_BYTES + 1)
    if len(data) > MAX_LOG_ARCHIVE_BYTES:
        raise RuntimeError("GitHub API/log response exceeded the bounded download size")
    return data


def _api_json(url: str, token: str) -> dict:
    value = json.loads(_api_bytes(url, token).decode("utf-8"))
    if not isinstance(value, dict):
        raise RuntimeError("GitHub returned a non-object API response")
    return value


def _authorized_run(run: dict, repo: str, run_id: int, attempt: int) -> bool:
    actor = run.get("actor") or {}
    repository = run.get("repository") or {}
    path = str(run.get("path") or "")
    profile = WORKFLOW_PROFILES.get(path)
    return bool(
        profile
        and run.get("id") == run_id
        and run.get("name") == profile["name"]
        and repository.get("full_name") == repo
        and actor.get("login") == OWNER_LOGIN
        and run.get("head_branch") == "main"
        and run.get("event") in profile["events"]
        and run.get("run_attempt") == attempt
    )


def _job_failed_steps(jobs: list[dict], run: dict) -> list[tuple[dict, list[str]]]:
    profile = WORKFLOW_PROFILES.get(str(run.get("path") or ""))
    if not profile:
        return []
    result = []
    for job in jobs:
        if (not isinstance(job, dict) or job.get("name") != profile["job"]
            or job.get("conclusion") not in {"failure", "timed_out"}):
            continue
        names = [
            str(step.get("name"))
            for step in job.get("steps", [])
            if isinstance(step, dict)
            and step.get("name") in profile["steps"]
            and step.get("conclusion") in {"failure", "timed_out"}
        ]
        if names:
            result.append((job, names))
    return result


def _decode_log_archive(archive: bytes) -> str:
    if len(archive) > MAX_LOG_ARCHIVE_BYTES:
        raise RuntimeError("Previous attempt log archive exceeded the size limit")
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
            parts = []
            total = 0
            for name in bundle.namelist():
                if name.endswith("/") or not name.lower().endswith(".txt"):
                    continue
                info = bundle.getinfo(name)
                if info.file_size > MAX_LOG_MEMBER_BYTES:
                    continue
                data = bundle.read(name)
                total += len(data)
                if total > MAX_LOG_ARCHIVE_BYTES:
                    break
                parts.append(data.decode("utf-8", "replace"))
            return "\n".join(parts)
    except zipfile.BadZipFile:
        return archive.decode("utf-8", "replace")


def _redact(text: str) -> str:
    text = re.sub(
        r"(?i)(authorization\s*:\s*bearer\s+)[^\s]+",
        r"\1[REDACTED]",
        text,
    )
    text = re.sub(
        r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]{12,}\b",
        "[REDACTED]",
        text,
    )
    text = re.sub(r"\bgithub_pat_[A-Za-z0-9_]{12,}\b", "[REDACTED]", text)
    text = re.sub(
        r"(?i)\b(CLOUDFLARE_API_TOKEN2?|NVIDIA_API_KEY|GEMINI_API_KEY|"
        r"GH_AGENT_TOKEN|GITHUB_TOKEN)(\s*[:=]\s*)[^\s,;]+",
        r"\1\2[REDACTED]",
        text,
    )
    text = re.sub(
        r"(?i)\b([A-Z0-9_]*(?:API[_-]?KEY|ACCESS[_-]?TOKEN|SECRET|PASSWORD)[A-Z0-9_]*)"
        r"(\s*[:=]\s*)[^\s,;]+",
        r"\1\2[REDACTED]",
        text,
    )
    text = re.sub(r"\bsk-[A-Za-z0-9_-]{20,}\b", "[REDACTED]", text)
    return text


def summarize_failure(logs: str, failed_steps: list[str], previous_attempt: int) -> str:
    lines = logs.splitlines()
    selected: set[int] = set()
    for index, line in enumerate(lines):
        if ERROR_PATTERN.search(line):
            selected.update(range(max(0, index - 2), min(len(lines), index + 3)))
    if selected:
        indexes = sorted(selected)[-120:]
    else:
        indexes = list(range(max(0, len(lines) - 80), len(lines)))
    excerpt = "\n".join(lines[index] for index in indexes)
    excerpt = _redact(excerpt)
    header = (
        f"Previous attempt: {previous_attempt}\n"
        f"Failed retryable step(s): {', '.join(failed_steps)}\n"
        "Sanitized failure excerpts (not the full workflow log):\n"
    )
    result = header + excerpt
    return result[-MAX_SUMMARY_CHARS:]


def build_retry_context(
    run: dict,
    jobs: list[dict],
    logs_by_job: dict[int, str],
    repo: str,
    run_id: int,
    attempt: int,
) -> str:
    if not _authorized_run(run, repo, run_id, attempt):
        raise RuntimeError("Current workflow run failed owner/repository/workflow identity checks")
    if attempt > 3:
        raise RuntimeError("Automatic corrective retry cap reached; refusing another model run")
    if attempt <= 1:
        return ""
    failed = _job_failed_steps(jobs, run)
    if not failed:
        raise RuntimeError("Previous attempt has no failed retryable agent step; refusing a blind retry")
    summaries = []
    for job, failed_steps in failed:
        logs = logs_by_job.get(int(job["id"]), "")
        if not logs:
            raise RuntimeError("Previous attempt failure logs are unavailable; refusing a blind retry")
        if (
            "Generate bounded patch proposal" in failed_steps
            and any(marker.casefold() in logs.casefold() for marker in QUOTA_MARKERS)
        ):
            raise RuntimeError("Previous attempt hit provider quota/manual diagnosis during patch generation; refusing an unchanged retry")
        summaries.append(summarize_failure(logs, failed_steps, attempt - 1))
    return "\n\n---\n\n".join(summaries)


def collect_previous_attempt_context(repo: str, run_id: int, attempt: int, token: str) -> str:
    if attempt > 3:
        raise RuntimeError("Automatic corrective retry cap reached; refusing another model run")
    if attempt <= 1:
        return ""
    base = f"https://api.github.com/repos/{repo}"
    run = _api_json(f"{base}/actions/runs/{run_id}", token)
    previous = _api_json(
        f"{base}/actions/runs/{run_id}/attempts/{attempt - 1}/jobs?per_page=100",
        token,
    )
    jobs = previous.get("jobs")
    if not isinstance(jobs, list):
        raise RuntimeError("GitHub returned malformed previous-attempt job data")
    failed = _job_failed_steps(jobs, run)
    logs_by_job = {}
    for job, _ in failed:
        archive = _api_bytes(f"{base}/actions/jobs/{job['id']}/logs", token)
        logs_by_job[int(job["id"])] = _decode_log_archive(archive)
    return build_retry_context(run, jobs, logs_by_job, repo, run_id, attempt)


def _write_outputs(available: bool, path: str = "") -> None:
    output_path = os.environ.get("GITHUB_OUTPUT")
    if not output_path:
        return
    with open(output_path, "a", encoding="utf-8") as output:
        output.write(f"available={'true' if available else 'false'}\n")
        output.write(f"path={path}\n")


def main() -> int:
    attempt = int(os.environ.get("GITHUB_RUN_ATTEMPT", "1"))
    if attempt <= 1:
        _write_outputs(False)
        print("First attempt: no previous failure context is required.")
        return 0
    repo = os.environ["GITHUB_REPOSITORY"]
    run_id = int(os.environ["GITHUB_RUN_ID"])
    token = os.environ["GITHUB_TOKEN"]
    context = collect_previous_attempt_context(repo, run_id, attempt, token)
    if not context.strip():
        raise RuntimeError("Previous attempt failure context is empty; refusing a blind retry")
    runner_temp = Path(os.environ["RUNNER_TEMP"]).resolve()
    runner_temp.mkdir(parents=True, exist_ok=True)
    path = runner_temp / f"agent-retry-context-{run_id}-attempt-{attempt - 1}.txt"
    path.write_text(context, encoding="utf-8")
    _write_outputs(True, str(path))
    print(f"Loaded sanitized failure evidence from attempt {attempt - 1} for corrective retry.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
