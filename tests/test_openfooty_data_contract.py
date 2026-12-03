import unittest
import json
from datetime import datetime, timezone
from openfooty_data_contract import OpenFootyDataContract, ContractValidationError

class TestOpenFootyDataContract(unittest.TestCase):
    def setUp(self):
        self.valid_timestamp = "2026-12-02T12:00:00+00:00"
        self.csv_content = "fixture_id,home_team,away_team,kickoff\nF1,Arsenal,Chelsea,2026-12-05T15:00:00Z\n"
        self.csv_sha = "7969969999999999999999999999999999999999999999999999999999999999" # Placeholder
        # Real SHA for the csv_content above:
        import hashlib
        self.csv_sha = hashlib.sha256(self.csv_content.encode('utf-8')).hexdigest()
        
        self.valid_manifest_dict = {
            "contract_version": "1.0.0",
            "producer_repo": "OpenFooty-Data-Engine",
            "producer_commit": "abc123def456",
            "producer_run_id": "run-999",
            "producer_generated_at": self.valid_timestamp,
            "dataset_name": "fixtures_v1",
            "dataset_path": "data/fixtures.csv",
            "dataset_sha256": self.csv_sha,
            "dataset_row_count": 1,
            "schema_version": "1.0",
            "data_scope": "current_season",
            "provenance_notes": "test"
        }
        self.valid_manifest_json = json.dumps(self.valid_manifest_dict)

    def test_successful_load(self):
        contract = OpenFootyDataContract(self.valid_manifest_json, self.csv_content)
        staging = contract.load_to_quarantine()
        self.assertEqual(staging.metadata.dataset_name, "fixtures_v1")
        self.assertEqual(len(staging.rows), 1)
        self.assertEqual(staging.rows[0]["home_team"], "Arsenal")

    def test_unsupported_version(self):
        bad_manifest = self.valid_manifest_dict.copy()
        bad_manifest["contract_version"] = "2.0.0"
        contract = OpenFootyDataContract(json.dumps(bad_manifest), self.csv_content)
        with self.assertRaisesRegex(ContractValidationError, "Unsupported contract version"):
            contract.load_to_quarantine()

    def test_sha_mismatch(self):
        bad_manifest = self.valid_manifest_dict.copy()
        bad_manifest["dataset_sha256"] = "wrong_hash"
        contract = OpenFootyDataContract(json.dumps(bad_manifest), self.csv_content)
        with self.assertRaisesRegex(ContractValidationError, "SHA-256 mismatch"):
            contract.load_to_quarantine()

    def test_row_count_mismatch(self):
        bad_manifest = self.valid_manifest_dict.copy()
        bad_manifest["dataset_row_count"] = 99
        contract = OpenFootyDataContract(json.dumps(bad_manifest), self.csv_content)
        with self.assertRaisesRegex(ContractValidationError, "Row count mismatch"):
            contract.load_to_quarantine()

    def test_path_traversal_rejection(self):
        bad_manifest = self.valid_manifest_dict.copy()
        bad_manifest["dataset_path"] = "../../etc/passwd"
        contract = OpenFootyDataContract(json.dumps(bad_manifest), self.csv_content)
        with self.assertRaisesRegex(ContractValidationError, "Path traversal detected"):
            contract.load_to_quarantine()

    def test_missing_metadata_key(self):
        bad_manifest = self.valid_manifest_dict.copy()
        del bad_manifest["producer_repo"]
        contract = OpenFootyDataContract(json.dumps(bad_manifest), self.csv_content)
        with self.assertRaisesRegex(ContractValidationError, "Manifest missing required keys"):
            contract.load_to_quarantine()

if __name__ == '__main__':
    unittest.main()
