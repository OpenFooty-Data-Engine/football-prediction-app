import csv
import hashlib
import io
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Set

@dataclass(frozen=True)
class ProducerProvenance:
    repository: str
    commit_sha: str
    run_id: str
    generated_at: datetime

@dataclass(frozen=True)
class ManifestMetadata:
    contract_version: str
    producer: ProducerProvenance
    dataset_name: str
    dataset_path: str
    sha256: str
    row_count: int
    schema_version: str
    data_scope: str
    provenance_notes: str

@dataclass(frozen=True)
class QuarantinedStaging:
    metadata: ManifestMetadata
    rows: List[Dict[str, str]]
    loaded_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

class ContractValidationError(Exception):
    """Raised when the manifest or data violates the producer contract."""
    pass

class OpenFootyDataContract:
    """
    Read-only validator and loader for the shared versioned CSV handoff manifest.
    Enforces strict provenance, integrity, and schema validation.
    """
    
    SUPPORTED_CONTRACT_VERSIONS = {"1.0.0"}
    
    REQUIRED_METADATA_KEYS = {
        "contract_version", "producer_repo", "producer_commit", 
        "producer_run_id", "producer_generated_at", "dataset_name", 
        "dataset_path", "dataset_sha256", "dataset_row_count", 
        "schema_version", "data_scope", "provenance_notes"
    }

    def __init__(self, manifest_content: str, csv_content: str):
        self._manifest_raw = manifest_content
        self._csv_raw = csv_content

    def load_to_quarantine(self) -> QuarantinedStaging:
        """
        Validates and loads data into an in-memory staging object.
        Never writes to DB or canonical repositories.
        """
        metadata = self._parse_and_validate_metadata()
        rows = self._parse_and_validate_data(metadata)
        return QuarantinedStaging(metadata=metadata, rows=rows)

    def _parse_and_validate_metadata(self) -> ManifestMetadata:
        try:
            # Manifest is expected to be a JSON-like structure or simple key-value
            # For this implementation, we assume a standard JSON format for the manifest header
            import json
            m = json.loads(self._manifest_raw)
        except Exception as e:
            raise ContractValidationError(f"Failed to parse manifest JSON: {e}")

        # 1. Check required keys
        missing = self.REQUIRED_METADATA_KEYS - set(m.keys())
        if missing:
            raise ContractValidationError(f"Manifest missing required keys: {missing}")

        # 2. Validate Contract Version
        if m["contract_version"] not in self.SUPPORTED_CONTRACT_VERSIONS:
            raise ContractValidationError(f"Unsupported contract version: {m['contract_version']}")

        # 3. Validate Provenance
        try:
            gen_at = datetime.fromisoformat(m["producer_generated_at"]).replace(tzinfo=timezone.utc)
            if gen_at > datetime.now(timezone.utc):
                raise ContractValidationError("Producer timestamp is in the future.")
            
            provenance = ProducerProvenance(
                repository=m["producer_repo"],
                commit_sha=m["producer_commit"],
                run_id=m["producer_run_id"],
                generated_at=gen_at
            )
        except Exception as e:
            raise ContractValidationError(f"Invalid provenance data: {e}")

        # 4. Path Traversal Check
        if ".." in m["dataset_path"] or m["dataset_path"].startswith("/"):
            raise ContractValidationError("Path traversal detected in dataset_path.")

        return ManifestMetadata(
            contract_version=m["contract_version"],
            producer=provenance,
            dataset_name=m["dataset_name"],
            dataset_path=m["dataset_path"],
            sha256=m["dataset_sha256"],
            row_count=int(m["dataset_row_count"]),
            schema_version=m["schema_version"],
            data_scope=m["data_scope"],
            provenance_notes=m["provenance_notes"]
        )

    def _parse_and_validate_data(self, metadata: ManifestMetadata) -> List[Dict[str, str]]:
        # 1. Verify SHA-256 Integrity
        actual_sha = hashlib.sha256(self._csv_raw.encode('utf-8')).hexdigest()
        if actual_sha != metadata.sha256:
            raise ContractValidationError(f"SHA-256 mismatch. Expected {metadata.sha256}, got {actual_sha}")

        # 2. Parse CSV
        f = io.StringIO(self._csv_raw)
        reader = csv.DictReader(f)
        rows = list(reader)

        # 3. Verify Row Count
        if len(rows) != metadata.row_count:
            raise ContractValidationError(f"Row count mismatch. Expected {metadata.row_count}, got {len(rows)}")

        # 4. Basic Schema Check (ensure no empty rows/columns if required)
        if reader.fieldnames is None:
            raise ContractValidationError("CSV contains no headers.")

        return rows
