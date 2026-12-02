"""Minimal, non-mutating connectivity test for the cloud coding-agent backend."""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

MODEL = "@cf/zai-org/glm-4.7-flash"


def _extract_text(envelope: dict) -> str:
    """Accept both Workers AI run responses and OpenAI-compatible chat shapes."""
    model_result = envelope.get("result") or envelope
    if not isinstance(model_result, dict):
        return ""

    response = model_result.get("response")
    if isinstance(response, str) and response.strip():
        return response

    choices = model_result.get("choices") or envelope.get("choices") or []
    if choices and isinstance(choices[0], dict):
        message = choices[0].get("message") or {}
        content = message.get("content", "")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "".join(
                part.get("text", "")
                for part in content
                if isinstance(part, dict) and isinstance(part.get("text"), str)
            )
    return ""


def main() -> int:
    account_id = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if not account_id or not token:
        print(
            "Missing CLOUDFLARE_ACCOUNT_ID or CLOUDFLARE_API_TOKEN GitHub Actions secret.",
            file=sys.stderr,
        )
        return 2

    url = (
        "https://api.cloudflare.com/client/v4/accounts/"
        f"{account_id}/ai/run/{MODEL}"
    )
    payload = {
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a connectivity-test assistant. Do not request or reveal "
                    "credentials. Reply with exactly: CLOUDFLARE_AI_READY"
                ),
            },
            {"role": "user", "content": "Confirm that inference is working."},
        ],
        "max_completion_tokens": 96,
        "chat_template_kwargs": {"enable_thinking": False},
        "temperature": 0,
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # Do not print request headers or secrets.
        detail = exc.read(1000).decode("utf-8", errors="replace")
        print(f"Cloudflare inference failed (HTTP {exc.code}): {detail}", file=sys.stderr)
        return 1
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"Cloudflare inference request failed: {type(exc).__name__}", file=sys.stderr)
        return 1

    if not isinstance(result, dict) or result.get("success") is not True:
        print("Cloudflare returned an unsuccessful inference response.", file=sys.stderr)
        errors = result.get("errors", []) if isinstance(result, dict) else []
        print(json.dumps(errors)[:1000], file=sys.stderr)
        return 1

    text = _extract_text(result)
    if not text.strip():
        # Report structure only; never print model content, request headers, or secrets.
        model_result = result.get("result") or {}
        choices = model_result.get("choices", []) if isinstance(model_result, dict) else []
        first_choice = choices[0] if choices and isinstance(choices[0], dict) else {}
        print("Cloudflare returned a successful response without readable text.", file=sys.stderr)
        print(
            "Response structure: "
            + json.dumps(
                {
                    "top_level_keys": sorted(result.keys()),
                    "result_keys": sorted(model_result.keys())
                    if isinstance(model_result, dict)
                    else [],
                    "choice_count": len(choices) if isinstance(choices, list) else 0,
                    "first_choice_keys": sorted(first_choice.keys()),
                    "finish_reason": first_choice.get("finish_reason"),
                }
            ),
            file=sys.stderr,
        )
        return 1

    print("Cloudflare Workers AI inference succeeded.")
    print(f"Model: {MODEL}")
    print(f"Model response: {text[:300]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
