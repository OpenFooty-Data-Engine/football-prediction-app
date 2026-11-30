from __future__ import annotations

import hashlib
import json
import unittest

from openfooty_v2_catalogue import OpenFootyV2CatalogueError, validate_openfooty_fixture_selection_catalogue_v2
from openfooty_unmatched_report import (
    CONTRACT_VERSION, OpenFootyUnmatchedReportError,
    validate_unmatched_candidate_report,
)

REQUEST_ID = "fixture-request-0001"
WINDOW = {"start_date": "2026-12-01", "end_date": "2026-12-07", "window_days": 7}
SCOPE = {"competition_ids": ["league-1"], "season_ids": ["season-2026"]}
NOW = "2026-11-30T02:00:00Z"
HASH = hashlib.sha256(b"source").hexdigest()


def report():
    value = {
        "contract_version": CONTRACT_VERSION,
        "request_id": REQUEST_ID,
        "generated_at_utc": NOW,
        "source_calendar_window": dict(WINDOW),
        "scope": {"competition_ids": ["league-1"], "season_ids": ["season-2026"]},
        "engine_report_ref": "run:123/artifact:artifact-1",
        "engine_report_version": "openfooty-adapter-governance-v1",
        "retained_source_artifact": {"artifact_id": "artifact-1", "run_id": "123", "sha256": HASH},
        "summary": {
            "total_unmatched": 1,
            "counts_by_disposition": {"quarantined_identity": 1},
            "counts_by_blocker": {"canonical_fixture_identity_not_reviewed": 1},
        },
        "pagination": {
            "page_size": 10, "offset": 0, "returned_count": 1,
            "total_count": 1, "next_cursor": None, "complete": True,
        },
        "candidates": [{
            "candidate_key": "source-x:fixture-42",
            "source_namespace": "source-x",
            "source_native_fixture_id": "fixture-42",
            "source_competition_id": "league-1",
            "source_season_id": "season-2026",
            "home_source_team_id": "home-1",
            "away_source_team_id": "away-1",
            "source_record_hash": HASH,
            "source_evidence_refs": ["artifact:1#fixture-42"],
            "blocker_codes": ["canonical_fixture_identity_not_reviewed"],
            "primary_disposition": "quarantined_identity",
            "review_status": "pending_manual_review",
            "display_labels": {"home": "Home FC", "away": "Away FC"},
        }],
    }
    value["payload_sha256"] = hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return value


class UnmatchedReportValidationTests(unittest.TestCase):
    def validate(self, value):
        return validate_unmatched_candidate_report(
            value, expected_request_id=REQUEST_ID,
            expected_calendar_window=WINDOW, expected_scope=SCOPE,
        )

    def test_valid_report_is_diagnostic_only(self):
        result = self.validate(report())
        self.assertTrue(result["valid"])
        self.assertTrue(result["diagnostic_only"])
        self.assertEqual(result["picker_rows_created"], 0)
        self.assertEqual(result["prediction_inputs_created"], 0)

    def test_wrong_request_or_window_is_rejected(self):
        value = report()
        value["request_id"] = "another-request"
        self._rehash(value)
        with self.assertRaisesRegex(OpenFootyUnmatchedReportError, "request_id"):
            self.validate(value)
        value = report()
        value["source_calendar_window"]["end_date"] = "2026-12-08"
        self._rehash(value)
        with self.assertRaisesRegex(OpenFootyUnmatchedReportError, "calendar window"):
            self.validate(value)

    def test_canonical_ids_and_readiness_are_forbidden(self):
        value = report()
        value["candidates"][0]["canonical_fixture_id"] = "some-id"
        self._rehash(value)
        with self.assertRaisesRegex(OpenFootyUnmatchedReportError, "forbidden"):
            self.validate(value)
        value = report()
        value["candidates"][0]["selection_ready"] = True
        self._rehash(value)
        with self.assertRaisesRegex(OpenFootyUnmatchedReportError, "forbidden"):
            self.validate(value)

    def test_counts_pagination_and_payload_hash_are_enforced(self):
        value = report()
        value["summary"]["total_unmatched"] = 2
        self._rehash(value)
        with self.assertRaisesRegex(OpenFootyUnmatchedReportError, "do not reconcile"):
            self.validate(value)
        value = report()
        value["candidates"][0]["display_labels"]["home"] = "Tampered"
        with self.assertRaisesRegex(OpenFootyUnmatchedReportError, "payload_sha256"):
            self.validate(value)

    def test_partial_page_requires_stable_cursor_and_incomplete_flag(self):
        value = report()
        value["summary"]["total_unmatched"] = 2
        value["summary"]["counts_by_disposition"] = {"quarantined_identity": 2}
        value["pagination"].update({
            "page_size": 1, "returned_count": 1, "total_count": 2,
            "next_cursor": "offset:1", "complete": False,
        })
        self._rehash(value)
        self.assertFalse(self.validate(value)["complete"])


    def test_engine_review_packet_and_sidecar_are_not_picker_catalogues(self):
        from pathlib import Path

        witness_path = (
            Path(__file__).parent / "fixtures"
            / "openfooty_candidate_review_packet_v1_witness.json"
        )
        packet = json.loads(witness_path.read_text(encoding="utf-8"))["packet"]
        with self.assertRaises(OpenFootyUnmatchedReportError):
            validate_unmatched_candidate_report(
                packet, expected_request_id=REQUEST_ID,
                expected_calendar_window=WINDOW, expected_scope=SCOPE,
            )
        with self.assertRaises(OpenFootyV2CatalogueError):
            validate_openfooty_fixture_selection_catalogue_v2(
                report(), expected_request_id=REQUEST_ID,
            )

    @staticmethod
    def _rehash(value):
        value.pop("payload_sha256", None)
        value["payload_sha256"] = hashlib.sha256(
            json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()


if __name__ == "__main__":
    unittest.main()
