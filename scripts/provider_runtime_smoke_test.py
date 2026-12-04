"""Read-only live smoke test of the exact production NVIDIA/Gemini runtime routes.

Each route performs live model qualification and one harmless JSON inference.
This script never creates patches, writes repository files, or touches football data.
"""
from __future__ import annotations

import json
import os
import sys

from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.cloud_agent import patch_agent

PROMPT = (
    'Return exactly one JSON object with keys "summary" and "changes". '
    'Set summary to "runtime smoke test passed" and changes to an empty array. '
    'Do not include markdown fences or additional text.'
)
PAYLOAD = {
    "messages": [
        {"role": "system", "content": "You are performing a read-only provider runtime smoke test. Follow the JSON schema exactly."},
        {"role": "user", "content": PROMPT},
    ],
    "max_completion_tokens": 32768,
    "temperature": 0,
}


def _validate(envelope: dict, provider: str) -> dict:
    result = patch_agent._parse_model_response(envelope)
    if result.get("summary") != "runtime smoke test passed" or result.get("changes") != []:
        raise RuntimeError(f"{provider} returned an unexpected smoke-test result")
    patch_agent._validate_requested_targets(result, "app", [])
    return result


def _run_provider(provider: str, key: str, configured_model: str) -> dict:
    if not key:
        return {"provider": provider, "status": "FAIL", "diagnostic": "Required API key secret is missing"}
    try:
        if provider == "NVIDIA":
            envelope = patch_agent._request_nvidia(key, PAYLOAD, model=configured_model)
        else:
            envelope = patch_agent._request_gemini(key, PAYLOAD, model=configured_model)
        _validate(envelope, provider)
        # Runtime helpers print the selected live-qualified model. Do not print
        # model response content, request data, or credentials here.
        return {"provider": provider, "status": "PASS"}
    except Exception as exc:
        message = str(exc).replace(key, "[REDACTED]")
        return {
            "provider": provider,
            "status": "FAIL",
            "diagnostic": " ".join(message.split())[:400],
        }


def main() -> int:
    results = [
        _run_provider(
            "NVIDIA",
            os.environ.get("NVIDIA_API_KEY", "").strip(),
            os.environ.get("NVIDIA_MODEL", "").strip(),
        ),
        _run_provider(
            "Gemini",
            os.environ.get("GEMINI_API_KEY", "").strip(),
            os.environ.get("GEMINI_MODEL", "").strip(),
        ),
    ]
    print("Production runtime smoke summary: " + json.dumps(results, sort_keys=True))
    return 0 if all(item["status"] == "PASS" for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
