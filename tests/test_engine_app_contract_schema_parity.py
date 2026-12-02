"""Pin shared contract schemas to the reviewed Engine main versions.

Update these Git blob IDs only after reviewing and synchronizing the corresponding
schema change from OpenFooty-Data-Engine.
"""
from __future__ import annotations

import hashlib
import unittest
from pathlib import Path


APP_ROOT = Path(__file__).resolve().parents[1]
ENGINE_MAIN_SCHEMA_BLOBS = {
    "prediction-data-response.v1.schema.json": "a3b6be818190d240705ba7550d4c25d3c0d2f237",
    "prediction-data-response.v2.schema.json": "e09fbc55759134a24ba91c3d7bdbd7607f881289",
    "prediction-feature-bundle.v1.schema.json": "1beb7b9673ddbb070fcb024ab477ce51a6edb3c6",
    "home-away-performance-evidence.v1.schema.json": "20685c8e40f21a99653e6344c405b1b5248069d7",
    "home-away-performance-evidence.v2.schema.json": "048bb43780bb8fb96ffad7dbb5ca41140a49959e",
}


def git_blob_sha1(content: bytes) -> str:
    header = f"blob {len(content)}\\0".encode("ascii")
    return hashlib.sha1(header + content).hexdigest()


class EngineAppContractSchemaParityTests(unittest.TestCase):
    def test_shared_contract_schemas_match_reviewed_engine_main_blobs(self):
        schema_dir = APP_ROOT / "contracts"
        for filename, expected_blob in ENGINE_MAIN_SCHEMA_BLOBS.items():
            with self.subTest(schema=filename):
                content = (schema_dir / filename).read_bytes()
                self.assertEqual(git_blob_sha1(content), expected_blob)


if __name__ == "__main__":
    unittest.main()
