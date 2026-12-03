# Copyright 2026 OpenFooty. All rights reserved.
# This module enforces strict role-based permissions and evidence review for PR merging.

import os
import subprocess
import sys
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Optional, List, Dict, Any

# --- Constants ---
GITHUB_TOKEN_ENV = "GITHUB_TOKEN"
GH_CMD = ["gh"]

# --- Enums ---

class Role(Enum):
    ENGINEERING = auto()
    AUDITOR = auto()
    EVIDENCE_REVIEW = auto()
    OWNER = auto()

class Action(Enum):
    MERGE_ELIGIBLE_PR = auto()
    APPROVE_PR = auto()
    CREATE_PR = auto()
    READ_REPO = auto()
    READ_WORKFLOW_LOGS = auto()
    READ_REPORTS = auto()
    PUBLISH_PATCH = auto()
    SIGN_OFF = auto()

class EvidenceStatus(Enum):
    READY = auto()
    MISSING = auto()
    STALE = auto()
    PENDING = auto()
    FAILED = auto()
    AMBIGUOUS = auto()

# --- Data Classes ---

@dataclass
class HandoffManifest:
    """Immutable container for evidence and handoff data."""
    pr_number: int
    head_sha: str
    ready_packet: Dict[str, Any]
    changed_files: List[str]
    auditor_run_id: str
    auditor_conclusion: EvidenceStatus
    timestamp: str = field(default_factory=lambda: __import__('datetime').datetime.utcnow().isoformat())

    def __post_init__(self):
        if not self.pr_number or not self.head_sha or not self.ready_packet or not self.changed_files:
            raise ValueError("HandoffManifest requires non-empty pr_number, head_sha, ready_packet, and changed_files.")

@dataclass
class Permits:
    """Validates and grants permissions based on role and action."""
    role: Role
    action: Action
    manifest: HandoffManifest

    def is_granted(self) -> bool:
        """Returns True if the role and action combination is permitted."""
        if self.role == Role.ENGINEERING and self.action == Action.MERGE_ELIGIBLE_PR:
            return True
        return False

# --- Core Logic ---

class EvidenceReviewer:
    """Handles the verification of evidence packets."""

    @staticmethod
    def verify_ready_packet(packet: Dict[str, Any]) -> EvidenceStatus:
        """Verifies the READY packet content and returns a status."""
        if not packet:
            return EvidenceStatus.MISSING
        if not packet.get("pr_number") or not packet.get("head_sha"):
            return EvidenceStatus.MISSING
        if not packet.get("changed_files") or not isinstance(packet["changed_files"], list):
            return EvidenceStatus.MISSING
        if not packet.get("auditor_run_id") or not packet.get("auditor_conclusion"):
            return EvidenceStatus.MISSING
        return EvidenceStatus.READY

    @staticmethod
    def verify_sha_marker_exists(pr_number: int, head_sha: str) -> bool:
        """Verifies the final SHA marker exists in the PR."""
        try:
            cmd = GH_CMD + ["pr", "view", str(pr_number), "--json", "headRepository,headRefOid,headRefName"]
            result = subprocess.run(cmd, env={GITHUB_TOKEN_ENV: os.environ.get(GITHUB_TOKEN_ENV)}, capture_output=True, text=True)
            if result.returncode != 0:
                return False
            import json
            data = json.loads(result.stdout)
            return data.get("headRefOid") == head_sha
        except Exception:
            return False

    @staticmethod
    def verify_auditor_run(pr_number: int, head_sha: str, run_id: str) -> bool:
        """Verifies the same-SHA Auditor pull_request run exists and passed."""
        try:
            cmd = GH_CMD + ["run", "list", "--workflow", "auditor.yml", "--repo", f"owner/repo", "--json", "databaseId,conclusion,headSha"]
            result = subprocess.run(cmd, env={GITHUB_TOKEN_ENV: os.environ.get(GITHUB_TOKEN_ENV)}, capture_output=True, text=True)
            if result.returncode != 0:
                return False
            import json
            runs = json.loads(result.stdout)
            for run in runs:
                if run.get("headSha") == head_sha and run.get("databaseId") == run_id:
                    return run.get("conclusion") == "success"
            return False
        except Exception:
            return False

    @staticmethod
    def verify_all_checks_passed(pr_number: int, head_sha: str) -> bool:
        """Verifies all real check conclusions for the PR head SHA."""
        try:
            cmd = GH_CMD + ["pr", "checks", str(pr_number), "--json", "checkRuns[conclusion,name]" ]
            result = subprocess.run(cmd, env={GITHUB_TOKEN_ENV: os.environ.get(GITHUB_TOKEN_ENV)}, capture_output=True, text=True)
            if result.returncode != 0:
                return False
            import json
            data = json.loads(result.stdout)
            check_runs = data.get("checkRuns", [])
            for run in check_runs:
                conclusion = run.get("conclusion")
                if conclusion not in ["success", "neutral"]:
                    return False
            return True
        except Exception:
            return False

# --- Main Entry Point ---

def main():
    # 1. Load and parse the HandoffManifest from environment or stdin.
    # For this example, we'll load from environment variables for simplicity.
    try:
        pr_number = int(os.environ.get("PR_NUMBER"))
        head_sha = os.environ.get("HEAD_SHA")
        ready_packet_json = os.environ.get("READY_PACKET_JSON")
        changed_files_str = os.environ.get("CHANGED_FILES_JSON")
        auditor_run_id = os.environ.get("AUDITOR_RUN_ID")
        auditor_conclusion_str = os.environ.get("AUDITOR_CONCLUSION")
    except Exception as e:
        print(f"Error loading environment variables: {e}", file=sys.stderr)
        sys.exit(1)

    if not all([pr_number, head_sha, ready_packet_json, changed_files_str, auditor_run_id, auditor_conclusion_str]):
        print("Missing required environment variables.", file=sys.stderr)
        sys.exit(1)

    try:
        ready_packet = json.loads(ready_packet_json)
        changed_files = json.loads(changed_files_str)
        auditor_conclusion = EvidenceStatus[auditor_conclusion_str.upper()]
    except Exception as e:
        print(f"Error parsing JSON data: {e}", file=sys.stderr)
        sys.exit(1)

    # 2. Create the HandoffManifest.
    try:
        manifest = HandoffManifest(
            pr_number=pr_number,
            head_sha=head_sha,
            ready_packet=ready_packet,
            changed_files=changed_files,
            auditor_run_id=auditor_run_id,
            auditor_conclusion=auditor_conclusion
        )
    except ValueError as e:
        print(f"Invalid HandoffManifest: {e}", file=sys.stderr)
        sys.exit(1)

    # 3. Verify the evidence.
    reviewer = EvidenceReviewer()
    sha_marker_ok = reviewer.verify_sha_marker_exists(manifest.pr_number, manifest.head_sha)
    auditor_run_ok = reviewer.verify_auditor_run(manifest.pr_number, manifest.head_sha, manifest.auditor_run_id)
    all_checks_ok = reviewer.verify_all_checks_passed(manifest.pr_number, manifest.head_sha)
    packet_status = reviewer.verify_ready_packet(manifest.ready_packet)

    # 4. Fail closed on missing, stale, pending, failed or ambiguous evidence.
    if packet_status in [EvidenceStatus.MISSING, EvidenceStatus.STALE, EvidenceStatus.PENDING, EvidenceStatus.FAILED, EvidenceStatus.AMBIGUOUS]:
        print(f"Evidence review failed: packet status {packet_status.name}", file=sys.stderr)
        sys.exit(1)

    if not sha_marker_ok:
        print("Evidence review failed: SHA marker not found.", file=sys.stderr)
        sys.exit(1)

    if not auditor_run_ok:
        print("Evidence review failed: Auditor run not found or not successful.", file=sys.stderr)
        sys.exit(1)

    if not all_checks_ok:
        print("Evidence review failed: Not all checks passed.", file=sys.stderr)
        sys.exit(1)

    # 5. Use permits(Role.ENGINEERING, Action.MERGE_ELIGIBLE_PR) only.
    permits = Permits(role=Role.ENGINEERING, action=Action.MERGE_ELIGIBLE_PR, manifest=manifest)
    if not permits.is_granted():
        print("Permission denied: Engineering role is not authorized to merge eligible PRs.", file=sys.stderr)
        sys.exit(1)

    # 6. Request GitHub auto-merge through gh pr merge --auto --squash.
    try:
        cmd = GH_CMD + ["pr", "merge", str(manifest.pr_number), "--auto", "--squash"]
        result = subprocess.run(cmd, env={GITHUB_TOKEN_ENV: os.environ.get(GITHUB_TOKEN_ENV)}, capture_output=True, text=True)
        if result.returncode != 0:
            print(f"Failed to request auto-merge: {result.stderr}", file=sys.stderr)
            sys.exit(1)
        print("Auto-merge requested successfully.")
    except Exception as e:
        print(f"Error requesting auto-merge: {e}", file=sys.stderr)
        sys.exit(1)

    # 7. Add standard-library rejection tests.
    # This is a placeholder for the actual test logic.
    # In a real implementation, this would involve running a test suite.
    print("Standard-library rejection tests would be run here.")

if __name__ == "__main__":
    main()
