import hashlib
import io
import json
import unittest
import zipfile
from pathlib import Path

from tests.test_openfooty_v2_compatibility import payload as v2_data_payload

from openfooty_client import (
    OpenFootyTriggerClient,
    OpenFootyTriggerError,
    catalogue_status_message,
)


def selection_catalogue_payload():
    return json.loads(
        (Path(__file__).parent.parent / "contracts" / "examples" /
         "fixture-selection-catalogue.v2.example.json").read_text(encoding="utf-8")
    )


def feature_bundle_payload(data_response, request_id):
    fixture = data_response.get("fixture")
    identity = None
    bundle_status = "BLOCKED_RESPONSE"
    if data_response.get("response_status") == "DATA_AVAILABLE" and isinstance(fixture, dict):
        canonical = fixture.get("canonical_identity") or {}
        kickoff = fixture.get("kickoff") or {}
        source = fixture.get("source_identity") or {}
        identity = {
            "fixture_id": canonical.get("fixture_id"),
            "competition_id": fixture.get("competition_id"),
            "season_id": fixture.get("season_id"),
            "home_team_id": canonical.get("home_team_id"),
            "away_team_id": canonical.get("away_team_id"),
            "kickoff_at_utc": kickoff.get("kickoff_at_utc"),
            "source_id": source.get("source_id"),
            "source_fixture_id": source.get("source_fixture_id"),
        }
        bundle_status = "BUNDLE_AVAILABLE"
    empty = {
        "status": "NOT_SUPPLIED",
        "binding_status": "NOT_CHECKED",
        "contract_version": None,
        "feature_eligible": False,
        "binding": None,
        "payload": None,
        "payload_sha256": None,
        "validation_errors": [],
    }
    payload = {
        "schema_version": "openfooty-prediction-feature-bundle-v1",
        "request_correlation_id": request_id,
        "generated_at_utc": data_response["generated_at_utc"],
        "response_status": data_response["response_status"],
        "bundle_status": bundle_status,
        "fixture_identity": identity,
        "cross_source_fixture_identity_registry": {
            "registry_version": "openfooty-cross-source-fixture-identity-v1",
            "generated_at_utc": "2026-12-02T00:00:00Z",
            "links": [],
        },
        "contracts": {
            name: dict(empty)
            for name in (
                "strength_of_schedule",
                "standings_reconstruction",
                "official_standings_comparison",
                "table_ranking",
            )
        },
    }
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")
    payload["bundle_sha256"] = hashlib.sha256(canonical).hexdigest()
    return payload



def model_component_evidence_payload(data_response):
    fixture = data_response["fixture"]
    canonical = fixture["canonical_identity"]
    kickoff = fixture["kickoff"]
    weights = {
        "recent_form": 20, "goals_scored": 10, "goals_conceded": 10,
        "home_away": 10, "strength_of_schedule": 15, "player_availability": 5,
        "playing_style": 6, "defensive_structure": 7, "attacking_approach": 7,
        "tactical_compatibility": 10,
    }
    return {
        "contract_version": "openfooty-model-component-evidence-v1",
        "weight_config_id": "openfooty-original-model-weights-v1",
        "generated_at_utc": data_response["generated_at_utc"],
        "scoring_enabled": False,
        "target_fixture": {
            "canonical_fixture_id": canonical["fixture_id"],
            "canonical_home_team_id": canonical["home_team_id"],
            "canonical_away_team_id": canonical["away_team_id"],
            "competition_id": fixture["competition_id"],
            "season_id": fixture["season_id"],
            "kickoff_at_utc": kickoff["kickoff_at_utc"],
        },
        "components": {
            name: {
                "weight_percent": weight, "status": "not_supplied",
                "score": None, "score_unit": None, "algorithm_version": None,
                "evidence_refs": [],
                "blockers": ["fixture_specific_feature_record_not_available"],
            }
            for name, weight in weights.items()
        },
        "blockers": [
            "fixture_specific_feature_record_not_available",
            "weighted_scoring_not_implemented",
            "prediction_and_training_use_disabled",
        ],
    }


def request():
    return {
        "request_id": "prediction-req-0001",
        "competition_id": "eng-pl",
        "season_id": "eng-pl:2026-27",
        "home_team": "Arsenal",
        "away_team": "Chelsea",
        "kickoff_date": "2026-12-01",
    }


