"""Static integration guard for the OpenFooty evidence snapshot app path."""
from __future__ import annotations

from pathlib import Path
import unittest


APP_SOURCE = (Path(__file__).parents[1] / "app.py").read_text(encoding="utf-8")


class OpenFootyEvidenceSnapshotAppIntegrationTests(unittest.TestCase):
    def test_snapshot_is_built_and_archived_before_openfooty_prediction_gate(self):
        snapshot_call = APP_SOURCE.index("openfooty_evidence_snapshot = build_openfooty_evidence_snapshot(")
        archive_call = APP_SOURCE.index(
            '"openfooty_feature_evidence", openfooty_evidence_snapshot',
            snapshot_call,
        )
        gate_call = APP_SOURCE.index(
            "openfooty_prediction_gate = assess_openfooty_prediction_action(",
            snapshot_call,
        )
        self.assertLess(snapshot_call, archive_call)
        self.assertLess(archive_call, gate_call)

    def test_snapshot_path_records_no_prediction_or_ledger_action(self):
        start = APP_SOURCE.index("openfooty_evidence_snapshot = build_openfooty_evidence_snapshot(")
        end = APP_SOURCE.index(
            "openfooty_prediction_gate = assess_openfooty_prediction_action(",
            start,
        )
        block = APP_SOURCE[start:end]
        self.assertIn('"prediction_execution_enabled": False', block)
        self.assertIn('"ledger_write_performed": False', block)
        self.assertIn('component_readiness["eligible"] = False', block)
        self.assertIn("openfooty_evidence_snapshot_incomplete", block)
        self.assertIn("last_openfooty_evidence_snapshot", block)
        self.assertIn('feature_bundle=openfooty_data_result.get("feature_bundle")', block)

    def test_openfooty_gate_still_stops_when_prediction_is_not_enabled(self):
        gate_call = APP_SOURCE.index(
            "openfooty_prediction_gate = assess_openfooty_prediction_action("
        )
        stop = APP_SOURCE.index("st.stop()", gate_call)
        model_call = APP_SOURCE.index("predict_match(", stop)
        self.assertLess(gate_call, stop)
        self.assertLess(stop, model_call)


if __name__ == "__main__":
    unittest.main()
