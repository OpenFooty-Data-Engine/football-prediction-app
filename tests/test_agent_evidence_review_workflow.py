"""Regression guards for the Evidence Review workflow handoff."""
from pathlib import Path
import unittest

ROOT = Path(__file__).parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "agent-evidence-review.yml"
AUDITOR_WORKFLOW = ROOT / ".github" / "workflows" / "agent-independent-auditor.yml"


class EvidenceReviewWorkflowHandoffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = WORKFLOW.read_text(encoding="utf-8")
        cls.auditor_text = AUDITOR_WORKFLOW.read_text(encoding="utf-8")
        cls.script = cls.text.split("          script: |", 1)[1]

    def test_independent_auditor_runs_directly_on_pull_requests_only(self):
        trigger = self.auditor_text.split("permissions:", 1)[0]
        self.assertIn("pull_request:", trigger)
        self.assertNotIn("workflow_run:", trigger)
        self.assertIn("github.event.pull_request.head.sha", self.auditor_text)
        self.assertIn("github.event.pull_request.number", self.auditor_text)

    def test_evidence_review_waits_only_for_independent_auditor(self):
        trigger = self.text.split("permissions:", 1)[0]
        self.assertIn("workflows: ['Agent Role - Independent Auditor']", trigger)
        self.assertNotIn("Python tests", trigger)
        self.assertIn("types: [completed]", trigger)

    def test_evidence_review_requires_pull_request_auditor_event(self):
        self.assertIn(
            "github.event.workflow_run.event == 'pull_request'",
            self.text,
        )
        self.assertIn(
            "github.event.workflow_run.name == 'Agent Role - Independent Auditor'",
            self.text,
        )

    def test_closed_or_merged_pr_is_a_successful_terminal_skip(self):
        self.assertIn('if (pr.state !== "open")', self.script)
        self.assertIn('pr.merged_at ? "merged" : "closed"', self.script)
        self.assertIn("no approval polling or merge dispatch", self.script)

    def test_exactly_one_pr_must_match_repository_and_sha(self):
        self.assertIn("pr.head?.sha === sha", self.script)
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
