import os
import sys
import json
import unittest
from dataclasses import dataclass
from enum import Enum
from typing import List, Dict, Any, Set, Optional
from unittest.mock import MagicMock, patch

# --- Domain Types (Imported from trusted contract) ---

class Role(Enum):
    ENGINEERING = "ENGINEERING"
    AUDITOR = "AUDITOR"
    EVIDENCE_REVIEW = "EVIDENCE_REVIEW"

class Action(Enum):
    PROPOSE = "PROPOSE"
    AUDIT = "AUDIT"
    REVIEW = "REVIEW"
    MERGE = "MERGE"

class Finding(Enum):
    SUPPORTED = "SUPPORTED"
    REJECTED = "REJECTED"
    HOLD = "HOLD"

@dataclass(frozen=True)
class HandoffManifest:
    repo: str
    pr_number: int
    head_sha: str
    changed_files: Set[str]
    role: Role
    action: Action

@dataclass(frozen=True)
class EvidencePacket:
    run_id: str
    repo: str
    pr_number: int
    head_sha: str
    finding: Finding
    manifest: HandoffManifest
    check_conclusions: Dict[str, str]  # name -> status

# --- Core Logic ---

class MergeGateError(Exception):
    pass

class GitHubClient:
    "Interface for GitHub API operations."
    def get_workflow_run(self, repo: str, run_id: str) -> Dict[str, Any]: raise NotImplementedError
    def get_pr_by_workflow_run(self, repo: str, run_id: str) -> Dict[str, Any]: raise NotImplementedError
    def get_check_runs(self, repo: str, head_sha: str) -> List[Dict[str, Any]]: raise NotImplementedError
    def get_artifact(self, repo: str, run_id: str, name: str) -> bytes: raise NotImplementedError
    def merge_pr(self, repo: str, pr_number: int) -> bool: raise NotImplementedError

class MergeGate:
    def __init__(self, client: GitHubClient):
        self.client = client

    def validate_and_merge(self, trigger_run_id: str, target_pr: int) -> bool:
        # 1. Retrieve triggering Evidence Review run
        run_data = self.client.get_workflow_run("football-prediction-app", trigger_run_id)
        if not run_data:
            raise MergeGateError("Triggering run not found.")

        # 2. Safely associate PR with the run
        pr_data = self.client.get_pr_by_workflow_run("football-prediction-app", trigger_run_id)
        if not pr_data or pr_data['number'] != target_pr:
            raise MergeGateError("PR/Run mismatch or PR not found.")

        head_sha = pr_data['head_sha']
        
        # 3. Retrieve Evidence Packet (Artifact)
        try:
            artifact_bytes = self.client.get_artifact("football-prediction-app", trigger_run_id, "evidence_packet")
            packet_dict = json.loads(artifact_bytes)
        except Exception as e:
            raise MergeGateError(f"Failed to retrieve/parse evidence packet: {e}")

        packet = self._parse_packet(packet_dict)

        # 4. Strict Validation Gates
        self._verify_identity(packet, target_pr, head_sha)
        self._verify_auditor_finding(packet)
        self._verify_check_conclusions(packet)
        self._verify_manifest_integrity(packet)

        # 5. Execute Merge via API
        return self.client.merge_pr("football-prediction-app", target_pr)

    def _parse_packet(self, d: Dict[str, Any]) -> EvidencePacket:
        m = d['manifest']
        return EvidencePacket(
            run_id=d['run_id'],
            repo=d['repo'],
            pr_number=d['pr_number'],
            head_sha=d['head_sha'],
            finding=Finding(d['finding']),
            manifest=HandoffManifest(
                repo=m['repo'],
                pr_number=m['pr_number'],
                head_sha=m['head_sha'],
                changed_files=set(m['changed_files']),
                role=Role(m['role']),
                action=Action(m['action'])
            ),
            check_conclusions=d['check_conclusions']
        )

    def _verify_identity(self, packet: EvidencePacket, target_pr: int, head_sha: str):
        if packet.pr_number != target_pr:
            raise MergeGateError("Evidence PR mismatch.")
        if packet.head_sha != head_sha:
            raise MergeGateError("Evidence SHA mismatch (stale evidence).")
        if packet.repo != "football-prediction-app":
            raise MergeGateError("Evidence repo mismatch.")

    def _verify_auditor_finding(self, packet: EvidencePacket):
        if packet.finding != Finding.SUPPORTED:
            raise MergeGateError(f"Audit finding is {packet.finding}, expected SUPPORTED.")

    def _verify_check_conclusions(self, packet: EvidencePacket):
        # Ensure all required checks for the specific changed files passed
        # In a real implementation, this would cross-reference the manifest's changed_files
        # with the actual GitHub CheckRun API results.
        required_checks = ["unit-tests", "lint", "contract-validation"]
        for check in required_checks:
            if packet.check_conclusions.get(check) != "success":
                raise MergeGateError(f"Required check '{check}' failed or is missing.")

    def _verify_manifest_integrity(self, packet: EvidencePacket):
        if packet.manifest.head_sha != packet.head_sha:
            raise MergeGateError("Manifest SHA does not match packet SHA.")
        if packet.manifest.pr_number != packet.pr_number:
            raise MergeGateError("Manifest PR does not match packet PR.")

