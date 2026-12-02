"""Minimal, non-mutating connectivity test for the cloud coding-agent backend."""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

MODEL = "@cf/zai-org/glm-4.7-flash"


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
        "max_tokens": 32,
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

    if result.get("success") is not True:
        print("Cloudflare returned an unsuccessful inference response.", file=sys.stderr)
        print(json.dumps(result.get("errors", []))[:1000], file=sys.stderr)
        return 1

    model_result = result.get("result") or {}
    text = model_result.get("response") or model_result.get("choices", [{}])[0].get(
        "message", {}
    ).get("content", "")
    if not isinstance(text, str) or not text.strip():
        print("Cloudflare returned no readable model response.", file=sys.stderr)
        return 1

    print("Cloudflare Workers AI inference succeeded.")
    print(f"Model: {MODEL}")
    print(f"Model response: {text[:300]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
