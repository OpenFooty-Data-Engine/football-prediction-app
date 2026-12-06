"""Regression guards for the Evidence Review workflow handoff.

These tests pin the workflow's terminal-state contract: NOT READY and closed PR
paths must stop before auditor polling or merge dispatch; READY must remain
exact-SHA-bound and revalidated immediately before dispatch.
"""
from pathlib import Path
import unittest

WORKFLOW = Path(__file__).parents[1] / ".github" / "workflows" / "agent-evidence-review.yml"


class EvidenceReviewWorkflowHandoffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = WORKFLOW.read_text(encoding="utf-8")
        cls.script = cls.text.split("          script: |", 1)[1]

    def test_evidence_review_runs_after_auditor_and_python_tests(self):
        self.assertIn(
            "workflows: ['Agent Role - Independent Auditor', 'Python tests']",
            self.text,
        )

    def test_workflow_run_resolves_current_pr_by_head_branch(self):
        self.assertIn("group: agent-evidence-${{ github.event.workflow_run.head_branch }}", self.text)
        self.assertIn("HEAD_BRANCH: ${{ github.event.workflow_run.head_branch }}", self.text)
        self.assertIn("TARGET_HEAD_BRANCH: ${{ github.event.workflow_run.head_branch }}", self.text)
        self.assertIn('head: owner + ":" + branch', self.script)
        self.assertIn("const sha = pr.head?.sha", self.script)

    def test_closed_or_merged_pr_is_a_successful_terminal_skip(self):
        self.assertIn('if (pr.state !== "open")', self.script)
        self.assertIn('pr.merged_at ? "merged" : "closed"', self.script)
        self.assertIn("no approval polling or merge dispatch", self.script)

    def test_exactly_one_open_pr_must_match_repository_and_branch(self):
        self.assertIn('head: owner + ":" + branch', self.script)
        self.assertIn("pr.head?.ref === branch", self.script)
        self.assertIn('pr.base?.repo?.full_name === owner + "/" + repo', self.script)
        self.assertIn('pr.head?.repo?.full_name === owner + "/" + repo', self.script)
        self.assertIn("candidates.length > 1", self.script)
        self.assertIn("candidates.length === 0", self.script)

    def test_missing_or_duplicate_packets_fail_closed(self):
        self.assertIn("packets.length !== 1", self.script)
        self.assertIn("Expected exactly one SHA-bound evidence packet", self.script)

    def test_packet_must_bind_exact_pr_and_sha(self):
        self.assertIn('"PR: #" + pr.number', self.script)
        self.assertIn('"Exact head SHA: " + sha', self.script)
        self.assertIn("markerCount === 1", self.script)
        self.assertIn("statusLines.length !== 1", self.script)
        self.assertIn("Evidence packet marker or PR/SHA identity is duplicated", self.script)

    def test_not_ready_is_terminal_before_auditor_or_merge_gate(self):
        not_ready = self.script.index("if (notReadyStatus)")
        auditor_poll = self.script.index("for (let attempt = 0; attempt < 36; attempt++)")
        dispatch = self.script.index("createWorkflowDispatch")
        self.assertLess(not_ready, auditor_poll)
        self.assertLess(not_ready, dispatch)
        self.assertIn("final READY marker, auditor polling, and merge dispatch skipped", self.script)

    def test_only_exact_ready_status_can_continue(self):
        self.assertIn("Status: READY FOR HUMAN REVIEW ONLY — not approval or merge authorization", self.script)
        self.assertIn("if (packetStatus !== readyStatus)", self.script)
        self.assertIn("unknown or malformed status", self.script)

    def test_final_dispatch_revalidates_open_state_and_exact_sha(self):
        fresh = self.script.index("const freshPr = await github.rest.pulls.get")
        dispatch = self.script.index("createWorkflowDispatch")
        self.assertLess(fresh, dispatch)
        self.assertIn('freshPr.data.state !== "open"', self.script)
        self.assertIn("freshPr.data.head?.sha !== sha", self.script)

    def test_existing_auditor_approval_gate_is_preserved(self):
        self.assertIn('review.user?.login === auditorLogin', self.script)
        self.assertIn('review.state === "APPROVED"', self.script)
        self.assertIn("review.commit_id === sha", self.script)
        self.assertIn("if (!auditorApproved)", self.script)


if __name__ == "__main__":
    unittest.main()
