"""Read-only GitHub Actions client for OpenFooty fixture and stored-data responses.

This client dispatches only dedicated engine workflows. It never calls football
providers, changes prediction inputs, or writes to either database.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import time
import zipfile
from datetime import date, datetime, timezone, timedelta
from typing import Any
from urllib.parse import urlparse

import requests

from openfooty_contract import (
    OpenFootyContractError,
    validate_openfooty_catalogue,
    validate_openfooty_response,
)
from openfooty_v2_contract import validate_openfooty_v2_response, OpenFootyV2ContractError
from openfooty_feature_bundle import (
    OpenFootyFeatureBundleError,
    feature_contract_payloads,
    validate_openfooty_feature_bundle,
)
from openfooty_model_component_evidence import (
    OpenFootyModelComponentEvidenceError,
    validate_openfooty_model_component_evidence,
)
from openfooty_v2_catalogue import (
    OpenFootyV2CatalogueError, validate_openfooty_fixture_selection_catalogue_v2,
)
from openfooty_unmatched_report import (
    OpenFootyUnmatchedReportError, validate_unmatched_candidate_report,
)


def catalogue_status_message(payload: dict[str, Any]) -> str:
    """Return a user-facing message that distinguishes an empty search from an unavailable snapshot."""
    if not isinstance(payload, dict):
        return "OpenFooty catalogue response is unavailable."
    status = payload.get("response_status")
    if status == "ERROR":
        error = payload.get("error")
        if isinstance(error, dict):
            code = str(error.get("code") or "CATALOGUE_UNAVAILABLE")
            message = str(error.get("message") or "No eligible canonical snapshot is available.")
            return f"OpenFooty catalogue unavailable ({code}): {message}"
        return "OpenFooty catalogue unavailable: the engine returned an error without details."
    if status == "NO_FIXTURES_FOUND":
        return "No stored fixture candidates matched this search window."
    if status == "CATALOGUE_AVAILABLE":
        return "Stored OpenFooty fixture candidates are available."
    return "OpenFooty catalogue returned an unrecognized status."


class OpenFootyTriggerError(RuntimeError):
    """Raised when an OpenFooty preflight request cannot be completed safely."""


class OpenFootyTriggerClient:
    API_ROOT = "https://api.github.com"
    REPOSITORY = "OpenFooty-Data-Engine/OpenFooty-Data-Engine"
    WORKFLOW = "prediction-fixture-request.yml"
    CATALOGUE_WORKFLOW = "prediction-fixture-catalogue.yml"
    UNMATCHED_WORKFLOW = "unmatched-candidate-report.yml"
    REQUEST_FIELDS = {
        "request_id", "competition_id", "season_id",
        "home_team", "away_team", "kickoff_date",
    }

    def __init__(
        self,
        token: str,
        *,
        session: requests.Session | None = None,
        timeout_seconds: int = 20,
        poll_interval_seconds: float = 3,
        max_wait_seconds: int = 120,
    ):
        if not isinstance(token, str) or not token.strip():
            raise OpenFootyTriggerError("OPENFOOTY_GITHUB_TOKEN is not configured.")
        self.token = token.strip()
        self.session = session or requests.Session()
        self.timeout_seconds = timeout_seconds
        self.poll_interval_seconds = poll_interval_seconds
        self.max_wait_seconds = max_wait_seconds
        self.session.headers.update({
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self.token}",
            "X-GitHub-Api-Version": "2022-11-28",
        })

    @classmethod
    def validate_request(cls, request: dict[str, Any]) -> dict[str, str]:
        if not isinstance(request, dict) or set(request) != cls.REQUEST_FIELDS:
            raise OpenFootyTriggerError("Fixture request must contain exactly the six documented fields.")
        normalized: dict[str, str] = {}
        for field in cls.REQUEST_FIELDS:
            value = request[field]
            if not isinstance(value, str) or not value.strip():
                raise OpenFootyTriggerError(f"{field} must be a non-empty string.")
            normalized[field] = value.strip()
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{7,79}", normalized["request_id"]):
            raise OpenFootyTriggerError("request_id must be 8-80 safe identifier characters.")
        if len(normalized["home_team"]) > 100 or len(normalized["away_team"]) > 100:
            raise OpenFootyTriggerError("Team names must not exceed 100 characters.")
        if normalized["home_team"].casefold() == normalized["away_team"].casefold():
            raise OpenFootyTriggerError("Home and away teams must be different.")
        try:
            date.fromisoformat(normalized["kickoff_date"])
        except ValueError as error:
            raise OpenFootyTriggerError("kickoff_date must use YYYY-MM-DD.") from error
        return normalized

    def _url(self, path: str) -> str:
        return f"{self.API_ROOT}/repos/{self.REPOSITORY}/{path.lstrip('/')}"

    def _request(self, method: str, url: str, *, expected: tuple[int, ...], **kwargs):
        try:
            response = self.session.request(
                method, url, timeout=self.timeout_seconds, **kwargs
            )
        except requests.RequestException as error:
            raise OpenFootyTriggerError(
                f"OpenFooty GitHub request failed ({type(error).__name__})."
            ) from error
        if response.status_code not in expected:
            raise OpenFootyTriggerError(
                f"OpenFooty GitHub request returned HTTP {response.status_code}; "
                "check token permissions and repository access."
            )
        return response

    def request_preflight(self, fixture_request: dict[str, Any]) -> dict[str, Any]:
        request = self.validate_request(fixture_request)
        request_json = json.dumps(request, separators=(",", ":"), ensure_ascii=False)
        dispatch_url = self._url(f"actions/workflows/{self.WORKFLOW}/dispatches")
        self._request(
            "POST",
            dispatch_url,
            expected=(204,),
            json={
                "ref": "main",
                "inputs": {
                    "request_id": request["request_id"],
                    "request_json": request_json,
                },
            },
        )
        return self._wait_for_response(request["request_id"])

    def request_fixture_data(self, fixture_request: dict[str, Any]) -> dict[str, Any]:
        """Dispatch a stored-data lookup and validate both returned response envelopes."""
        request = self.validate_request(fixture_request)
        request_json = json.dumps(request, separators=(",", ":"), ensure_ascii=False)
        dispatch_url = self._url(f"actions/workflows/{self.WORKFLOW}/dispatches")
        self._request(
            "POST",
            dispatch_url,
            expected=(204,),
            json={
                "ref": "main",
                "inputs": {
                    "request_id": request["request_id"],
                    "request_json": request_json,
                },
            },
        )
        return self._wait_for_data_response(request["request_id"])

    def _wait_for_data_response(self, request_id: str) -> dict[str, Any]:
        runs_url = self._url(
            f"actions/workflows/{self.WORKFLOW}/runs"
            "?event=workflow_dispatch&branch=main&per_page=30"
        )
        deadline = time.monotonic() + self.max_wait_seconds
        while time.monotonic() < deadline:
            response = self._request("GET", runs_url, expected=(200,))
            payload = response.json()
            matching = None
            for candidate in payload.get("workflow_runs", []):
                title = str(candidate.get("display_title") or candidate.get("name") or "")
                if request_id in title:
                    matching = candidate
                    break
            if matching and matching.get("status") == "completed":
                if matching.get("conclusion") != "success":
                    raise OpenFootyTriggerError(
                        "OpenFooty stored-data workflow did not complete successfully."
                    )
                return self._download_data_responses(matching, request_id)
            time.sleep(self.poll_interval_seconds)
        raise OpenFootyTriggerError(
            "Timed out waiting for the matching OpenFooty stored-data response."
        )

    def _download_data_responses(
        self, run: dict[str, Any], request_id: str
    ) -> dict[str, Any]:
        run_id = run.get("id")
        if not isinstance(run_id, int):
            raise OpenFootyTriggerError("OpenFooty returned a workflow run without a valid ID.")
        artifacts_url = self._url(f"actions/runs/{run_id}/artifacts")
        response = self._request("GET", artifacts_url, expected=(200,))
        artifact_name = f"prediction-request-{run_id}"
        artifacts = response.json().get("artifacts", [])
        artifact = next(
            (item for item in artifacts if item.get("name") == artifact_name and not item.get("expired")),
            None,
        )
        if not artifact or not artifact.get("archive_download_url"):
            raise OpenFootyTriggerError("OpenFooty stored-data response artifact is missing or expired.")
        archive_url = artifact["archive_download_url"]
        parsed_url = urlparse(archive_url)
        if parsed_url.scheme != "https" or parsed_url.hostname != "api.github.com":
            raise OpenFootyTriggerError("OpenFooty returned an unexpected artifact download host.")
        archive = self._request("GET", archive_url, expected=(200,))
        if len(archive.content) > 25_000_000:
            raise OpenFootyTriggerError("OpenFooty response ZIP exceeds the allowed download size.")
        try:
            with zipfile.ZipFile(io.BytesIO(archive.content)) as bundle:
                def read_json_file(filename: str) -> dict[str, Any]:
                    matches = [name for name in bundle.namelist() if name.endswith(filename)]
                    if len(matches) != 1:
                        raise OpenFootyTriggerError(
                            f"Response artifact must contain exactly one {filename}."
                        )
                    if bundle.getinfo(matches[0]).file_size > 20_000_000:
                        raise OpenFootyTriggerError(
                            f"Response artifact file {filename} exceeds the allowed size."
                        )
                    value = json.loads(bundle.read(matches[0]).decode("utf-8"))
                    if not isinstance(value, dict):
                        raise OpenFootyTriggerError(
                            f"Response artifact file {filename} must contain a JSON object."
                        )
                    return value

                preflight = read_json_file("prediction_request_response.json")
                data_payload = read_json_file("prediction_data_response.json")
                data_payload_v2 = read_json_file("prediction_data_response_v2.json")
                feature_bundle_payload = read_json_file(
                    "prediction_feature_contract_bundle_v1.json"
                )
                evidence_names = [
                    name for name in bundle.namelist()
                    if name.endswith("model_component_evidence_v1.json")
                ]
                if len(evidence_names) > 1:
                    raise OpenFootyTriggerError(
                        "Response artifact contains multiple model component evidence files."
                    )
                model_component_evidence_payload = None
                if evidence_names:
                    evidence_info = bundle.getinfo(evidence_names[0])
                    if evidence_info.file_size > 2_000_000:
                        raise OpenFootyTriggerError(
                            "Model component evidence artifact exceeds the allowed size."
                        )
                    model_component_evidence_payload = json.loads(
                        bundle.read(evidence_names[0]).decode("utf-8")
                    )
                    if not isinstance(model_component_evidence_payload, dict):
                        raise OpenFootyTriggerError(
                            "Model component evidence artifact must contain a JSON object."
                        )
        except (zipfile.BadZipFile, UnicodeDecodeError, json.JSONDecodeError) as error:
            raise OpenFootyTriggerError(
                "OpenFooty response artifact is not valid JSON ZIP data."
            ) from error

        if preflight.get("request_id") != request_id:
            raise OpenFootyTriggerError("OpenFooty preflight request_id does not match this request.")
        if preflight.get("request_status") not in {
            "BLOCKED_NOT_PREDICTION_READY",
            "READY_FOR_STORED_DATA_PREDICTION",
            "REJECTED_INVALID_REQUEST",
        }:
            raise OpenFootyTriggerError("OpenFooty returned an unknown preflight status.")
        if (
            preflight.get("data_returned") is not False
            or preflight.get("prediction_ready") is not False
            or preflight.get("provider_requests_attempted") != 0
        ):
            raise OpenFootyTriggerError(
                "Preflight response indicates unexpected provider activity or prediction execution."
            )
        try:
            data_response_v1 = validate_openfooty_response(
                data_payload, expected_request_id=request_id
            )
            data_response = validate_openfooty_v2_response(
                data_payload_v2, expected_request_id=request_id
            )
            v2_fixture = data_response.get("fixture")
            expected_fixture_identity = None
            if data_response.get("response_status") == "DATA_AVAILABLE" and isinstance(v2_fixture, dict):
                canonical_identity = v2_fixture.get("canonical_identity") or {}
                kickoff = v2_fixture.get("kickoff") or {}
                source_identity = v2_fixture.get("source_identity") or {}
                expected_fixture_identity = {
                    "fixture_id": canonical_identity.get("fixture_id"),
                    "competition_id": v2_fixture.get("competition_id"),
                    "season_id": v2_fixture.get("season_id"),
                    "home_team_id": canonical_identity.get("home_team_id"),
                    "away_team_id": canonical_identity.get("away_team_id"),
                    "kickoff_at_utc": kickoff.get("kickoff_at_utc"),
                    "source_id": source_identity.get("source_id"),
                    "source_fixture_id": source_identity.get("source_fixture_id"),
                }
            feature_bundle = validate_openfooty_feature_bundle(
                feature_bundle_payload,
                expected_request_id=request_id,
                expected_fixture_identity=expected_fixture_identity,
            )
            model_component_evidence = None
            if model_component_evidence_payload is not None:
                if expected_fixture_identity is None:
                    raise OpenFootyModelComponentEvidenceError(
                        "Component evidence cannot be attached to a blocked v2 response."
                    )
                model_component_evidence = validate_openfooty_model_component_evidence(
                    model_component_evidence_payload,
                    expected_fixture_identity=expected_fixture_identity,
                )
        except (
            OpenFootyContractError,
            OpenFootyV2ContractError,
            OpenFootyFeatureBundleError,
            OpenFootyModelComponentEvidenceError,
        ) as error:
            raise OpenFootyTriggerError(
                f"OpenFooty data response failed contract validation: {error}"
            ) from error
        return {
            "preflight_response": preflight,
            "data_response": data_response,
            "data_response_v1": data_response_v1,
            "feature_bundle": feature_bundle,
            "feature_contracts": feature_contract_payloads(feature_bundle),
            "model_component_evidence": model_component_evidence,
            "workflow_run": {
                "id": run_id,
                "url": run.get("html_url"),
                "conclusion": run.get("conclusion"),
            },
        }

    def search_fixtures(
        self,
        *,
        request_id: str,
        search_term: str = "",
        competition_id: str = "",
        season_id: str = "",
        window_days: int = 7,
    ) -> dict[str, Any]:
        """Search the stored current-season fixture catalogue without provider access."""
        if not isinstance(request_id, str) or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9._:-]{7,79}", request_id
        ):
            raise OpenFootyTriggerError("request_id must be 8-80 safe identifier characters.")
        if not isinstance(search_term, str) or len(search_term.strip()) > 100:
            raise OpenFootyTriggerError("search_term must be a string of at most 100 characters.")
        if not isinstance(competition_id, str) or not isinstance(season_id, str):
            raise OpenFootyTriggerError("competition_id and season_id must be strings.")
        if isinstance(window_days, bool) or not isinstance(window_days, int) or not 1 <= window_days <= 14:
            raise OpenFootyTriggerError("window_days must be an integer from 1 through 14.")
        request = {
            "request_id": request_id,
            "search_term": search_term.strip(),
            "competition_id": competition_id.strip(),
            "season_id": season_id.strip(),
            "window_days": window_days,
        }
        dispatch_url = self._url(f"actions/workflows/{self.CATALOGUE_WORKFLOW}/dispatches")
        self._request(
            "POST",
            dispatch_url,
            expected=(204,),
            json={
                "ref": "main",
                "inputs": {
                    "request_id": request_id,
                    "request_json": json.dumps(request, separators=(",", ":"), ensure_ascii=False),
                },
            },
        )
        return self._wait_for_catalogue_response(request_id)

    def _wait_for_catalogue_response(self, request_id: str) -> dict[str, Any]:
        runs_url = self._url(
            f"actions/workflows/{self.CATALOGUE_WORKFLOW}/runs"
            "?event=workflow_dispatch&branch=main&per_page=30"
        )
        deadline = time.monotonic() + self.max_wait_seconds
        while time.monotonic() < deadline:
            response = self._request("GET", runs_url, expected=(200,))
            payload = response.json()
            matching = None
            for candidate in payload.get("workflow_runs", []):
                title = str(candidate.get("display_title") or candidate.get("name") or "")
                if request_id in title:
                    matching = candidate
                    break
            if matching and matching.get("status") == "completed":
                if matching.get("conclusion") != "success":
                    raise OpenFootyTriggerError("OpenFooty catalogue workflow did not complete successfully.")
                return self._download_catalogue_response(matching, request_id)
            time.sleep(self.poll_interval_seconds)
        raise OpenFootyTriggerError("Timed out waiting for the OpenFooty fixture catalogue response.")

    def _download_catalogue_response(
        self, run: dict[str, Any], request_id: str
    ) -> dict[str, Any]:
        run_id = run.get("id")
        if not isinstance(run_id, int):
            raise OpenFootyTriggerError("OpenFooty returned a catalogue workflow run without a valid ID.")
        artifacts_url = self._url(f"actions/runs/{run_id}/artifacts")
        response = self._request("GET", artifacts_url, expected=(200,))
        artifact_name = f"prediction-catalogue-{run_id}"
        artifacts = response.json().get("artifacts", [])
        artifact = next(
            (item for item in artifacts if item.get("name") == artifact_name and not item.get("expired")),
            None,
        )
        if not artifact or not artifact.get("archive_download_url"):
            raise OpenFootyTriggerError("OpenFooty catalogue artifact is missing or expired.")
        archive_url = artifact["archive_download_url"]
        parsed_url = urlparse(archive_url)
        if parsed_url.scheme != "https" or parsed_url.hostname != "api.github.com":
            raise OpenFootyTriggerError("OpenFooty returned an unexpected catalogue download host.")
        archive = self._request("GET", archive_url, expected=(200,))
        if len(archive.content) > 25_000_000:
            raise OpenFootyTriggerError("OpenFooty catalogue ZIP exceeds the allowed download size.")
        try:
            with zipfile.ZipFile(io.BytesIO(archive.content)) as bundle:
                def read_catalogue_file(filename: str) -> dict[str, Any]:
                    matches = [name for name in bundle.namelist() if name.endswith(filename)]
                    if len(matches) != 1:
                        raise OpenFootyTriggerError(
                            f"Catalogue artifact must contain exactly one {filename}."
                        )
                    if bundle.getinfo(matches[0]).file_size > 20_000_000:
                        raise OpenFootyTriggerError(
                            f"Catalogue response file {filename} exceeds the allowed size."
                        )
                    value = json.loads(bundle.read(matches[0]).decode("utf-8"))
                    if not isinstance(value, dict):
                        raise OpenFootyTriggerError(
                            f"Catalogue response file {filename} must contain a JSON object."
                        )
                    return value

                v1_payload = read_catalogue_file("fixture_catalogue_response.json")
                v2_payload = read_catalogue_file("fixture_selection_catalogue_v2.json")
        except (zipfile.BadZipFile, UnicodeDecodeError, json.JSONDecodeError) as error:
            raise OpenFootyTriggerError("OpenFooty catalogue artifact is not valid JSON ZIP data.") from error
        try:
            catalogue = validate_openfooty_catalogue(
                v1_payload, expected_request_id=request_id
            )
            selection_catalogue = validate_openfooty_fixture_selection_catalogue_v2(
                v2_payload, expected_request_id=request_id
            )
        except (OpenFootyContractError, OpenFootyV2CatalogueError) as error:
            raise OpenFootyTriggerError(
                f"OpenFooty catalogue response failed contract validation: {error}"
            ) from error
        return {
            "catalogue_response": catalogue,
            "selection_catalogue_v2": selection_catalogue,
            "workflow_run": {
                "id": run_id,
                "url": run.get("html_url"),
                "conclusion": run.get("conclusion"),
            },
        }


    def search_unmatched_candidates(
        self,
        *,
        request_id: str,
        window_days: int = 7,
        search_term: str = "",
        calendar_window: dict[str, Any] | None = None,
        scope: dict[str, list[str]] | None = None,
        cursor: str | None = None,
        source_artifact_id: str | None = None,
    ) -> dict[str, Any]:
        """Request a separate diagnostic page; never converts it to picker rows."""
        if not isinstance(request_id, str) or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9._:-]{7,79}", request_id
        ):
            raise OpenFootyTriggerError("request_id must be 8-80 safe identifier characters.")
        if isinstance(window_days, bool) or not isinstance(window_days, int) or not 1 <= window_days <= 14:
            raise OpenFootyTriggerError("window_days must be an integer from 1 through 14.")
        if not isinstance(search_term, str) or len(search_term.strip()) > 100:
            raise OpenFootyTriggerError("search_term must be a string of at most 100 characters.")
        if cursor is not None and (
            not isinstance(cursor, str) or not re.fullmatch(r"offset:(0|[1-9][0-9]*)", cursor)
        ):
            raise OpenFootyTriggerError("cursor must use the stable offset:N format.")
        if source_artifact_id is not None and (
            not isinstance(source_artifact_id, str) or not source_artifact_id.isdigit()
        ):
            raise OpenFootyTriggerError("source_artifact_id must be a numeric retained artifact ID.")

        if calendar_window is None:
            start = datetime.now(timezone.utc).date()
            calendar_window = {
                "start_date": start.isoformat(),
                "end_date": (start + timedelta(days=window_days)).isoformat(),
                "window_days": window_days,
            }
        else:
            calendar_window = dict(calendar_window)
        try:
            start = date.fromisoformat(calendar_window["start_date"])
            end = date.fromisoformat(calendar_window["end_date"])
        except (KeyError, TypeError, ValueError) as error:
            raise OpenFootyTriggerError("calendar_window must contain valid ISO start_date and end_date.") from error
        if end < start or (end - start).days != window_days:
            raise OpenFootyTriggerError("calendar_window must preserve the requested horizon exactly.")
        calendar_window["window_days"] = window_days

        scope = scope or {"competition_ids": [], "season_ids": []}
        normalized_scope: dict[str, list[str]] = {}
        for field in ("competition_ids", "season_ids"):
            values = scope.get(field)
            if not isinstance(values, list) or any(
                not isinstance(value, str) or not value.strip() for value in values
            ):
                raise OpenFootyTriggerError(f"scope.{field} must be an array of non-empty strings.")
            normalized_scope[field] = sorted(set(value.strip() for value in values))

        request: dict[str, Any] = {
            "request_id": request_id,
            "source_calendar_window": calendar_window,
            "scope": normalized_scope,
            "search_term": search_term.strip(),
        }
        if cursor is not None:
            request["cursor"] = cursor
        if source_artifact_id is not None:
            request["retained_source_artifact_id"] = source_artifact_id
        dispatch_id = "unmatched-" + hashlib.sha256(
            f"{request_id}:{cursor or 'first'}:{time.time_ns()}".encode("utf-8")
        ).hexdigest()[:32]
        dispatch_url = self._url(f"actions/workflows/{self.UNMATCHED_WORKFLOW}/dispatches")
        self._request(
            "POST",
            dispatch_url,
            expected=(204,),
            json={
                "ref": "main",
                "inputs": {
                    "request_id": request_id,
                    "dispatch_id": dispatch_id,
                    "request_json": json.dumps(request, separators=(",", ":"), ensure_ascii=False),
                },
            },
        )
        return self._wait_for_unmatched_report(
            dispatch_id=dispatch_id,
            request_id=request_id,
            calendar_window=calendar_window,
            scope=normalized_scope,
            search_term=search_term.strip(),
            request=request,
        )

    def _wait_for_unmatched_report(
        self, *, dispatch_id: str, request_id: str,
        calendar_window: dict[str, Any], scope: dict[str, list[str]],
        search_term: str, request: dict[str, Any],
    ) -> dict[str, Any]:
        runs_url = self._url(
            f"actions/workflows/{self.UNMATCHED_WORKFLOW}/runs"
            "?event=workflow_dispatch&branch=main&per_page=30"
        )
        deadline = time.monotonic() + self.max_wait_seconds
        while time.monotonic() < deadline:
            response = self._request("GET", runs_url, expected=(200,))
            payload = response.json()
            matching = next((
                candidate for candidate in payload.get("workflow_runs", [])
                if dispatch_id in str(candidate.get("display_title") or candidate.get("name") or "")
            ), None)
            if matching and matching.get("status") == "completed":
                if matching.get("conclusion") != "success":
                    raise OpenFootyTriggerError(
                        "OpenFooty unmatched-candidate diagnostic workflow failed; "
                        "the report is unavailable, not an empty result."
                    )
                return self._download_unmatched_report(
                    matching, request_id=request_id,
                    calendar_window=calendar_window, scope=scope,
                    search_term=search_term, request=request,
                )
            time.sleep(self.poll_interval_seconds)
        raise OpenFootyTriggerError(
            "Timed out waiting for the matching unmatched-candidate diagnostic report."
        )

    def _download_unmatched_report(
        self, run: dict[str, Any], *, request_id: str,
        calendar_window: dict[str, Any], scope: dict[str, list[str]],
        search_term: str, request: dict[str, Any],
    ) -> dict[str, Any]:
        run_id = run.get("id")
        if not isinstance(run_id, int):
            raise OpenFootyTriggerError("OpenFooty diagnostic workflow run has no valid ID.")
        artifacts_url = self._url(f"actions/runs/{run_id}/artifacts")
        response = self._request("GET", artifacts_url, expected=(200,))
        artifact_name = f"openfooty-unmatched-candidates-{run_id}"
        artifact = next((
            item for item in response.json().get("artifacts", [])
            if item.get("name") == artifact_name and not item.get("expired")
        ), None)
        if not artifact or not artifact.get("archive_download_url"):
            raise OpenFootyTriggerError("OpenFooty diagnostic artifact is missing or expired.")
        archive_url = artifact["archive_download_url"]
        parsed_url = urlparse(archive_url)
        if parsed_url.scheme != "https" or parsed_url.hostname != "api.github.com":
            raise OpenFootyTriggerError("OpenFooty returned an unexpected diagnostic artifact host.")
        archive = self._request("GET", archive_url, expected=(200,))
        if len(archive.content) > 25_000_000:
            raise OpenFootyTriggerError("OpenFooty diagnostic ZIP exceeds the allowed download size.")
        artifact_digest = str(artifact.get("digest") or "")
        if artifact_digest.startswith("sha256:"):
            if hashlib.sha256(archive.content).hexdigest() != artifact_digest.removeprefix("sha256:"):
                raise OpenFootyTriggerError("OpenFooty diagnostic artifact ZIP digest does not match GitHub metadata.")
        try:
            with zipfile.ZipFile(io.BytesIO(archive.content)) as bundle:
                matches = [
                    name for name in bundle.namelist()
                    if name.endswith("unmatched_candidate_report.json")
                ]
                if len(matches) != 1:
                    raise OpenFootyTriggerError(
                        "Diagnostic artifact must contain exactly one unmatched_candidate_report.json."
                    )
                if bundle.getinfo(matches[0]).file_size > 20_000_000:
                    raise OpenFootyTriggerError("Unmatched-candidate report exceeds the allowed file size.")
                report = json.loads(bundle.read(matches[0]).decode("utf-8"))
        except (zipfile.BadZipFile, UnicodeDecodeError, json.JSONDecodeError) as error:
            raise OpenFootyTriggerError("OpenFooty diagnostic artifact is not valid JSON ZIP data.") from error
        if request.get("retained_source_artifact_id") is not None:
            retained = report.get("retained_source_artifact")
            if not isinstance(retained, dict) or str(retained.get("artifact_id")) != request["retained_source_artifact_id"]:
                raise OpenFootyTriggerError(
                    "Diagnostic page changed retained source artifact; pagination is rejected."
                )
        try:
            validation = validate_unmatched_candidate_report(
                report,
                expected_request_id=request_id,
                expected_calendar_window=calendar_window,
                expected_scope=scope,
            )
        except OpenFootyUnmatchedReportError as error:
            raise OpenFootyTriggerError(
                f"OpenFooty unmatched-candidate report failed contract validation: {error}"
            ) from error
        return {
            "report": report,
            "validation": validation,
            "request": request,
            "search_term": search_term,
            "workflow_run": {
                "id": run_id,
                "url": run.get("html_url"),
                "conclusion": run.get("conclusion"),
            },
        }

    def _wait_for_response(self, request_id: str) -> dict[str, Any]:
        runs_url = self._url(
            f"actions/workflows/{self.WORKFLOW}/runs"
            "?event=workflow_dispatch&branch=main&per_page=30"
        )
        deadline = time.monotonic() + self.max_wait_seconds
        run = None
        while time.monotonic() < deadline:
            response = self._request("GET", runs_url, expected=(200,))
            payload = response.json()
            for candidate in payload.get("workflow_runs", []):
                title = str(candidate.get("display_title") or candidate.get("name") or "")
                if request_id in title:
                    run = candidate
                    break
            if run and run.get("status") == "completed":
                return self._download_response(run, request_id)
            time.sleep(self.poll_interval_seconds)
        raise OpenFootyTriggerError(
            "Timed out waiting for the matching OpenFooty request run."
        )

    def _download_response(self, run: dict[str, Any], request_id: str) -> dict[str, Any]:
        run_id = run.get("id")
        if not isinstance(run_id, int):
            raise OpenFootyTriggerError("OpenFooty returned a workflow run without a valid ID.")
        artifacts_url = self._url(f"actions/runs/{run_id}/artifacts")
        response = self._request("GET", artifacts_url, expected=(200,))
        artifact_name = f"prediction-request-{run_id}"
        artifacts = response.json().get("artifacts", [])
        artifact = next(
            (item for item in artifacts if item.get("name") == artifact_name and not item.get("expired")),
            None,
        )
        if not artifact or not artifact.get("archive_download_url"):
            raise OpenFootyTriggerError("OpenFooty request response artifact is missing or expired.")
        archive_url = artifact["archive_download_url"]
        parsed_url = urlparse(archive_url)
        if parsed_url.scheme != "https" or parsed_url.hostname != "api.github.com":
            raise OpenFootyTriggerError("OpenFooty returned an unexpected artifact download host.")
        archive = self._request("GET", archive_url, expected=(200,))
        if len(archive.content) > 25_000_000:
            raise OpenFootyTriggerError("OpenFooty response ZIP exceeds the allowed download size.")
        try:
            with zipfile.ZipFile(io.BytesIO(archive.content)) as bundle:
                matches = [
                    name for name in bundle.namelist()
                    if name.endswith("prediction_request_response.json")
                ]
                if len(matches) != 1:
                    raise OpenFootyTriggerError("Response artifact has an unexpected file layout.")
                if bundle.getinfo(matches[0]).file_size > 20_000_000:
                    raise OpenFootyTriggerError("Response artifact exceeds the allowed size.")
                result = json.loads(bundle.read(matches[0]).decode("utf-8"))
        except (zipfile.BadZipFile, UnicodeDecodeError, json.JSONDecodeError) as error:
            raise OpenFootyTriggerError("OpenFooty response artifact is not valid JSON ZIP data.") from error
        if result.get("request_id") != request_id:
            raise OpenFootyTriggerError("OpenFooty response request_id does not match this request.")
        if result.get("request_status") not in {
            "BLOCKED_NOT_PREDICTION_READY",
            "READY_FOR_QUALIFIED_COLLECTION",
            "REJECTED_INVALID_REQUEST",
        }:
            raise OpenFootyTriggerError("OpenFooty returned an unknown request status.")
        if result.get("data_returned") is not False or result.get("provider_requests_attempted") != 0:
            raise OpenFootyTriggerError("Preflight response unexpectedly contains data or provider activity.")
        result["workflow_run"] = {
            "id": run_id,
            "url": run.get("html_url"),
            "conclusion": run.get("conclusion"),
        }
        return result

    def close(self) -> None:
        self.session.close()
