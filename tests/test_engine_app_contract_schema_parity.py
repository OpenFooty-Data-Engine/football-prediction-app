"""Pin every shared contract schema to the reviewed Engine main versions.

Update these Git blob IDs only after reviewing and synchronizing the corresponding
schema change from OpenFooty-Data-Engine.
"""
from __future__ import annotations

import hashlib
import unittest
from pathlib import Path


APP_ROOT = Path(__file__).resolve().parents[1]
ENGINE_MAIN_SCHEMA_BLOBS = {
    "cross-source-fixture-identity.v1.schema.json": "b64108aefe7492f6889e6d1eb8505cd45776fb6c",
    "fixture-catalogue-response.v1.schema.json": "d6e3b46666fcaf8c3e792964ac6799ee7b1f0e7a",
    "fixture-selection-catalogue.v2.schema.json": "51a9d770bdaf3d990ced9b60dd67c0fa9e47292a",
    "home-away-performance-evidence.v1.schema.json": "20685c8e40f21a99653e6344c405b1b5248069d7",
    "home-away-performance-evidence.v2.schema.json": "048bb43780bb8fb96ffad7dbb5ca41140a49959e",
    "official-standings-comparison.v1.schema.json": "34b33040c0a2b3fdf742a39004283926d9bcb6c2",
    "prediction-data-response.v1.schema.json": "a3b6be818190d240705ba7550d4c25d3c0d2f237",
    "prediction-data-response.v2.schema.json": "e09fbc55759134a24ba91c3d7bdbd7607f881289",
    "prediction-data-response.v3.schema.json": "5a531fd2cb72aad593369e2724aff685fd91e3b5",
    "prediction-evidence-package.v1.schema.json": "fdecfce5461d19d477e96dcf5a3435736af46d8d",
    "prediction-feature-bundle.v1.schema.json": "1beb7b9673ddbb070fcb024ab477ce51a6edb3c6",
    "standings-reconstruction.v1.schema.json": "18d80616c6c80bf71974ae857b86e411005e8174",
    "strength-of-schedule-feature.v1.schema.json": "2cd8ec99beaae35fcb88540ce1f9301dc9692758",
    "table-ranking.v1.schema.json": "4901b4662f646c572579357948c9e30d9a64b6c3",
}


def git_blob_sha1(content: bytes) -> str:
    header = f"blob {len(content)}\0".encode("ascii")
    return hashlib.sha1(header + content).hexdigest()


class EngineAppContractSchemaParityTests(unittest.TestCase):
    def test_all_shared_contract_schemas_match_reviewed_engine_main_blobs(self):
        schema_dir = APP_ROOT / "contracts"
        for filename, expected_blob in ENGINE_MAIN_SCHEMA_BLOBS.items():
            with self.subTest(schema=filename):
                content = (schema_dir / filename).read_bytes()
                self.assertEqual(git_blob_sha1(content), expected_blob)


if __name__ == "__main__":
    unittest.main()
