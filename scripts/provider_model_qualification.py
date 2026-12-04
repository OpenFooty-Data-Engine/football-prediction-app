"""Discover and live-qualify a bounded shortlist of NVIDIA and Gemini models.

Each candidate must return the same exact patch-agent envelope used at runtime.
Only candidates that pass the structured patch-schema check are eligible. The
curated capability order is preferred over raw latency so a tiny/fast model does
not win when a more capable candidate also passes.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.cloud_agent import patch_agent

MAX_CANDIDATES = 5
MAX_OUTPUT_TOKENS = 2048
EXPECTED_PATCH_RESPONSE = {
    "summary": "qualification pass",
    "changes": [{
        "repo": patch_agent.REPO_NAMES["app"],
        "path": "qualification_probe.py",
        "content": "qualification-probe",
    }],
}
PROMPT = (
    'Return only one JSON object matching the patch-agent schema exactly. '
    'Use summary="qualification pass" and one changes item with repo="' + patch_agent.REPO_NAMES["app"] + '", '
    'path="qualification_probe.py", and content="qualification-probe". '
    'The object must contain exactly the keys summary and changes; the change item must contain '
    'exactly repo, path and content. Do not use markdown or add any other keys.'
)
NVIDIA_PREFERRED = (
    patch_agent.NVIDIA_DEFAULT_MODEL,
    "deepseek-ai/deepseek-v4-flash",
    "bigcode/starcoder2-15b",
    "nvidia/nemotron-3.5-bolt-e4b",
    "meta/llama-3.1-70b-instruct",
    "meta/llama-3.1-8b-instruct",
)
GEMINI_PREFERRED = (
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash",
)


def _unique_limited(values: list[str], configured: str = "") -> list[str]:
    # The authenticated catalogue is authoritative. A stale environment
    # override must never be sent to inference merely because it is configured.
    ordered = list(dict.fromkeys(value for value in values if value))
    if configured and configured in ordered:
        ordered.remove(configured)
        ordered.insert(0, configured)
    return ordered[:MAX_CANDIDATES]


def discover_candidates(provider: str, key: str, configured: str = "") -> list[str]:
    """Return at most five plausible chat/coding models from the authenticated catalogue."""
    if provider == "NVIDIA":
        try:
            envelope = patch_agent._get_provider_json(
                "https://integrate.api.nvidia.com/v1/models",
                {"Authorization": f"Bearer {key}"}, "NVIDIA")
        except patch_agent.ProviderConfigurationError as exc:
            if "HTTP 404" in str(exc):
                return _unique_limited([patch_agent.NVIDIA_DEFAULT_MODEL], configured)
            raise
        rows = envelope.get("data", [])
        available = sorted({
            row["id"].strip() for row in rows
            if isinstance(row, dict) and isinstance(row.get("id"), str)
            and row["id"].strip()
            and not any(term in row["id"].lower()
                        for term in ("embed", "embedding", "rerank", "reward", "guard", "gliner", "pii", "vision", "image", "audio", "speech", "whisper", "tts", "moderation", "classif", "ocr", "segment", "clip", "diffusion", "video"))
        }) if isinstance(rows, list) else []
        if not available:
            raise patch_agent.ProviderConfigurationError(
                "NVIDIA catalogue returned no candidate model IDs")
        preferred = [name for name in NVIDIA_PREFERRED if name in available]
        return _unique_limited(preferred + [name for name in available if name not in preferred], configured)

    if provider == "Gemini":
        envelope = patch_agent._get_provider_json(
            patch_agent.GEMINI_ENDPOINT, {"x-goog-api-key": key}, "Gemini")
        rows = envelope.get("models", [])
        available = []
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            name, methods = row.get("name", ""), row.get("supportedGenerationMethods", [])
            if (isinstance(name, str) and name.startswith("models/")
                    and isinstance(methods, list) and "generateContent" in methods):
                available.append(name.removeprefix("models/"))
        if not available:
            raise patch_agent.ProviderConfigurationError(
                "Gemini catalogue exposed no generateContent models")
        preferred = [name for name in GEMINI_PREFERRED if name in available]
        return _unique_limited(preferred + [name for name in sorted(set(available)) if name not in preferred], configured)

    raise ValueError(f"Unsupported provider: {provider}")


def _gemini_text(envelope: dict) -> str:
    candidates = envelope.get("candidates", [])
    if not candidates or not isinstance(candidates[0], dict):
        raise RuntimeError("Gemini returned no candidate")
    candidate = candidates[0]
    if candidate.get("finishReason") != "STOP":
        raise RuntimeError(f"Gemini did not finish qualification cleanly ({candidate.get('finishReason', 'unknown')})")
    parts = candidate.get("content", {}).get("parts", [])
    return "".join(
        part.get("text", "") for part in parts
        if isinstance(part, dict) and part.get("thought") is not True
        and isinstance(part.get("text"), str)
    )


def infer_candidate(provider: str, key: str, model: str) -> dict:
    """Run one bounded, schema-constrained qualification request."""
    started = time.monotonic()
    if provider == "NVIDIA":
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": "You are being evaluated for exact patch-envelope JSON output. Follow the requested keys and values literally."},
                {"role": "user", "content": PROMPT},
            ],
            "max_tokens": MAX_OUTPUT_TOKENS,
            "temperature": 0,
            "stream": False,
        }
        envelope = patch_agent._post_provider_json(
            patch_agent.NVIDIA_ENDPOINT, {"Authorization": f"Bearer {key}"},
            payload, "NVIDIA")
        raw = patch_agent.extract_text(envelope)
    else:
        schema = {
            "type": "OBJECT",
            "properties": {
                "summary": {"type": "STRING"},
                "changes": {
                    "type": "ARRAY",
                    "items": {
                        "type": "OBJECT",
                        "properties": {
                            "repo": {"type": "STRING"},
                            "path": {"type": "STRING"},
                            "content": {"type": "STRING"},
                        },
                        "required": ["repo", "path", "content"],
                    },
                },
            },
            "required": ["summary", "changes"],
        }
        payload = {
            "systemInstruction": {"parts": [{"text": "You are being evaluated for exact patch-envelope JSON output. Follow the requested keys and values literally."}]},
            "contents": [{"role": "user", "parts": [{"text": PROMPT}]}],
            "generationConfig": {
                "maxOutputTokens": MAX_OUTPUT_TOKENS,
                "responseMimeType": "application/json",
                "responseSchema": schema,
            },
        }
        envelope = patch_agent._post_provider_json(
            f"{patch_agent.GEMINI_ENDPOINT}/{model}:generateContent",
            {"x-goog-api-key": key}, payload, "Gemini")
        raw = _gemini_text(envelope)

    parsed = patch_agent.parse_json_object(raw)
    if parsed != EXPECTED_PATCH_RESPONSE:
        raise RuntimeError("Candidate failed the exact patch-envelope/schema qualification check")
    return {
        "model": model,
        "status": "PASS",
        "latency_ms": round((time.monotonic() - started) * 1000),
    }


def qualify_provider(provider: str, key: str, configured: str = "") -> dict:
    if not key:
        return {"provider": provider, "status": "FAIL", "diagnostic": "Required API key is missing"}
    try:
        candidates = discover_candidates(provider, key, configured)
    except Exception as exc:
        diagnostic = str(exc).replace(key, "[REDACTED]")
        return {"provider": provider, "status": "FAIL", "diagnostic": " ".join(diagnostic.split())[:400]}

    results = []
    for model in candidates:
        try:
            results.append(infer_candidate(provider, key, model))
        except Exception as exc:
            diagnostic = str(exc).replace(key, "[REDACTED]")
            results.append({
                "model": model,
                "status": "FAIL",
                "diagnostic": " ".join(diagnostic.split())[:300],
            })
    passing = [item for item in results if item["status"] == "PASS"]
    if not passing:
        return {"provider": provider, "status": "FAIL", "candidates": results}
    # Candidate order is a curated capability preference. Latency is retained
    # as evidence, but must not make a smaller/faster model outrank a more
    # capable candidate when both pass the exact patch-envelope check.
    priority = {model: index for index, model in enumerate(candidates)}
    winner = min(passing, key=lambda item: priority[item["model"]])
    return {
        "provider": provider,
        "status": "PASS",
        "recommended_model": winner["model"],
        "selection_basis": "preferred capability order among exact patch-schema passes; latency is diagnostic",
        "candidates": results,
    }


def main() -> int:
    results = [
        qualify_provider("NVIDIA", os.environ.get("NVIDIA_API_KEY", "").strip(),
                         os.environ.get("NVIDIA_MODEL", "").strip()),
        qualify_provider("Gemini", os.environ.get("GEMINI_API_KEY", "").strip(),
                         os.environ.get("GEMINI_MODEL", "").strip()),
    ]
    print("Live model qualification: " + json.dumps(results, sort_keys=True))
    return 0 if all(item["status"] == "PASS" for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