class OpenFootyClientTests(unittest.TestCase):
    def test_request_validation_rejects_extra_fields(self):
        payload = request()
        payload["source"] = "sportsapipro"
        with self.assertRaises(OpenFootyTriggerError):
            OpenFootyTriggerClient.validate_request(payload)

    def test_request_validation_rejects_same_team(self):
        payload = request()
        payload["away_team"] = "Arsenal"
        with self.assertRaises(OpenFootyTriggerError):
            OpenFootyTriggerClient.validate_request(payload)

    def test_request_validation_accepts_exact_current_season_contract(self):
        self.assertEqual(OpenFootyTriggerClient.validate_request(request()), request())

    def test_dispatch_sends_only_the_dedicated_preflight_workflow(self):
        class Response:
            status_code = 204

        class Session:
            def __init__(self):
                self.headers = {}
                self.calls = []

            def request(self, method, url, **kwargs):
                self.calls.append((method, url, kwargs))
                return Response()

            def close(self):
                pass

        session = Session()
        client = OpenFootyTriggerClient("test-token", session=session)
        client._wait_for_response = lambda request_id: {"request_id": request_id}
        result = client.request_preflight(request())
        self.assertEqual(result["request_id"], request()["request_id"])
        method, url, kwargs = session.calls[0]
        self.assertEqual(method, "POST")
        self.assertIn("/repos/OpenFooty-Data-Engine/OpenFooty-Data-Engine/", url)
        self.assertTrue(url.endswith("/actions/workflows/prediction-fixture-request.yml/dispatches"))
        self.assertEqual(kwargs["json"]["ref"], "main")
        inputs = kwargs["json"]["inputs"]
        self.assertEqual(inputs["request_id"], request()["request_id"])
        self.assertEqual(json.loads(inputs["request_json"]), request())
        self.assertNotIn("test-token", json.dumps(kwargs))

    def test_artifact_reader_verifies_request_id(self):
        payload = {
            "request_id": request()["request_id"],
            "request_status": "BLOCKED_NOT_PREDICTION_READY",
            "data_returned": False,
            "provider_requests_attempted": 0,
        }
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as bundle:
            bundle.writestr("prediction_request_response.json", json.dumps(payload))

        class Response:
            def __init__(self, status_code=200, body=None, content=b""):
                self.status_code = status_code
                self._body = body or {}
                self.content = content

            def json(self):
                return self._body

        class Session:
            def __init__(self):
                self.headers = {}

            def request(self, method, url, **kwargs):
                if url.endswith("/artifacts"):
                    return Response(body={"artifacts": [{
                        "name": "prediction-request-123",
                        "expired": False,
                        "archive_download_url": "https://api.github.com/repos/example/repo/actions/artifacts/123/zip",
                    }]})
                if url.endswith("/actions/artifacts/123/zip"):
                    return Response(content=stream.getvalue())
                raise AssertionError(url)

            def close(self):
                pass

        client = OpenFootyTriggerClient("test-token", session=Session())
        result = client._download_response(
            {"id": 123, "html_url": "https://github.com/run", "conclusion": "success"},
            request()["request_id"],
        )
        self.assertEqual(result["request_status"], "BLOCKED_NOT_PREDICTION_READY")
        self.assertEqual(result["workflow_run"]["id"], 123)



    def test_data_response_artifact_validates_contract_and_correlation(self):
        request_id = request()["request_id"]
        preflight = {
            "request_id": request_id,
            "request_status": "BLOCKED_NOT_PREDICTION_READY",
            "data_returned": False,
            "prediction_ready": False,
            "provider_requests_attempted": 0,
        }
        data_payload = json.loads(
            (Path(__file__).parent.parent / "contracts" / "examples" /
             "prediction-data-response.v1.example.json").read_text(encoding="utf-8")
        )
        data_payload["request_id"] = request_id
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as bundle:
            bundle.writestr("prediction_request_response.json", json.dumps(preflight))
            bundle.writestr("prediction_data_response.json", json.dumps(data_payload))
            v2_payload = v2_data_payload()
            v2_payload["request_correlation_id"] = request_id
            bundle.writestr("prediction_data_response_v2.json", json.dumps(v2_payload))
            bundle.writestr(
                "prediction_feature_contract_bundle_v1.json",
                json.dumps(feature_bundle_payload(v2_payload, request_id)),
            )
            bundle.writestr(
                "model_component_evidence_v1.json",
                json.dumps(model_component_evidence_payload(v2_payload)),
            )

        class Response:
            def __init__(self, body=None, content=b""):
                self.status_code = 200
                self._body = body or {}
                self.content = content

            def json(self):
                return self._body

        class Session:
            def __init__(self):
                self.headers = {}

            def request(self, method, url, **kwargs):
                if url.endswith("/artifacts"):
                    return Response(body={"artifacts": [{
                        "name": "prediction-request-123",
                        "expired": False,
                        "archive_download_url": "https://api.github.com/repos/example/repo/actions/artifacts/123/zip",
                    }]})
                if url.endswith("/actions/artifacts/123/zip"):
                    return Response(content=stream.getvalue())
                raise AssertionError(url)

            def close(self):
                pass

        client = OpenFootyTriggerClient("test-token", session=Session())
        result = client._download_data_responses(
            {"id": 123, "html_url": "https://github.com/run", "conclusion": "success"},
            request_id,
        )
        self.assertEqual(result["data_response"]["contract_version"], "openfooty-prediction-data-v2")
        self.assertEqual(result["data_response"]["request_correlation_id"], request_id)
        self.assertEqual(result["data_response_v1"]["contract_version"], "openfooty-prediction-data-v1")
        self.assertEqual(result["data_response_v1"]["request_id"], request_id)
        self.assertEqual(result["feature_bundle"]["request_correlation_id"], request_id)
        self.assertEqual(
            result["model_component_evidence"]["contract_version"],
            "openfooty-model-component-evidence-v1",
        )
        self.assertFalse(result["model_component_evidence"]["scoring_enabled"])
        self.assertEqual(
            result["feature_bundle"]["bundle_status"], "BUNDLE_AVAILABLE"
        )
        self.assertEqual(set(result["feature_contracts"]), {
            "strength_of_schedule", "standings_reconstruction",
            "official_standings_comparison", "table_ranking",
        })
        self.assertFalse(result["preflight_response"]["prediction_ready"])
        self.assertEqual(result["workflow_run"]["id"], 123)

    def test_data_response_artifact_rejects_wrong_contract_version(self):
        request_id = request()["request_id"]
        preflight = {
            "request_id": request_id,
            "request_status": "BLOCKED_NOT_PREDICTION_READY",
            "data_returned": False,
            "prediction_ready": False,
            "provider_requests_attempted": 0,
        }
        data_payload_v1 = json.loads(
            (Path(__file__).parent.parent / "contracts" / "examples" /
             "prediction-data-response.v1.example.json").read_text(encoding="utf-8")
        )
        data_payload_v1["request_id"] = request_id
        invalid_v2_payload = {
            "contract_version": "openfooty-prediction-data-v2",
            "request_correlation_id": request_id,
            "generated_at_utc": "2026-11-28T08:00:00Z",
            "response_status": "ERROR",
            "fixture": None,
            "team_profiles": {"home": None, "away": None},
            "diagnostics": {
                "missing_fields": [], "invalid_observations": [],
                "conflicts": [], "warnings": []
            },
        }
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as bundle:
            bundle.writestr("prediction_request_response.json", json.dumps(preflight))
            bundle.writestr("prediction_data_response.json", json.dumps(data_payload_v1))
            bundle.writestr("prediction_data_response_v2.json", json.dumps(invalid_v2_payload))
            bundle.writestr(
                "prediction_feature_contract_bundle_v1.json",
                json.dumps(feature_bundle_payload(invalid_v2_payload, request_id)),
            )

        class Response:
            status_code = 200

            def __init__(self, body=None, content=b""):
                self._body = body or {}
                self.content = content

            def json(self):
                return self._body

        class Session:
            headers = {}

            def request(self, method, url, **kwargs):
                if url.endswith("/artifacts"):
                    return Response(body={"artifacts": [{
                        "name": "prediction-request-123", "expired": False,
                        "archive_download_url": "https://api.github.com/repos/example/repo/actions/artifacts/123/zip",
                    }]})
                if url.endswith("/actions/artifacts/123/zip"):
                    return Response(content=stream.getvalue())
                raise AssertionError(url)

            def close(self):
                pass

        client = OpenFootyTriggerClient("test-token", session=Session())
        with self.assertRaisesRegex(OpenFootyTriggerError, "contract validation"):
            client._download_data_responses(
                {"id": 123, "conclusion": "success"}, request_id
            )

    def test_catalogue_dispatch_uses_dedicated_read_only_workflow(self):
        class Response:
            status_code = 204

        class Session:
            def __init__(self):
                self.headers = {}
                self.calls = []

            def request(self, method, url, **kwargs):
                self.calls.append((method, url, kwargs))
                return Response()

            def close(self):
                pass

        session = Session()
        client = OpenFootyTriggerClient("test-token", session=session)
        client._wait_for_catalogue_response = lambda request_id: {"request_id": request_id}
        result = client.search_fixtures(
            request_id="catalogue-20261128-01",
            search_term="Arsenal",
            window_days=7,
        )
        self.assertEqual(result["request_id"], "catalogue-20261128-01")
        method, url, kwargs = session.calls[0]
        self.assertEqual(method, "POST")
        self.assertTrue(url.endswith("/actions/workflows/prediction-fixture-catalogue.yml/dispatches"))
        payload = json.loads(kwargs["json"]["inputs"]["request_json"])
        self.assertEqual(payload["search_term"], "Arsenal")
        self.assertEqual(payload["window_days"], 7)

    def test_catalogue_artifact_validates_v1_and_never_marks_rows_ready(self):
        request_id = "catalogue-20261128-01"
        payload = json.loads(
            (Path(__file__).parent.parent / "contracts" / "examples" /
             "fixture-catalogue-response.v1.example.json").read_text(encoding="utf-8")
        )
        payload["request_id"] = request_id
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as bundle:
            bundle.writestr("fixture_catalogue_response.json", json.dumps(payload))
            bundle.writestr("fixture_selection_catalogue_v2.json", json.dumps(selection_catalogue_payload()))

        class Response:
            status_code = 200

            def __init__(self, body=None, content=b""):
                self._body = body or {}
                self.content = content

            def json(self):
                return self._body

        class Session:
            headers = {}

            def request(self, method, url, **kwargs):
                if url.endswith("/artifacts"):
                    return Response(body={"artifacts": [{
                        "name": "prediction-catalogue-123",
                        "expired": False,
                        "archive_download_url": "https://api.github.com/repos/example/repo/actions/artifacts/123/zip",
                    }]})
                if url.endswith("/actions/artifacts/123/zip"):
                    return Response(content=stream.getvalue())
                raise AssertionError(url)

            def close(self):
                pass

        client = OpenFootyTriggerClient("test-token", session=Session())
        result = client._download_catalogue_response(
            {"id": 123, "html_url": "https://github.com/run", "conclusion": "success"},
            request_id,
        )
        fixture = result["catalogue_response"]["fixtures"][0]
        self.assertFalse(fixture["prediction_ready"])
        self.assertEqual(fixture["lifecycle_status"], "unknown")
        self.assertEqual(result["selection_catalogue_v2"]["response_status"], "NO_SELECTION_READY_FIXTURES")
        self.assertEqual(result["workflow_run"]["id"], 123)

    def test_catalogue_artifact_rejects_prediction_ready_claim(self):
        request_id = "catalogue-20261128-01"
        payload = json.loads(
            (Path(__file__).parent.parent / "contracts" / "examples" /
             "fixture-catalogue-response.v1.example.json").read_text(encoding="utf-8")
        )
        payload["request_id"] = request_id
        payload["fixtures"][0]["prediction_ready"] = True
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as bundle:
            bundle.writestr("fixture_catalogue_response.json", json.dumps(payload))
            bundle.writestr("fixture_selection_catalogue_v2.json", json.dumps(selection_catalogue_payload()))

        class Response:
            status_code = 200

            def __init__(self, body=None, content=b""):
                self._body = body or {}
                self.content = content

            def json(self):
                return self._body

        class Session:
            headers = {}

            def request(self, method, url, **kwargs):
                if url.endswith("/artifacts"):
                    return Response(body={"artifacts": [{
                        "name": "prediction-catalogue-123", "expired": False,
                        "archive_download_url": "https://api.github.com/repos/example/repo/actions/artifacts/123/zip",
                    }]})
                if url.endswith("/actions/artifacts/123/zip"):
                    return Response(content=stream.getvalue())
                raise AssertionError(url)

            def close(self):
                pass

        client = OpenFootyTriggerClient("test-token", session=Session())
        with self.assertRaisesRegex(OpenFootyTriggerError, "contract validation"):
            client._download_catalogue_response(
                {"id": 123, "conclusion": "success"}, request_id
            )



    def test_unmatched_sidecar_dispatch_uses_same_request_and_exact_window(self):
        class Response:
            status_code = 204

        class Session:
            def __init__(self):
                self.headers = {}
                self.calls = []

            def request(self, method, url, **kwargs):
                self.calls.append((method, url, kwargs))
                return Response()

            def close(self):
                pass

        session = Session()
        client = OpenFootyTriggerClient("test-token", session=session)
        captured = {}
        client._wait_for_unmatched_report = lambda **kwargs: captured.update(kwargs) or {"ok": True}
        window = {
            "start_date": "2026-12-01",
            "end_date": "2026-12-08",
            "window_days": 7,
        }
        result = client.search_unmatched_candidates(
            request_id="catalogue-20261201-001",
            search_term="Arsenal",
            window_days=7,
            calendar_window=window,
            cursor="offset:100",
            source_artifact_id="2",
        )
        self.assertTrue(result["ok"])
        method, url, kwargs = session.calls[0]
        self.assertEqual(method, "POST")
        self.assertTrue(url.endswith("/actions/workflows/unmatched-candidate-report.yml/dispatches"))
        inputs = kwargs["json"]["inputs"]
        request_payload = json.loads(inputs["request_json"])
        self.assertEqual(inputs["request_id"], "catalogue-20261201-001")
        self.assertEqual(request_payload["request_id"], inputs["request_id"])
        self.assertEqual(request_payload["source_calendar_window"], window)
        self.assertEqual(request_payload["cursor"], "offset:100")
        self.assertEqual(request_payload["retained_source_artifact_id"], "2")
        self.assertEqual(request_payload["search_term"], "Arsenal")
        self.assertTrue(inputs["dispatch_id"].startswith("unmatched-"))
        self.assertEqual(captured["calendar_window"], window)

    def test_unmatched_sidecar_download_checks_contract_and_artifact_digest(self):
        import hashlib

        request_id = "catalogue-20261201-001"
        window = {
            "start_date": "2026-12-01",
            "end_date": "2026-12-08",
            "window_days": 7,
        }
        scope = {"competition_ids": [], "season_ids": []}
        source_hash = hashlib.sha256(b"source").hexdigest()
        report = {
            "contract_version": "openfooty-unmatched-candidate-report-v1",
            "request_id": request_id,
            "generated_at_utc": "2026-12-01T00:00:00Z",
            "source_calendar_window": window,
            "scope": scope,
            "engine_report_ref": "https://github.com/OpenFooty-Data-Engine/OpenFooty-Data-Engine/actions/runs/1/artifacts/2",
            "engine_report_version": "openfooty-adapter-governance-v1",
            "retained_source_artifact": {
                "artifact_id": "2", "run_id": "1", "sha256": source_hash,
            },
            "summary": {
                "total_unmatched": 0,
                "counts_by_disposition": {},
                "counts_by_blocker": {},
            },
            "pagination": {
                "page_size": 100, "offset": 0, "returned_count": 0,
                "total_count": 0, "next_cursor": None, "complete": True,
            },
            "candidates": [],
        }
        report["payload_sha256"] = hashlib.sha256(
            json.dumps(report, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as bundle:
            bundle.writestr("unmatched_candidate_report.json", json.dumps(report))
        archive_bytes = stream.getvalue()
        digest = "sha256:" + hashlib.sha256(archive_bytes).hexdigest()

        class Response:
            status_code = 200

            def __init__(self, body=None, content=b""):
                self._body = body or {}
                self.content = content

            def json(self):
                return self._body

        class Session:
            headers = {}

            def request(self, method, url, **kwargs):
                if url.endswith("/artifacts"):
                    return Response(body={"artifacts": [{
                        "name": "openfooty-unmatched-candidates-123",
                        "expired": False,
                        "digest": digest,
                        "archive_download_url": "https://api.github.com/repos/example/repo/actions/artifacts/123/zip",
                    }]})
                if url.endswith("/actions/artifacts/123/zip"):
                    return Response(content=archive_bytes)
                raise AssertionError(url)

            def close(self):
                pass

        client = OpenFootyTriggerClient("test-token", session=Session())
        result = client._download_unmatched_report(
            {"id": 123, "html_url": "https://github.com/run", "conclusion": "success"},
            request_id=request_id,
            calendar_window=window,
            scope=scope,
            search_term="",
            request={"request_id": request_id, "retained_source_artifact_id": "2"},
        )
        self.assertTrue(result["validation"]["diagnostic_only"])
        self.assertEqual(result["report"]["request_id"], request_id)
        self.assertEqual(result["workflow_run"]["id"], 123)

if __name__ == "__main__":
    unittest.main()



def test_catalogue_status_message_distinguishes_unavailable_snapshot_from_empty_search():
    unavailable = {
        "response_status": "ERROR",
        "error": {
            "code": "NO_FRESH_CANONICAL_SNAPSHOT",
            "message": "Required canonical fixtures.csv is not available.",
        },
    }
    assert "NO_FRESH_CANONICAL_SNAPSHOT" in catalogue_status_message(unavailable)
    assert "fixtures.csv" in catalogue_status_message(unavailable)
    assert catalogue_status_message({"response_status": "NO_FIXTURES_FOUND"}) == (
        "No stored fixture candidates matched this search window."
    )
