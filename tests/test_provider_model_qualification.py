import json
from unittest import TestCase
from unittest.mock import patch

from scripts import provider_model_qualification as qualification


class ProviderModelQualificationTests(TestCase):
    def test_candidate_list_ignores_configured_model_missing_from_catalogue(self):
        values = ["meta/llama-3.1-8b-instruct", "nvidia/nemotron-3.5-bolt-e4b",
                  "meta/llama-3.1-70b-instruct", "extra/model"]
        selected = qualification._unique_limited(values, "stale/custom-model")
        self.assertEqual(selected, values[:qualification.MAX_CANDIDATES])
        self.assertNotIn("stale/custom-model", selected)

    def test_candidate_list_prioritizes_configured_model_only_when_catalogued(self):
        values = ["meta/llama-3.1-8b-instruct", "nvidia/nemotron-3.5-bolt-e4b",
                  "meta/llama-3.1-70b-instruct", "extra/model"]
        selected = qualification._unique_limited(values, values[2])
        self.assertEqual(selected[0], values[2])
        self.assertEqual(len(selected), min(len(values), qualification.MAX_CANDIDATES))

    def test_nvidia_discovery_filters_non_chat_catalogue_entries(self):
        with patch.object(qualification.patch_agent, "_get_provider_json", return_value={
            "data": [
                {"id": "nvidia/nemotron-3.5-bolt-e4b"},
                {"id": "text-embedding-3-large"},
                {"id": "meta/llama-3.1-8b-instruct"},
            ]
        }):
            selected = qualification.discover_candidates("NVIDIA", "secret")
        self.assertEqual(selected[0], "nvidia/nemotron-3.5-bolt-e4b")
        self.assertNotIn("text-embedding-3-large", selected)

    def test_gemini_discovery_requires_generate_content_capability(self):
        with patch.object(qualification.patch_agent, "_get_provider_json", return_value={
            "models": [
                {"name": "models/gemini-3.5-flash", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/text-embedding-004", "supportedGenerationMethods": ["embedContent"]},
            ]
        }):
            selected = qualification.discover_candidates("Gemini", "secret")
        self.assertEqual(selected, ["gemini-3.5-flash"])

    def test_qualification_selects_first_preferred_passing_model_not_fastest(self):
        with (
            patch.object(qualification, "discover_candidates", return_value=["m1", "m2", "m3"]),
            patch.object(qualification, "infer_candidate", side_effect=[
                {"model": "m1", "status": "PASS", "latency_ms": 300},
                RuntimeError("model unavailable"),
                {"model": "m3", "status": "PASS", "latency_ms": 120},
            ]) as infer,
        ):
            result = qualification.qualify_provider("NVIDIA", "secret")
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["recommended_model"], "m1")
        self.assertEqual(
            result["selection_basis"],
            "first preferred candidate passing exact patch-schema qualification",
        )
        self.assertEqual([x["status"] for x in result["candidates"]], ["PASS"])
        self.assertEqual(infer.call_count, 1)

    def test_quota_exhaustion_stops_candidate_probing_immediately(self):
        with (
            patch.object(qualification, "discover_candidates", return_value=["m1", "m2", "m3"]),
            patch.object(
                qualification, "infer_candidate",
                side_effect=qualification.patch_agent.ProviderQuotaExhausted("NVIDIA account quota exhausted"),
            ) as infer,
        ):
            result = qualification.qualify_provider("NVIDIA", "secret")
        self.assertEqual(result["status"], "QUOTA_EXHAUSTED")
        self.assertEqual(infer.call_count, 1)

    def test_model_discovery_uses_bounded_timeout(self):
        with patch.object(qualification.patch_agent, "_get_provider_json", return_value={
            "data": [{"id": "meta/llama-3.3-70b-instruct"}],
        }) as get_json:
            qualification.discover_candidates(
                "NVIDIA", "secret", timeout_seconds=19,
            )
        self.assertEqual(get_json.call_args.kwargs["timeout_seconds"], 19)

    def test_candidate_probe_uses_bounded_timeout(self):
        with (
            patch.object(qualification, "discover_candidates", return_value=["m1"]),
            patch.object(
                qualification, "infer_candidate",
                return_value={"model": "m1", "status": "PASS", "latency_ms": 10},
            ) as infer,
        ):
            result = qualification.qualify_provider("NVIDIA", "secret")
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(
            infer.call_args.kwargs["timeout_seconds"],
            qualification.QUALIFICATION_TIMEOUT_SECONDS,
        )

    def test_nvidia_quota_http_error_is_not_classified_as_transient_timeout(self):
        import urllib.error
        import io
        from scripts.cloud_agent.patch_agent import ProviderQuotaExhausted, _provider_http_error
        error = urllib.error.HTTPError(
            "https://integrate.api.nvidia.com/v1/chat/completions",
            429, "Too Many Requests", {}, io.BytesIO(b""),
        )
        with self.assertRaisesRegex(ProviderQuotaExhausted, "NVIDIA account quota exhausted"):
            _provider_http_error(
                "NVIDIA", error,
                {"error": {"message": "Your account quota exceeded; insufficient_quota"}},
            )

    def test_nvidia_transient_rate_limit_without_quota_detail_remains_retryable(self):
        import urllib.error
        import io
        from scripts.cloud_agent.patch_agent import InferenceUnavailable, _provider_http_error
        error = urllib.error.HTTPError(
            "https://integrate.api.nvidia.com/v1/chat/completions",
            429, "Too Many Requests", {}, io.BytesIO(b""),
        )
        with self.assertRaisesRegex(InferenceUnavailable, "temporarily unavailable"):
            _provider_http_error("NVIDIA", error, {"error": {"message": "Too many requests"}})

    def test_exact_benchmark_output_is_required(self):
        with (
            patch.object(qualification.patch_agent, "_post_provider_json", return_value={
                "choices": [{"message": {"content": json.dumps(qualification.EXPECTED_PATCH_RESPONSE)}}]
            }),
        ):
            result = qualification.infer_candidate("NVIDIA", "secret", "candidate")
        self.assertEqual(result["status"], "PASS")
