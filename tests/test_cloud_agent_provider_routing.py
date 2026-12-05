from unittest import TestCase
from unittest.mock import patch
import io
import urllib.error

from scripts.cloud_agent import patch_agent


def _ok_envelope():
    return {"choices": [{"message": {"content": '{"summary":"ok","changes":[{"repo":"OpenFooty-Data-Engine","path":"src/example.py","content":"pass\\n"}]}'}}]}


class ProviderRoutingTests(TestCase):
    def test_external_providers_run_before_cloudflare_and_cloudflare_is_opt_in(self):
        accepted = {"summary": "ok", "changes": [{"repo": "OpenFooty-Data-Engine", "path": "src/example.py", "content": "pass\\n"}]}
        with (
            patch.object(patch_agent, "_request_nvidia", return_value=_ok_envelope()) as nvidia,
            patch.object(patch_agent, "_request_gemini") as gemini,
            patch.object(patch_agent, "_request_model") as cloudflare,
            patch.object(patch_agent, "_accept_provider_response", return_value=accepted),
        ):
            result = patch_agent.call_model(
                "cf-account", "cf-token", "task", "engine", "project",
                ["src/example.py"], [], "cf-account-2", "cf-token-2",
                "nvidia-key", "gemini-key",
            )
        self.assertEqual(result, accepted)
        nvidia.assert_called_once()
        gemini.assert_not_called()
        cloudflare.assert_not_called()

    def test_gemini_is_used_after_nvidia_configuration_failure(self):
        accepted = {"summary": "ok", "changes": [{"repo": "OpenFooty-Data-Engine", "path": "src/example.py", "content": "pass\\n"}]}
        with (
            patch.object(patch_agent, "_request_nvidia", side_effect=patch_agent.ProviderConfigurationError("NVIDIA 404")) as nvidia,
            patch.object(patch_agent, "_request_gemini", return_value=_ok_envelope()) as gemini,
            patch.object(patch_agent, "_accept_provider_response", return_value=accepted),
        ):
            result = patch_agent.call_model(
                "", "", "task", "engine", "project", ["src/example.py"], [],
                nvidia_api_key="nvidia-key", gemini_api_key="gemini-key",
            )
        self.assertEqual(result, accepted)
        nvidia.assert_called_once()
        gemini.assert_called_once()

    def test_invalid_gemini_json_gets_one_nonidentical_corrective_retry(self):
        with (
            patch.object(patch_agent, "_request_nvidia", side_effect=patch_agent.ProviderConfigurationError("NVIDIA 404")),
            patch.object(patch_agent, "_request_gemini", return_value={"response": "not json"}) as gemini,
            patch.object(patch_agent, "_accept_provider_response", side_effect=patch_agent.InvalidModelResponse("bad JSON")),
        ):
            with self.assertRaisesRegex(RuntimeError, "All configured inference providers failed"):
                patch_agent.call_model(
                    "", "", "task", "engine", "project", ["src/example.py"], [],
                    nvidia_api_key="nvidia-key", gemini_api_key="gemini-key",
                )
        self.assertEqual(gemini.call_count, 2)
        self.assertNotEqual(gemini.call_args_list[0].args[1], gemini.call_args_list[1].args[1])

    def test_nvidia_prefers_active_documented_chat_model_over_retired_catalogue_entry(self):
        catalogue = {"data": [
            {"id": "bigcode/starcoder2-15b"},
            {"id": "nvidia/nemotron-3.5-bolt-e4b"},
        ]}
        with patch.object(patch_agent, "_get_provider_json", return_value=catalogue):
            selected = patch_agent._discover_nvidia_model("nvidia-key")
        self.assertEqual(selected, "nvidia/nemotron-3.5-bolt-e4b")

    def test_nvidia_does_not_fall_back_to_arbitrary_catalogue_first_row(self):
        catalogue = {"data": [{"id": "bigcode/starcoder2-15b"}]}
        with patch.object(patch_agent, "_get_provider_json", return_value=catalogue):
            with self.assertRaisesRegex(
                patch_agent.ProviderConfigurationError,
                "none match a supported chat-completions candidate",
            ):
                patch_agent._discover_nvidia_model("nvidia-key")

    def test_runtime_model_selection_fails_closed_when_no_candidate_passes(self):
        with patch("scripts.provider_model_qualification.qualify_provider", return_value={
            "provider": "NVIDIA", "status": "FAIL", "candidates": [
                {"model": "retired/model", "status": "FAIL"},
            ],
        }):
            with self.assertRaisesRegex(patch_agent.ProviderConfigurationError, "no live-qualified model"):
                patch_agent._qualified_runtime_model("NVIDIA", "nvidia-key")

    def test_runtime_model_selection_uses_live_qualification_recommendation(self):
        with patch("scripts.provider_model_qualification.qualify_provider", return_value={
            "provider": "Gemini", "status": "PASS",
            "recommended_model": "gemini-3.5-flash-lite",
            "candidates": [{"model": "gemini-3.5-flash", "status": "PASS"},
                           {"model": "gemini-3.5-flash-lite", "status": "PASS"}],
        }) as qualify:
            selected = patch_agent._qualified_runtime_model("Gemini", "gemini-key")
        self.assertEqual(selected, "gemini-3.5-flash-lite")
        qualify.assert_called_once_with("Gemini", "gemini-key", "")

    def test_nvidia_uses_bearer_auth_and_documented_chat_completions_endpoint(self):
        with (
            patch.object(patch_agent, "_qualified_runtime_model", return_value="meta/llama-3.3-70b-instruct"),
            patch.object(patch_agent, "_post_provider_json", return_value={"choices": []}) as post,
        ):
            patch_agent._request_nvidia("nvidia-key", {"messages": [], "max_completion_tokens": 32768})
        args = post.call_args.args
        self.assertEqual(args[0], "https://integrate.api.nvidia.com/v1/chat/completions")
        self.assertEqual(args[1]["Authorization"], "Bearer nvidia-key")
        self.assertEqual(args[2]["model"], "meta/llama-3.3-70b-instruct")

    def test_gemini_uses_api_key_header_and_excludes_thought_parts_from_json(self):
        response = {"candidates": [{
            "finishReason": "STOP",
            "content": {"parts": [
                {"text": "internal reasoning should not be parsed", "thought": True},
                {"text": '{"summary":"ok","changes":[]}'},
            ]},
        }]}
        with (
            patch.object(patch_agent, "_qualified_runtime_model", return_value="gemini-3.5-flash"),
            patch.object(patch_agent, "_post_provider_json", return_value=response) as post,
        ):
            result = patch_agent._request_gemini(
                "gemini-key", {"messages": [
                    {"role": "system", "content": "system"},
                    {"role": "user", "content": "user"},
                ], "max_completion_tokens": 32768},
            )
        self.assertEqual(result["response"], '{"summary":"ok","changes":[]}')
        args = post.call_args.args
        self.assertEqual(args[1]["x-goog-api-key"], "gemini-key")
        self.assertEqual(args[2]["generationConfig"]["responseMimeType"], "application/json")
        self.assertNotIn("thinkingConfig", args[2]["generationConfig"])
        self.assertEqual(args[2]["generationConfig"]["maxOutputTokens"], 32768)

    def test_nvidia_function_not_found_404_reports_account_entitlement_problem(self):
        error = urllib.error.HTTPError(
            "https://integrate.api.nvidia.com/v1/chat/completions",
            404,
            "Not Found",
            {},
            io.BytesIO(b'{"status":404,"title":"Not Found","detail":"Function abc: Not found for account account-id"}'),
        )
        with self.assertRaisesRegex(patch_agent.ProviderConfigurationError, "Public API Endpoints entitlement"):
            patch_agent._provider_http_error(
                "NVIDIA", error,
                {"detail": "Function abc: Not found for account account-id"},
            )
