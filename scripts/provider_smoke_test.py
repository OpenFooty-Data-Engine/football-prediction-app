"""Live, minimal NVIDIA and Gemini credential/inference smoke test.

Only performs model discovery and one tiny JSON generation per provider.
Never prints credentials or sends GitHub tokens/provider output to artifacts.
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
    'Set summary to "provider smoke test passed" and changes to an empty array. '
    'Do not include markdown fences or additional text.'
)
PAYLOAD = {
    "messages": [
        {"role": "system", "content": "You are performing a connectivity smoke test. Follow the requested JSON shape exactly."},
        {"role": "user", "content": PROMPT},
    ],
    "max_completion_tokens": 32768,
    "temperature": 0,
}


def safe_error(exc: Exception, secret: str) -> str:
    message = str(exc).replace(secret, "[REDACTED]") if secret else str(exc)
    return " ".join(message.split())[:500]


def validate_response(envelope: dict, provider: str) -> None:
    if provider == "NVIDIA":
        raw = patch_agent.extract_text(envelope)
    else:
        raw = envelope.get("response", "")
    if not isinstance(raw, str) or not raw.strip():
        raise RuntimeError("Provider returned no text content")
    parsed = patch_agent.parse_json_object(raw)
    if not isinstance(parsed.get("summary"), str):
        raise RuntimeError("Provider JSON did not contain a string summary")
    if parsed.get("changes") != []:
        raise RuntimeError("Provider JSON did not contain the expected empty changes array")


def run_nvidia(key: str) -> dict:
    model = patch_agent._discover_nvidia_model(key, os.environ.get("NVIDIA_MODEL", ""))
    print(f"NVIDIA discovered model: {model}", flush=True)
    # Use the already-discovered model directly so the smoke test makes one
    # catalogue request and one inference request, with no second discovery.
    request_payload = {
        "model": model,
        "messages": PAYLOAD["messages"],
        "max_tokens": PAYLOAD.get("max_completion_tokens", 256),
        "temperature": 0,
        "stream": False,
    }
    try:
        envelope = patch_agent._post_provider_json(
            patch_agent.NVIDIA_ENDPOINT,
            {"Authorization": f"Bearer {key}"},
            request_payload,
            "NVIDIA",
        )
    except Exception as exc:
        raise RuntimeError(f"inference for discovered model {model!r} failed: {exc}") from None
    validate_response(envelope, "NVIDIA")
    return {"provider": "NVIDIA", "status": "PASS", "model": model}


def run_gemini(key: str) -> dict:
    model = patch_agent._discover_gemini_model(key, os.environ.get("GEMINI_MODEL", ""))
    envelope = patch_agent._request_gemini(key, PAYLOAD, model=model)
    validate_response(envelope, "Gemini")
    return {"provider": "Gemini", "status": "PASS", "model": model}


def main() -> int:
    providers = [
        ("NVIDIA", os.environ.get("NVIDIA_API_KEY", "").strip(), run_nvidia),
        ("Gemini", os.environ.get("GEMINI_API_KEY", "").strip(), run_gemini),
    ]
    results = []
    for name, key, runner in providers:
        if not key:
            results.append({"provider": name, "status": "FAIL", "diagnostic": "Required GitHub Actions secret is missing"})
            continue
        try:
            result = runner(key)
            results.append(result)
            print(f"{name}: PASS (model {result['model']})")
        except Exception as exc:  # report each provider independently; never echo secrets
            diagnostic = safe_error(exc, key)
            results.append({"provider": name, "status": "FAIL", "diagnostic": diagnostic})
            print(f"{name}: FAIL — {diagnostic}", file=sys.stderr)
    print("Provider smoke summary: " + json.dumps(results, sort_keys=True))
    return 0 if all(item["status"] == "PASS" for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