# --- Tests ---

class TestMergeGate(unittest.TestCase):
    def setUp(self):
        self.mock_client = MagicMock(spec=GitHubClient)
        self.gate = MergeGate(self.mock_client)
        self.valid_manifest = {
            "repo": "football-prediction-app",
            "pr_number": 749,
            "head_sha": "abc123head",
            "changed_files": ["scripts/agent_roles/merge_eligible_pr.py"],
            "role": "AUDITOR",
            "action": "AUDIT"
        }
        self.valid_packet = {
            "run_id": "run_123",
            "repo": "football-prediction-app",
            "pr_number": 749,
            "head_sha": "abc123head",
            "finding": "SUPPORTED",
            "manifest": self.valid_manifest,
            "check_conclusions": {"unit-tests": "success", "lint": "success", "contract-validation": "success"}
        }

    def test_successful_merge(self):
        self.mock_client.get_workflow_run.return_value = {"id": "run_123"}
        self.mock_client.get_pr_by_workflow_run.return_value = {"number": 749, "head_sha": "abc123head"}
        self.mock_client.get_artifact.return_value = json.dumps(self.valid_packet).encode('utf-8')
        self.mock_client.merge_pr.return_value = True

        result = self.gate.validate_and_merge("run_123", 749)
        self.assertTrue(result)

    def test_reject_mismatched_sha(self):
        self.mock_client.get_workflow_run.return_value = {"id": "run_123"}
        self.mock_client.get_pr_by_workflow_run.return_value = {"number": 749, "head_sha": "abc123head"}
        # Packet has a different SHA (stale)
        stale_packet = self.valid_packet.copy()
        stale_packet['head_sha'] = "old_sha"
        self.mock_client.get_artifact.return_value = json.dumps(stale_packet).encode('utf-8')

        with self.assertRaisesRegex(MergeGateError, "Evidence SHA mismatch"):
            self.gate.validate_and_merge("run_123", 749)

    def test_reject_unsupported_finding(self):
        self.mock_client.get_workflow_run.return_value = {"id": "run_123"}
        self.mock_client.get_pr_by_workflow_run.return_value = {"number": 749, "head_sha": "abc123head"}
        rejected_packet = self.valid_packet.copy()
        rejected_packet['finding'] = "REJECTED"
        self.mock_client.get_artifact.return_value = json.dumps(rejected_packet).encode('utf-8')

        with self.assertRaisesRegex(MergeGateError, "Audit finding is REJECTED"):
            self.gate.validate_and_merge("run_123", 749)

    def test_reject_failed_checks(self):
        self.mock_client.get_workflow_run.return_value = {"id": "run_123"}
        self.mock_client.get_pr_by_workflow_run.return_value = {"number": 749, "head_sha": "abc123head"}
        failed_check_packet = self.valid_packet.copy()
        failed_check_packet['check_conclusions'] = {"unit-tests": "failure", "lint": "success", "contract-validation": "success"}
        self.mock_client.get_artifact.return_value = json.dumps(failed_check_packet).encode('utf-8')

        with self.assertRaisesRegex(MergeGateError, "Required check 'unit-tests' failed"):
            self.gate.validate_and_merge("run_123", 749)

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "test":
        unittest.main(argv=[sys.argv[0]])
    else:
        # Production execution logic would go here
        pass
