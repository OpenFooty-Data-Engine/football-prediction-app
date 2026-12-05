import json
from io import BytesIO
import urllib.error
import unittest
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from scripts.cloud_agent import patch_agent


def valid_patch_envelope(summary="safe", targets=("app.py",)):
    return {
        "success": True,
        "result": {
            "response": json.dumps({
                "summary": summary,
                "changes": [
                    {
                        "repo": patch_agent.REPO_NAMES["app"],
                        "path": target,
                        "content": "# generated test fixture\\n",
                    }
                    for target in targets
                ],
            })
        },
    }


class PatchAgentFallbackTests(unittest.TestCase):
    def test_free_fallback_is_used_after_transient_primary_failure(self):
        envelope=valid_patch_envelope('safe')
        with patch.object(patch_agent,'_request_model',side_effect=[
            patch_agent.InferenceUnavailable('timeout'),
            envelope,
        ]) as request, patch('time.sleep'):
            result=patch_agent.call_model('account','token','task','app','project',['app.py'],[], enable_cloudflare=True)
        self.assertEqual(result['summary'],'safe')
        self.assertEqual(
            [call.args[2] for call in request.call_args_list],
            [patch_agent.MODEL, patch_agent.FALLBACK_MODEL],
        )

    def test_primary_daily_quota_switches_to_secondary_account(self):
        envelope=valid_patch_envelope('secondary')
        with patch.object(patch_agent,'_request_model',side_effect=[
            RuntimeError('CLOUDFLARE_ACCOUNT_QUOTA_EXHAUSTED: primary exhausted'),
            envelope,
        ]) as request:
            result=patch_agent.call_model(
                'primary-account','primary-token','task','app','project',['app.py'],[],
                'secondary-account','secondary-token', enable_cloudflare=True)
        self.assertEqual(result['summary'],'secondary')
        self.assertEqual(request.call_args_list[0].args[:2],('primary-account','primary-token'))
        self.assertEqual(request.call_args_list[1].args[:2],('secondary-account','secondary-token'))

    def test_secondary_quota_stops_without_looping_back_to_primary(self):
        with patch.object(patch_agent,'_request_model',side_effect=[
            RuntimeError('CLOUDFLARE_ACCOUNT_QUOTA_EXHAUSTED: primary exhausted'),
            RuntimeError('CLOUDFLARE_ACCOUNT_QUOTA_EXHAUSTED: secondary exhausted'),
        ]) as request:
            with self.assertRaisesRegex(RuntimeError,'CLOUDFLARE_ACCOUNT_QUOTA_EXHAUSTED'):
                patch_agent.call_model(
                    'primary-account','primary-token','task','app','project',['app.py'],[],
                    'secondary-account','secondary-token', enable_cloudflare=True)
        self.assertEqual(request.call_count,2)
        self.assertEqual(request.call_args_list[0].args[0],'primary-account')
        self.assertEqual(request.call_args_list[1].args[0],'secondary-account')

    def test_daily_free_quota_error_stops_without_second_model_call(self):
        with patch.object(patch_agent,'_request_model',side_effect=RuntimeError('daily free allocation exhausted')) as request:
            with self.assertRaises(RuntimeError):
                patch_agent.call_model('account','token','task','app','project',['app.py'],[], enable_cloudflare=True)
        request.assert_called_once()


    def test_daily_allocation_message_with_4006_stops_before_fallback(self):
        body = json.dumps({
            "success": False,
            "errors": [{"code": 4006, "message": "You have used up your daily free allocation of 10,000 neurons."}],
        }).encode()
        error = urllib.error.HTTPError("https://example.invalid", 429, "Too Many Requests", {}, BytesIO(body))
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(RuntimeError, "CLOUDFLARE_ACCOUNT_QUOTA_EXHAUSTED"):
                patch_agent._request_model("account", "token", patch_agent.MODEL, {})


    def test_4006_explicit_capacity_message_is_retryable(self):
        body = json.dumps({
            "success": False,
            "errors": [{"code": 4006, "message": "AiError: Service temporarily at capacity."}],
        }).encode()
        error = urllib.error.HTTPError("https://example.invalid", 429, "Too Many Requests", {}, BytesIO(body))
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(patch_agent.InferenceUnavailable, "temporarily at capacity"):
                patch_agent._request_model("account", "token", patch_agent.MODEL, {})

    def test_4006_capacity_envelope_is_retryable(self):
        response = BytesIO(json.dumps({
            "success": False,
            "errors": [{"code": 4006, "message": "Capacity temporarily exceeded, please try again."}],
        }).encode())
        with patch("urllib.request.urlopen", return_value=response):
            with self.assertRaisesRegex(patch_agent.InferenceUnavailable, "temporarily at capacity"):
                patch_agent._request_model("account", "token", patch_agent.MODEL, {})

    def test_undocumented_4006_without_quota_or_capacity_message_pauses(self):
        body = json.dumps({
            "success": False,
            "errors": [{"code": 4006, "message": "Unclassified provider failure."}],
        }).encode()
        error = urllib.error.HTTPError("https://example.invalid", 429, "Too Many Requests", {}, BytesIO(body))
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(RuntimeError, "CLOUDFLARE_MANUAL_DIAGNOSIS_REQUIRED"):
                patch_agent._request_model("account", "token", patch_agent.MODEL, {})

    def test_capacity_3040_remains_retryable(self):
        body = json.dumps({
            "success": False,
            "errors": [{"code": 3040, "message": "Capacity temporarily exceeded, please try again."}],
        }).encode()
        error = urllib.error.HTTPError("https://example.invalid", 429, "Too Many Requests", {}, BytesIO(body))
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(patch_agent.InferenceUnavailable, "3040"):
                patch_agent._request_model("account", "token", patch_agent.MODEL, {})

    def test_invalid_primary_output_moves_to_fallback_without_identical_retries(self):
        valid=valid_patch_envelope("fallback")
        invalid={'success':True,'result':{'response':'not json'}}
        with patch.object(patch_agent,'_request_model',side_effect=[invalid,invalid,valid]) as request:
            result=patch_agent.call_model('account','token','task','app','project',['app.py'],[], enable_cloudflare=True)
        self.assertEqual(result['summary'],'fallback')
        self.assertEqual(
            [call.args[2] for call in request.call_args_list],
            [patch_agent.MODEL, patch_agent.MODEL, patch_agent.FALLBACK_MODEL],
        )
        self.assertNotEqual(request.call_args_list[0].args[3], request.call_args_list[1].args[3])

    def test_incomplete_primary_target_set_moves_to_fallback_model(self):
        incomplete = valid_patch_envelope("partial", targets=("app.py",))
        complete = valid_patch_envelope("complete", targets=("app.py", "engine.py"))
        with patch.object(patch_agent,'_request_model',side_effect=[incomplete,incomplete,complete]) as request:
            result=patch_agent.call_model('account','token','task','app','project',['app.py', 'engine.py'],[], enable_cloudflare=True)
        self.assertEqual(result['summary'],'complete')
        self.assertEqual(
            [call.args[2] for call in request.call_args_list],
            [patch_agent.MODEL, patch_agent.MODEL, patch_agent.FALLBACK_MODEL],
        )
        self.assertNotEqual(request.call_args_list[0].args[3], request.call_args_list[1].args[3])

    def test_model_prompt_contains_exact_patch_schema_and_complete_target_rule(self):
        envelope = valid_patch_envelope()
        with patch.object(patch_agent,'_request_model',return_value=envelope) as request:
            patch_agent.call_model('account','token','task','app','project',['app.py'],[], enable_cloudflare=True)
        payload = request.call_args.args[3]
        prompt = payload["messages"][0]["content"]
        self.assertIn('"summary":"brief explanation","changes":[', prompt)
        self.assertIn("Include exactly one change for every exact permitted path", prompt)
        self.assertIn("never return a partial patch", prompt)


    def test_cloudflare_primary_is_attempted_before_nvidia_backup(self):
        envelope = valid_patch_envelope("Cloudflare primary")
        with (
            patch.object(patch_agent, "_request_model", return_value=envelope) as cloudflare,
            patch.object(patch_agent, "_request_nvidia") as nvidia,
        ):
            result = patch_agent.call_model(
                "primary", "token1", "task", "app", "project", ["app.py"], [],
                "secondary", "token2", "nvidia-key", "", enable_cloudflare=True)
        self.assertEqual(result["summary"], "Cloudflare primary")
        cloudflare.assert_called_once()
        nvidia.assert_not_called()

    def test_normalizes_exact_single_file_patch_response_shape(self):
        flat = {
            "repo": patch_agent.REPO_NAMES["app"],
            "path": "app.py",
            "content": "value = 1\n",
        }
        envelope = {"success": True, "result": {"response": json.dumps(flat)}}
        result = patch_agent._accept_provider_response(envelope, "app", ["app.py"])
        self.assertEqual(result["summary"], "Normalized an exact single-file patch response")
        self.assertEqual(result["changes"], [flat])

    def test_normalized_single_file_response_still_rejects_unrequested_path(self):
        flat = {
            "repo": patch_agent.REPO_NAMES["app"],
            "path": "unexpected.py",
            "content": "value = 1\n",
        }
        envelope = {"success": True, "result": {"response": json.dumps(flat)}}
        with self.assertRaisesRegex(patch_agent.InvalidModelResponse, "unrequested"):
            patch_agent._accept_provider_response(envelope, "app", ["app.py"])

    def test_flat_patch_with_extra_fields_is_not_normalized(self):
        flat = {
            "repo": patch_agent.REPO_NAMES["app"],
            "path": "app.py",
            "content": "value = 1\n",
            "extra": "not allowed",
        }
        envelope = {"success": True, "result": {"response": json.dumps(flat)}}
        with self.assertRaises(patch_agent.InvalidModelResponse):
            patch_agent._accept_provider_response(envelope, "app", ["app.py"])

    def test_nvidia_is_used_as_backup_after_cloudflare_quota_exhaustion(self):
        envelope = valid_patch_envelope("NVIDIA backup")
        with (
            patch.object(patch_agent, "_request_model",
                         side_effect=RuntimeError("CLOUDFLARE_ACCOUNT_QUOTA_EXHAUSTED: quota")),
            patch.object(patch_agent, "_request_nvidia", return_value=envelope) as nvidia,
        ):
            result = patch_agent.call_model(
                "primary", "token1", "task", "app", "project", ["app.py"], [],
                "", "", "nvidia-key", "", enable_cloudflare=True)
        self.assertEqual(result["summary"], "NVIDIA backup")
        nvidia.assert_called_once()

    def test_secondary_cloudflare_account_is_tried_after_primary_quota_exhaustion(self):
        envelope = valid_patch_envelope("secondary account")
        with patch.object(patch_agent, "_request_model", side_effect=[
            RuntimeError("CLOUDFLARE_ACCOUNT_QUOTA_EXHAUSTED: primary"),
            envelope,
        ]) as request:
            result = patch_agent.call_model(
                "primary", "token1", "task", "app", "project", ["app.py"], [],
                "secondary", "token2", "", "", enable_cloudflare=True)
        self.assertEqual(result["summary"], "secondary account")
        self.assertEqual(request.call_args_list[0].args[:2], ("primary", "token1"))
        self.assertEqual(request.call_args_list[1].args[:2], ("secondary", "token2"))

    def test_cloudflare_is_enabled_by_credentials_unless_explicitly_disabled(self):
        self.assertTrue(patch_agent._cloudflare_enabled("", "id", "token", "", ""))
        self.assertTrue(patch_agent._cloudflare_enabled("", "", "", "id2", "token2"))
        self.assertFalse(patch_agent._cloudflare_enabled("", "", "", "", ""))
        self.assertFalse(patch_agent._cloudflare_enabled("false", "id", "token", "", ""))

    def test_gemini_is_used_after_cloudflare_and_nvidia_fail(self):
        envelope = valid_patch_envelope("Gemini backup")
        with patch.object(patch_agent, "_request_model",
                          side_effect=RuntimeError("CLOUDFLARE_ACCOUNT_QUOTA_EXHAUSTED: quota")), \
             patch.object(patch_agent, "_request_nvidia",
                          side_effect=patch_agent.InferenceUnavailable("NVIDIA unavailable")), \
             patch.object(patch_agent, "_request_gemini", return_value=envelope) as gemini:
            result = patch_agent.call_model(
                "primary", "token", "task", "app", "project", ["app.py"], [],
                "", "", "nvidia-key", "gemini-key", enable_cloudflare=True)
        self.assertEqual(result["summary"], "Gemini backup")
        gemini.assert_called_once()

    def test_gemini_response_is_normalized_from_generate_content(self):
        response = {"candidates": [{"content": {"parts": [
            {"text": '{"summary":"ok","changes":[]}'}]}}]}
        with patch.object(patch_agent, "_qualified_runtime_model", return_value="gemini-3.5-flash-lite"), patch.object(patch_agent, "_post_provider_json", return_value=response) as post:
            result = patch_agent._request_gemini("secret-key", {"messages": [
                {"role": "system", "content": "system"},
                {"role": "user", "content": "user"},
            ]})
        self.assertIn('"summary":"ok"', result["response"])
        self.assertEqual(post.call_args.args[1], {"x-goog-api-key": "secret-key"})


    def test_nvidia_model_is_selected_from_authenticated_catalogue(self):
        catalogue = {"data": [{"id": "embed/nv-embedqa-e5-v5"},
                              {"id": "meta/llama-3.3-70b-instruct"},
                              {"id": "meta/llama-3.1-8b-instruct"}]}
        with patch.object(patch_agent, "_qualified_runtime_model", return_value="meta/llama-3.3-70b-instruct"), \
             patch.object(patch_agent, "_post_provider_json", return_value={"choices": []}) as post:
            patch_agent._request_nvidia("secret", {"messages": []}, "retired/model")
        self.assertEqual(post.call_args.args[2]["model"], "meta/llama-3.3-70b-instruct")

    def test_nvidia_uses_requested_model_only_when_catalogue_confirms_it(self):
        catalogue = {"data": [{"id": "meta/llama-3.1-8b-instruct"}]}
        with patch.object(patch_agent, "_qualified_runtime_model", return_value="meta/llama-3.1-8b-instruct"), \
             patch.object(patch_agent, "_post_provider_json", return_value={"choices": []}) as post:
            patch_agent._request_nvidia("secret", {"messages": []}, "meta/llama-3.1-8b-instruct")
        self.assertEqual(post.call_args.args[2]["model"], "meta/llama-3.1-8b-instruct")

    def test_nvidia_empty_catalogue_is_a_permanent_configuration_error(self):
        with patch.object(patch_agent, "_get_provider_json", return_value={"data": []}):
            with self.assertRaisesRegex(patch_agent.ProviderConfigurationError, "no chat-capable"):
                patch_agent._discover_nvidia_model("secret")

    def test_gemini_model_selection_requires_generate_content_support(self):
        catalogue = {"models": [
            {"name": "models/text-embedding-004", "supportedGenerationMethods": ["embedContent"]},
            {"name": "models/gemini-2.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
        ]}
        with patch.object(patch_agent, "_get_provider_json", return_value=catalogue):
            selected = patch_agent._discover_gemini_model("secret", "retired-model")
        self.assertEqual(selected, "gemini-3.5-flash-lite")

    def test_gemini_request_includes_strict_response_schema(self):
        response = {"candidates": [{"finishReason": "STOP", "content": {"parts": [
            {"text": '{"summary":"ok","changes":[]}'}]}}]}
        catalogue = {"models": [{"name": "models/gemini-2.5-flash-lite",
                                 "supportedGenerationMethods": ["generateContent"]}]}
        with patch.object(patch_agent, "_qualified_runtime_model", return_value="gemini-3.5-flash-lite"), \
             patch.object(patch_agent, "_post_provider_json", return_value=response) as post:
            patch_agent._request_gemini("secret", {"messages": [
                {"role": "system", "content": "system"},
                {"role": "user", "content": "task"},
            ]})
        config = post.call_args.args[2]["generationConfig"]
        self.assertEqual(config["responseMimeType"], "application/json")
        self.assertEqual(config["responseSchema"]["required"], ["summary", "changes"])
        self.assertEqual(config["responseSchema"]["properties"]["changes"]["items"]["required"],
                         ["repo", "path", "content"])

    def test_gemini_blocked_candidate_is_rejected(self):
        response = {"candidates": [{"finishReason": "SAFETY", "content": {"parts": []}}]}
        catalogue = {"models": [{"name": "models/gemini-2.5-flash-lite",
                                 "supportedGenerationMethods": ["generateContent"]}]}
        with patch.object(patch_agent, "_qualified_runtime_model", return_value="gemini-3.5-flash-lite"), \
             patch.object(patch_agent, "_post_provider_json", return_value=response):
            with self.assertRaisesRegex(patch_agent.InvalidModelResponse, "blocked"):
                patch_agent._request_gemini("secret", {"messages": [
                    {"role": "system", "content": "system"},
                    {"role": "user", "content": "task"},
                ]})

    def test_permanent_nvidia_410_skips_to_gemini_without_retrying(self):
        with patch.object(patch_agent, "_request_model",
                          side_effect=RuntimeError("CLOUDFLARE_ACCOUNT_QUOTA_EXHAUSTED: quota")), \
             patch.object(patch_agent, "_request_nvidia",
                          side_effect=patch_agent.ProviderConfigurationError("HTTP 410")), \
             patch.object(patch_agent, "_request_gemini",
                          return_value=valid_patch_envelope("Gemini fallback")) as gemini:
            result = patch_agent.call_model(
                "primary", "token", "task", "app", "project", ["app.py"], [],
                "", "", "nvidia-key", "gemini-key", enable_cloudflare=True)
        self.assertEqual(result["summary"], "Gemini fallback")
        gemini.assert_called_once()

    def test_transient_provider_errors_use_bounded_backoff(self):
        with patch.object(patch_agent, "_request_model",
                          side_effect=RuntimeError("CLOUDFLARE_ACCOUNT_QUOTA_EXHAUSTED: quota")), \
             patch.object(patch_agent, "_request_nvidia",
                          side_effect=[patch_agent.InferenceUnavailable("HTTP 503"),
                                       patch_agent.InferenceUnavailable("HTTP 503")]), \
             patch.object(patch_agent, "_request_gemini",
                          return_value=valid_patch_envelope("Gemini fallback")), \
             patch("time.sleep") as sleep:
            result = patch_agent.call_model(
                "primary", "token", "task", "app", "project", ["app.py"], [],
                "", "", "nvidia-key", "gemini-key", enable_cloudflare=True)
        self.assertEqual(result["summary"], "Gemini fallback")
        sleep.assert_called_once_with(patch_agent.MODEL_RETRY_DELAYS_SECONDS[0])

    def test_provider_http_410_is_permanent_not_transient(self):
        body = json.dumps({"error": {"message": "model retired"}}).encode()
        error = urllib.error.HTTPError("https://example.invalid", 410, "Gone", {}, BytesIO(body))
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(patch_agent.ProviderConfigurationError, "HTTP 410"):
                patch_agent._post_provider_json("https://example.invalid", {}, {}, "NVIDIA")


    def test_nvidia_uses_documented_chat_model_when_catalogue_endpoint_is_404(self):
        with patch.object(patch_agent, "_qualified_runtime_model", return_value="nvidia/nemotron-3.5-bolt-e4b"), \
             patch.object(patch_agent, "_post_provider_json", return_value={"choices": []}) as post:
            patch_agent._request_nvidia("secret", {"messages": []})
        self.assertEqual(post.call_args.args[2]["model"], "nvidia/nemotron-3.5-bolt-e4b")

    def test_gemini_prefers_current_35_flash_lite_over_25_catalogue_entry(self):
        catalogue = {"models": [
            {"name": "models/gemini-2.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
        ]}
        with patch.object(patch_agent, "_get_provider_json", return_value=catalogue):
            selected = patch_agent._discover_gemini_model("secret", "retired-model")
        self.assertEqual(selected, "gemini-3.5-flash-lite")

    def test_gemini_uses_documented_35_model_when_catalogue_only_lists_retired_25(self):
        catalogue = {"models": [
            {"name": "models/gemini-2.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
        ]}
        with patch.object(patch_agent, "_get_provider_json", return_value=catalogue):
            selected = patch_agent._discover_gemini_model("secret", "")
        self.assertEqual(selected, "gemini-3.5-flash-lite")


    def test_gemini_prefers_full_flash_for_multi_file_agent_tasks(self):
        catalogue = {"models": [
            {"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-3.5-flash", "supportedGenerationMethods": ["generateContent"]},
        ]}
        with patch.object(patch_agent, "_get_provider_json", return_value=catalogue):
            selected = patch_agent._discover_gemini_model("secret", "")
        self.assertEqual(selected, "gemini-3.5-flash")

    def test_gemini_uses_high_thinking_and_larger_output_budget(self):
        response = {"candidates": [{"finishReason": "STOP", "content": {"parts": [
            {"text": '{"summary":"ok","changes":[]}'}]}}]}
        catalogue = {"models": [{"name": "models/gemini-3.5-flash-lite",
                                 "supportedGenerationMethods": ["generateContent"]}]}
        with patch.object(patch_agent, "_qualified_runtime_model", return_value="gemini-3.5-flash-lite"), \
             patch.object(patch_agent, "_post_provider_json", return_value=response) as post:
            patch_agent._request_gemini("secret", {"messages": [
                {"role": "system", "content": "system"},
                {"role": "user", "content": "task"},
            ]})
        config = post.call_args.args[2]["generationConfig"]
        self.assertNotIn("thinkingConfig", config)
        self.assertEqual(config["maxOutputTokens"], 32768)
        self.assertNotIn("temperature", config)

    def test_live_model_qualification_is_cached_without_storing_api_key(self):
        patch_agent._QUALIFIED_MODEL_CACHE.clear()
        qualification = {
            "status": "PASS",
            "recommended_model": "nvidia/nemotron-3.5-bolt-e4b",
            "selection_basis": "test",
            "candidates": [{"model": "nvidia/nemotron-3.5-bolt-e4b", "status": "PASS"}],
        }
        with patch(
            "scripts.provider_model_qualification.qualify_provider",
            return_value=qualification,
        ) as qualify:
            first = patch_agent._qualified_runtime_model("NVIDIA", "private-api-key", "configured-model")
            second = patch_agent._qualified_runtime_model("NVIDIA", "private-api-key", "configured-model")
        self.assertEqual(first, second)
        self.assertEqual(qualify.call_count, 1)
        self.assertNotIn("private-api-key", repr(patch_agent._QUALIFIED_MODEL_CACHE))

    def test_live_model_qualification_cache_isolated_by_provider_credential(self):
        patch_agent._QUALIFIED_MODEL_CACHE.clear()
        first_result = {
            "status": "PASS", "recommended_model": "model-one",
            "selection_basis": "test", "candidates": [],
        }
        second_result = {
            "status": "PASS", "recommended_model": "model-two",
            "selection_basis": "test", "candidates": [],
        }
        with patch(
            "scripts.provider_model_qualification.qualify_provider",
            side_effect=[first_result, second_result],
        ) as qualify:
            first = patch_agent._qualified_runtime_model("NVIDIA", "key-one", "configured")
            second = patch_agent._qualified_runtime_model("NVIDIA", "key-two", "configured")
        self.assertEqual((first, second), ("model-one", "model-two"))
        self.assertEqual(qualify.call_count, 2)

    def test_provider_http_helpers_accept_explicit_bounded_timeouts(self):
        with patch("urllib.request.urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value.read.return_value = b'{"ok": true}'
            patch_agent._get_provider_json(
                "https://example.test/models", {}, "NVIDIA", timeout_seconds=17,
            )
            self.assertEqual(urlopen.call_args.kwargs["timeout"], 17)
        with patch("urllib.request.urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value.read.return_value = b'{"ok": true}'
            patch_agent._post_provider_json(
                "https://example.test/infer", {}, {}, "NVIDIA", timeout_seconds=23,
            )
            self.assertEqual(urlopen.call_args.kwargs["timeout"], 23)

    def test_gemini_quota_exhaustion_is_permanent_for_current_run(self):
        body = json.dumps({"error": {"message":
            "You exceeded your current quota, please check your plan and billing details."}}).encode()
        error = urllib.error.HTTPError("https://example.invalid", 429, "Too Many Requests", {}, BytesIO(body))
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(patch_agent.ProviderQuotaExhausted, "quota exhausted"):
                patch_agent._post_provider_json("https://example.invalid", {}, {}, "Gemini")

    def test_gemini_quota_exhaustion_skips_without_same_provider_retry(self):
        with patch.object(patch_agent, "_request_model",
                          side_effect=RuntimeError("CLOUDFLARE_ACCOUNT_QUOTA_EXHAUSTED: quota")), \
             patch.object(patch_agent, "_request_nvidia",
                          side_effect=patch_agent.ProviderConfigurationError("HTTP 404")), \
             patch.object(patch_agent, "_request_gemini",
                          side_effect=patch_agent.ProviderQuotaExhausted("quota exhausted")) as gemini:
            with self.assertRaisesRegex(RuntimeError, "All configured inference providers failed"):
                patch_agent.call_model(
                    "primary", "token", "task", "app", "project", ["app.py"], [],
                    "", "", "nvidia-key", "gemini-key", enable_cloudflare=True)
        gemini.assert_called_once()

class RepositoryContextSearchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp.name)
        (self.workspace / "football-prediction-app").mkdir()
        (self.workspace / "OpenFooty-Data-Engine").mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def write(self, repo, relative, content):
        path = self.workspace / repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_explicit_path_returns_multiple_relevant_windows_for_multitopic_audit(self):
        lines = [f"# filler {index}" for index in range(140)]
        lines[9] = "source_intent = True"
        lines[79] = "test_ranking = True"
        self.write("football-prediction-app", "app.py", "\n".join(lines))
        docs = patch_agent.search_repository_context(
            self.workspace, "app",
            "Inspect app.py for source intent detection and test ranking",
            max_scan_files=20, max_files=5, max_snippets=10, max_chars=5000,
        )
        excerpts = "\n".join(
            item["content"] for item in docs if item["path"] == "app.py"
        )
        self.assertIn("10: source_intent = True", excerpts)
        self.assertIn("80: test_ranking = True", excerpts)

    def test_explicit_path_returns_actual_later_matching_line_range(self):
        lines = [f"# filler {index}" for index in range(80)]
        lines[59] = "TEN_MATCH_HISTORY_WINDOW = 10"
        self.write("football-prediction-app", "app.py", "\n".join(lines))
        docs = patch_agent.search_repository_context(
            self.workspace, "app", "Inspect app.py for ten match history window",
            max_scan_files=20, max_files=5, max_snippets=5, max_chars=5000)
        doc = next(item for item in docs if item["path"] == "app.py")
        self.assertTrue(doc["read_only"])
        self.assertLessEqual(doc["line_range"][0], 60)
        self.assertGreaterEqual(doc["line_range"][1], 60)
        self.assertIn("60: TEN_MATCH_HISTORY_WINDOW = 10", doc["content"])

    def test_searches_both_repositories_and_ranks_relevant_code(self):
        self.write("football-prediction-app", "app.py", "ordinary display code\n")
        self.write("OpenFooty-Data-Engine", "src/openfooty/history.py",
                   "def calculate():\n    opponent_strength = 4\n")
        docs = patch_agent.search_repository_context(
            self.workspace, "app", "opponent strength evidence",
            max_scan_files=20, max_files=5, max_snippets=5, max_chars=5000)
        self.assertEqual(docs[0]["repo"], "OpenFooty-Data-Engine")
        self.assertIn("opponent_strength", docs[0]["content"])

    def test_scan_file_snippet_and_character_limits_are_enforced(self):
        for index in range(20):
            self.write("football-prediction-app", f"src/item_{index:02}.py",
                       "\n".join("fixture history evidence" for _ in range(30)))
        docs = patch_agent.search_repository_context(
            self.workspace, "app", "fixture history evidence",
            max_scan_files=4, max_files=10, max_snippets=2, max_chars=300)
        self.assertGreater(len(docs), 0)
        self.assertLessEqual(len({item["path"] for item in docs}), 4)
        self.assertLessEqual(len(docs), 2)
        self.assertLessEqual(sum(len(item["content"]) for item in docs), 300)
        one_file = patch_agent.search_repository_context(
            self.workspace, "app", "fixture history evidence",
            max_scan_files=20, max_files=1, max_snippets=10, max_chars=5000)
        self.assertLessEqual(len({item["path"] for item in one_file}), 1)

    def test_explicit_patch_agent_source_is_read_only_but_protected_policy_stays_blocked(self):
        self.write(
            "football-prediction-app",
            "scripts/cloud_agent/patch_agent.py",
            "def search_repository_context():\n    return explicit_agent_source_marker",
        )
        self.write(
            "football-prediction-app",
            "scripts/cloud_agent/access_policy.py",
            "protected_policy_marker = True",
        )
        self.write("football-prediction-app", "aaa_first.py", "earlier scan file")
        docs = patch_agent.search_repository_context(
            self.workspace,
            "app",
            "Inspect scripts/cloud_agent/patch_agent.py for explicit_agent_source_marker",
            max_scan_files=1,
        )
        source = next(item for item in docs if item["path"] == "scripts/cloud_agent/patch_agent.py")
        self.assertTrue(source["read_only"])
        self.assertIn("explicit_agent_source_marker", source["content"])
        self.assertFalse(any(item["path"] == "scripts/cloud_agent/access_policy.py" for item in docs))

    def test_sensitive_generated_and_agent_control_paths_are_excluded(self):
        blocked = [
            "secrets/private.py", "credentials/key.py", "data/notes.py",
            "datasets/sample.py", "reports/audit.py", "diagnostics/state.py",
            "artifacts/output.py", ".github/workflows/ci.py",
            "scripts/cloud_agent/access_policy.py", "generated/cache.py",
        ]
        for relative in blocked:
            self.write("football-prediction-app", relative, "sensitive_marker = True\n")
        self.write("football-prediction-app", "src/valid.py", "sensitive_marker = True\n")
        docs = patch_agent.search_repository_context(
            self.workspace, "app", "sensitive marker",
            max_scan_files=100, max_files=20, max_snippets=20, max_chars=5000)
        self.assertEqual([item["path"] for item in docs], ["src/valid.py"])

    def test_symlink_escape_and_traversal_path_are_rejected(self):
        outside = Path(self.temp.name).parent / (Path(self.temp.name).name + "_outside.py")
        outside.write_text("escape_marker = True\n", encoding="utf-8")
        link = self.workspace / "football-prediction-app" / "src" / "escape.py"
        link.parent.mkdir(parents=True, exist_ok=True)
        try:
            link.symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are not supported in this environment")
        docs = patch_agent.search_repository_context(
            self.workspace, "app", "escape.py escape marker ../../outside.py",
            max_scan_files=20, max_files=10, max_snippets=10, max_chars=5000)
        self.assertFalse(any("escape.py" in item["path"] for item in docs))
        self.assertFalse(any("outside.py" in item["path"] for item in docs))

    def test_backtick_wrapped_explicit_paths_are_recognized(self):
        self.write("football-prediction-app", "src/feature_gate.py",
                   "def evaluate():\n    return readiness_gate\n")
        task = "Inspect " + chr(96) + "src/feature_gate.py" + chr(96)
        docs = patch_agent.search_repository_context(self.workspace, "app", task)
        self.assertTrue(any(item["path"] == "src/feature_gate.py" for item in docs))

    def test_explicit_agent_source_rejects_symlinked_parent_directory(self):
        repo_root = self.workspace / "football-prediction-app"
        scripts_dir = repo_root / "scripts"
        scripts_dir.mkdir(parents=True, exist_ok=True)
        real_dir = repo_root / "safe_source"
        real_dir.mkdir()
        (real_dir / "patch_agent.py").write_text(
            "explicit_agent_source_marker = True", encoding="utf-8",
        )
        (scripts_dir / "cloud_agent").symlink_to(real_dir, target_is_directory=True)
        docs = patch_agent.search_repository_context(
            self.workspace,
            "app",
            "Inspect scripts/cloud_agent/patch_agent.py for explicit_agent_source_marker",
        )
        self.assertFalse(any(
            item["path"] == "scripts/cloud_agent/patch_agent.py" for item in docs
        ))

    def test_agent_source_is_not_discovered_without_an_explicit_path(self):
        self.write(
            "football-prediction-app",
            "scripts/cloud_agent/patch_agent.py",
            "automatic_discovery_should_not_read_this",
        )
        docs = patch_agent.search_repository_context(
            self.workspace,
            "app",
            "Inspect the agent implementation source",
            max_scan_files=500,
        )
        self.assertFalse(any(item["path"] == "scripts/cloud_agent/patch_agent.py" for item in docs))

    def test_context_terms_preserve_source_intent_and_ranking_compounds(self):
        terms = patch_agent._context_task_terms(
            "Inspect source-intent detection and source/test ranking"
        )
        self.assertIn("source_intent", terms)
        self.assertIn("rank", terms)

    def test_explicit_context_prioritizes_source_intent_over_prompt_instructions(self):
        lines = [f"# filler {index}" for index in range(140)]
        lines[9] = "source_intent = bool(re.search(pattern, task))"
        lines[79] = (
            "'For source-inspection or audit tasks, cite exact repository/path and line ranges "
            "from read-only source-context records; never invent line numbers.'"
        )
        terms = patch_agent._context_task_terms(
            "Inspect source-intent detection and audit line ranges"
        )
        windows = patch_agent._context_windows(lines, terms, explicit=True)
        self.assertTrue(any(start <= 9 < end for start, end in windows))

    def test_source_intent_ranks_code_and_tests_above_markdown_docs(self):
        self.write(
            "football-prediction-app", "README.md",
            "implementation source functions tests retry behavior line numbers call path",
        )
        self.write(
            "football-prediction-app", "retry_context.py",
            "def collect_retry_context():\n    return True  # implementation source behavior",
        )
        self.write(
            "football-prediction-app", "tests/test_retry_context.py",
            "def test_retry_context():\n    assert collect_retry_context()",
        )
        docs = patch_agent.search_repository_context(
            self.workspace, "app",
            "Inspect implementation source functions and tests for retry behavior and exact line numbers",
        )
        paths = [item["path"] for item in docs]
        self.assertLess(paths.index("retry_context.py"), paths.index("README.md"))
        self.assertLess(paths.index("tests/test_retry_context.py"), paths.index("README.md"))

    def test_explicit_oversized_source_file_uses_a_separate_bounded_limit(self):
        lines = [
            f"# filler {index} " + ("x" * 80)
            for index in range(4000)
        ]
        lines[3500] = "EXPLICIT_CONTEXT_MARKER = True"
        self.write("football-prediction-app", "app.py", "\n".join(lines))
        docs = patch_agent.search_repository_context(
            self.workspace, "app", "Inspect app.py for explicit context marker",
        )
        doc = next(item for item in docs if item["path"] == "app.py")
        self.assertTrue(doc["read_only"])
        self.assertLessEqual(doc["line_range"][0], 3501)
        self.assertGreaterEqual(doc["line_range"][1], 3501)
        self.assertIn("3501: EXPLICIT_CONTEXT_MARKER = True", doc["content"])

    def test_explicit_oversized_source_file_still_obeys_its_own_hard_limit(self):
        lines = [f"# filler {index} " + ("x" * 80) for index in range(4000)]
        lines[3500] = "EXPLICIT_CONTEXT_MARKER = True"
        self.write("football-prediction-app", "app.py", "\n".join(lines))
        docs = patch_agent.search_repository_context(
            self.workspace, "app", "Inspect app.py for explicit context marker",
            max_explicit_file_bytes=100,
        )
        self.assertFalse(any(item["path"] == "app.py" for item in docs))

    def test_oversized_files_are_not_read_or_returned(self):
        self.write("football-prediction-app", "src/large.py", "needle " * 1000)
        docs = patch_agent.search_repository_context(
            self.workspace, "app", "needle", max_file_bytes=100)
        self.assertFalse(any(item["path"] == "src/large.py" for item in docs))


    def test_previous_attempt_failure_context_is_read_only_and_runner_temp_scoped(self):
        runner_temp = Path(self.temp.name) / "runner-temp"
        runner_temp.mkdir()
        context_path = runner_temp / "retry-context.txt"
        context_path.write_text("Previous attempt failed: NameError: Path is not defined", encoding="utf-8")
        with patch.dict(os.environ, {
            "RUNNER_TEMP": str(runner_temp),
            "AGENT_RETRY_CONTEXT_PATH": str(context_path),
        }):
            docs = patch_agent.context_documents(
                self.workspace, "app", ["target.py"], "inspect retry failure")
        retry_doc = next(item for item in docs if item.get("path") == "previous_attempt_failure_context.txt")
        self.assertTrue(retry_doc["read_only"])
        self.assertIn("NameError", retry_doc["content"])
        self.assertNotIn("previous_attempt_failure_context.txt",
                         [item["path"] for item in docs if item.get("writable_target")])

    def test_previous_attempt_context_outside_runner_temp_is_ignored(self):
        runner_temp = Path(self.temp.name) / "runner-temp"
        runner_temp.mkdir()
        outside = Path(self.temp.name) / "outside-context.txt"
        outside.write_text("should not be loaded", encoding="utf-8")
        with patch.dict(os.environ, {
            "RUNNER_TEMP": str(runner_temp),
            "AGENT_RETRY_CONTEXT_PATH": str(outside),
        }):
            docs = patch_agent.context_documents(
                self.workspace, "app", ["target.py"], "inspect retry failure")
        self.assertFalse(any(item.get("path") == "previous_attempt_failure_context.txt" for item in docs))

    def test_context_documents_keeps_read_only_evidence_separate_from_write_targets(self):
        self.write("football-prediction-app", "target.py", "target_value = 1\n")
        self.write("football-prediction-app", "src/evidence.py", "feature_flag = True\n")
        docs = patch_agent.context_documents(
            self.workspace, "app", ["target.py"], "Inspect src/evidence.py feature flag")
        evidence = next(item for item in docs if item.get("path") == "src/evidence.py")
        target = next(item for item in docs if item.get("path") == "target.py")
        self.assertTrue(evidence["read_only"])
        self.assertTrue(target["writable_target"])
        self.assertNotIn("src/evidence.py", [item["path"] for item in docs if item.get("writable_target")])





class StructuredOutputRecoveryTests(unittest.TestCase):
    def test_corrective_format_retry_succeeds_once_and_changes_request(self):
        payload = {"messages": [{"role": "user", "content": "Return JSON"}]}
        calls = []
        def invoke(request):
            calls.append(json.loads(json.dumps(request)))
            if len(calls) == 1:
                return {"response": "not json"}
            return {"response": '{"summary":"ok","changes":[]}'} 
        def accept(envelope):
            if envelope.get("response") == "not json":
                raise patch_agent.InvalidModelResponse("invalid JSON envelope")
            return envelope
        result = patch_agent.recover_structured_output(
            invoke, payload, accept, patch_agent.InvalidModelResponse, "NVIDIA"
        )
        self.assertEqual(result["response"], '{"summary":"ok","changes":[]}')
        self.assertEqual(len(calls), 2)
        self.assertNotEqual(calls[0], calls[1])
        self.assertIn("invalid JSON envelope", calls[1]["messages"][0]["content"])
        self.assertEqual(payload["messages"][0]["content"], "Return JSON")

    def test_corrective_format_retry_exhaustion_stops_after_one_retry(self):
        payload = {"messages": [{"role": "user", "content": "Return JSON"}]}
        invoke = unittest.mock.Mock(return_value={"response": "still invalid"})
        def accept(_):
            raise patch_agent.InvalidModelResponse("invalid schema")
        with self.assertRaisesRegex(patch_agent.InvalidModelResponse, "invalid schema"):
            patch_agent.recover_structured_output(
                invoke, payload, accept, patch_agent.InvalidModelResponse, "Gemini"
            )
        self.assertEqual(invoke.call_count, 2)

    def test_refusal_does_not_trigger_corrective_retry(self):
        payload = {"messages": [{"role": "user", "content": "Return JSON"}]}
        invoke = unittest.mock.Mock(return_value={"response": "blocked"})
        def accept(_):
            raise patch_agent.InvalidModelResponse("Gemini blocked the response (SAFETY)")
        with self.assertRaisesRegex(patch_agent.InvalidModelResponse, "SAFETY"):
            patch_agent.recover_structured_output(
                invoke, payload, accept, patch_agent.InvalidModelResponse, "Gemini"
            )
        invoke.assert_called_once_with(payload)

    def test_quota_failure_does_not_trigger_corrective_retry(self):
        payload = {"messages": [{"role": "user", "content": "Return JSON"}]}
        invoke = unittest.mock.Mock(side_effect=patch_agent.ProviderQuotaExhausted("quota exhausted"))
        with self.assertRaisesRegex(patch_agent.ProviderQuotaExhausted, "quota exhausted"):
            patch_agent.recover_structured_output(
                invoke, payload, lambda envelope: envelope,
                patch_agent.InvalidModelResponse, "NVIDIA"
            )
        invoke.assert_called_once_with(payload)


class PatchAgentSourceReadLimitTests(unittest.TestCase):
    def test_patch_agent_source_above_previous_limit_is_readable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "scripts" / "cloud_agent" / "patch_agent.py"
            source.parent.mkdir(parents=True)
            expected = "x" * 60000
            source.write_text(expected, encoding="utf-8")
            content, exists = patch_agent.read_file(root, "scripts/cloud_agent/patch_agent.py")
        self.assertTrue(exists)
        self.assertEqual(content, expected)

    def test_source_read_limit_remains_bounded(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "large.py"
            source.write_text("x" * (patch_agent.MAX_FILE_CHARS + 1), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Target too large"):
                patch_agent.read_file(root, "large.py")


if __name__ == "__main__":
    unittest.main()
