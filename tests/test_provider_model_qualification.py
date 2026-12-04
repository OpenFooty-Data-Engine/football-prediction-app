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
            ]),
        ):
            result = qualification.qualify_provider("NVIDIA", "secret")
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["recommended_model"], "m1")
        self.assertEqual(
            result["selection_basis"],
            "preferred capability order among exact patch-schema passes; latency is diagnostic",
        )
        self.assertEqual([x["status"] for x in result["candidates"]], ["PASS", "FAIL", "PASS"])


    def test_prompt_matches_expected_repository_and_payload(self):
        self.assertEqual(
            qualification.EXPECTED_PATCH_RESPONSE["changes"][0]["repo"],
            qualification.patch_agent.REPO_NAMES["app"],
        )
        self.assertIn(qualification.patch_agent.REPO_NAMES["app"], qualification.PROMPT)
        self.assertIn('content="qualification-probe"', qualification.PROMPT)

    def test_nvidia_discovery_filters_non_chat_task_families(self):
        with patch.object(qualification.patch_agent, "_get_provider_json", return_value={
            "data": [
                {"id": "meta/llama-3.1-70b-instruct"},
                {"id": "nvidia/nemotron-3.5-vision"},
                {"id": "nvidia/gliner-2"},
                {"id": "nvidia/audio-transcription"},
                {"id": "nvidia/pii-classifier"},
                {"id": "text-embedding-3-large"},
            ]
        }):
            selected = qualification.discover_candidates("NVIDIA", "secret")
        self.assertIn("meta/llama-3.1-70b-instruct", selected)
        self.assertFalse(any(
            term in model.lower()
            for model in selected
            for term in ("vision", "gliner", "audio", "pii", "embedding")
        ))

    def test_exact_benchmark_output_is_required(self):
        with (
            patch.object(qualification.patch_agent, "_post_provider_json", return_value={
                "choices": [{"message": {"content": json.dumps(qualification.EXPECTED_PATCH_RESPONSE)}}]
            }),
        ):
            result = qualification.infer_candidate("NVIDIA", "secret", "candidate")
        self.assertEqual(result["status"], "PASS")
