# AI provider key configuration

This note documents the credential and request contract used by the bounded cloud patch proposer.

## GitHub Actions secrets

Store credentials as repository Actions secrets in the app repository. The workflow injects them into the Generate bounded patch proposal step as environment variables; never place key values in workflow literals, command arguments, committed files, artifacts, prompts, or logs.

| Secret | Provider | Required format / use |
|---|---|---|
| NVIDIA_API_KEY | NVIDIA hosted NIM | NVIDIA API key. Sent only as Authorization: Bearer <key>. |
| GEMINI_API_KEY | Gemini Developer API | Google AI Studio Gemini API key. Sent only as x-goog-api-key: <key>. |
| CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID | Cloudflare Workers AI | Optional; ignored unless ENABLE_CLOUDFLARE_AI=true. |
| CLOUDFLARE_API_TOKEN2, CLOUDFLARE_ACCOUNT_ID2 | Cloudflare Workers AI secondary account | Optional; ignored unless ENABLE_CLOUDFLARE_AI=true. |

GitHub does not pass Actions secrets to workflows triggered from forks or Dependabot. The workflow must continue to fail closed when required credentials are absent. Prefer environment variables over command-line arguments because process arguments can be visible to other users or captured by audit tooling.

## NVIDIA request contract

- Base URL: https://integrate.api.nvidia.com
- Chat completion: POST /v1/chat/completions
- Authentication: HTTP Bearer token
- Model ID: account/model identifier, defaulting to documented deepseek-ai/deepseek-v4-flash; override with Actions variable NVIDIA_MODEL.

The proposer sends the key in the Authorization header and does not put it in a URL or request body. It no longer depends on a preliminary GET /v1/models call: that catalogue request was returning 404 and is not required by the documented chat-completions contract. A 404 from the actual POST remains a provider configuration/access failure; check that the key belongs to NVIDIA NIM hosted inference, that public API endpoint access is enabled for the account, and that the selected model is available to that account. The workflow reports the provider's sanitized error message without exposing the key.

## Gemini request contract

- Base URL: https://generativelanguage.googleapis.com/v1beta/models
- Model discovery: GET /v1beta/models
- Generation: POST /v1beta/models/{model}:generateContent
- Authentication: x-goog-api-key header
- Model ID: default gemini-3.5-flash; override with Actions variable GEMINI_MODEL.

The proposer filters discovered models to those advertising generateContent, requests application/json with a response schema, and uses the non-streaming response. Thinking parts are excluded from the JSON patch text. The request allows up to 32,768 output tokens; a response ending with MAX_TOKENS is rejected rather than treated as a complete patch.

## Provider order and retries

1. NVIDIA is attempted first when NVIDIA_API_KEY is present.
2. Gemini is attempted next when GEMINI_API_KEY is present.
3. Cloudflare is not called unless ENABLE_CLOUDFLARE_AI=true; when enabled, it is the final fallback.
4. Permanent configuration/access failures skip that provider. Transient transport/service failures receive bounded retries. Invalid structured output is not retried identically because repeating the same prompt is unlikely to repair a deterministic response-format problem.

No provider call receives GitHub write credentials. Provider output remains an untrusted proposal subject to exact-path validation, offline tests, PR checks, independent review, and existing signoff/merge controls.

## Sources

- NVIDIA NIM hosted LLM API reference: https://docs.api.nvidia.com/nim/reference/llm-apis
- Google Gemini API reference and authentication: https://ai.google.dev/api
- GitHub Actions using secrets: https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets