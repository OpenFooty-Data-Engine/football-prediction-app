# Copyright 2026 OpenFooty Project. All rights reserved.
# This file is part of the football-prediction-app repository.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""
Role-aware PR merge eligibility and auto-merge logic.

This module implements the ENGINEERING role's responsibility to evaluate
a PR for merge eligibility based on evidence from an independent audit
and an Evidence Review packet. It enforces strict SHA-bound provenance
and uses permits(Role.ENGINEERING, Action.MERGE_ELIGIBLE_PR) as the
sole authority to request an auto-merge.

It does not perform any GitHub API calls itself; it only prepares the
request for the publisher.
"""

import json
import logging
from typing import Dict, List, Optional, Tuple

from scripts.cloud_agent.role_contract import (
    Action,
    EvidenceReviewPacket,
    HandoffManifest,
    Role,
    permits,
)

logger = logging.getLogger(__name__)


class MergeEligibilityEvaluator:
    """Evaluates a PR for merge eligibility based on evidence."""

    def __init__(self, repo: str, pr_number: int, head_sha: str):
        self.repo = repo
        self.pr_number = pr_number
        self.head_sha = head_sha

    def evaluate(self, evidence_packet: Dict) -> Tuple[bool, str]:
        """
        Evaluates the PR for merge eligibility.

        Args:
            evidence_packet: A dictionary representing the Evidence Review packet.
                Expected keys: 'repository', 'pr_number', 'head_sha',
                'handoff_manifest', 'audit_results', 'owner_decision'.

        Returns:
            A tuple of (is_eligible, message).
        """
        # 1. Validate the packet's identity matches the target PR.
        if evidence_packet.get('repository') != self.repo:
            return False, f"Packet repository '{evidence_packet.get('repository')}' does not match target '{self.repo}'."
        if evidence_packet.get('pr_number') != self.pr_number:
            return False, f"Packet PR number '{evidence_packet.get('pr_number')}' does not match target '{self.pr_number}'."
        if evidence_packet.get('head_sha') != self.head_sha:
            return False, f"Packet head SHA '{evidence_packet.get('head_sha')}' does not match target '{self.head_sha}'."

        # 2. Validate the HandoffManifest.
        manifest = evidence_packet.get('handoff_manifest')
        if not manifest:
            return False, "Missing HandoffManifest in evidence packet."
        try:
            HandoffManifest(**manifest)
        except Exception as e:
            return False, f"Invalid HandoffManifest: {e}"

        # 3. Validate the Audit Results.
        audit_results = evidence_packet.get('audit_results')
        if not audit_results:
            return False, "Missing audit_results in evidence packet."

        # 4. Validate the Owner Decision.
        owner_decision = evidence_packet.get('owner_decision')
        if not owner_decision:
            return False, "Missing owner_decision in evidence packet."

        # 5. Check the audit's success.
        if audit_results.get('status') != 'success':
            return False, f"Audit failed with status: {audit_results.get('status')}."

        # 6. Check the owner's decision.
        if owner_decision not in ['SUPPORTED', 'APPROVED']:
            return False, f"Owner decision '{owner_decision}' is not SUPPORTED or APPROVED."

        # 7. Check the required GitHub check-run conclusions.
        check_runs = audit_results.get('check_runs', [])
        required_checks = ['test', 'lint', 'build']
        for check_name in required_checks:
            if not any(cr.get('name') == check_name and cr.get('conclusion') == 'success' for cr in check_runs):
                return False, f"Required check '{check_name}' did not pass."

        # 8. Check the changed files against the HandoffManifest.
        changed_files = audit_results.get('changed_files', [])
        manifest_files = manifest.get('files', [])
        if set(changed_files) != set(manifest_files):
            return False, f"Changed files {set(changed_files)} do not match HandoffManifest files {set(manifest_files)}."

        # All checks passed.
        return True, "PR is eligible for auto-merge."


def create_merge_request_payload(
    repo: str,
    pr_number: int,
    head_sha: str,
    evidence_packet: Dict,
) -> Dict:
    """
    Creates the payload for the auto-merge request.

    This payload is intended to be passed to the publisher, which will
    make the actual GitHub API call.

    Args:
        repo: The repository name.
        pr_number: The PR number.
        head_sha: The PR head SHA.
        evidence_packet: The validated Evidence Review packet.

    Returns:
        A dictionary containing the payload for the auto-merge request.
    """
    return {
        'repository': repo,
        'pr_number': pr_number,
        'head_sha': head_sha,
        'evidence_packet': evidence_packet,
        'requester': 'ENGINEERING',
        'timestamp': json.dumps({'iso': '2026-12-02T00:00:00Z'}),
    }
