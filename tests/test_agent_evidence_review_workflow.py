"""Regression guards for the Evidence Review workflow handoff.

These tests pin the workflow's terminal-state contract: NOT READY and closed PR
paths must stop before auditor polling or merge dispatch; READY remains bound
to the exact PR number and reviewed head SHA.
"""
from pathlib import Path
import unittest

WORKFLOW = Path(__file__).parents[1] / ".github" / "workflows" / "agent-evidence-review.yml"
ROLE_SCRIPT = Path(__file__).parents[1] / "scripts" / "agent_roles" / "pr_review.py"


class EvidenceReviewWorkflowHandoffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = WORKFLOW.read_text(encoding="utf-8")
        cls.script = cls.text.split("          script: |", 1)[1]
        cls.role_script = ROLE_SCRIPT.read_text(encoding="utf-8")

    def test_evidence_review_runs_only_after_auditor_completion(self):
        self.assertIn(
            "workflows: ['Agent Role - Independent Auditor', 'Python tests']",
            self.text,
        )
        self.assertIn(
            "github.event.workflow_run.name == 'Agent Role - Independent Auditor' && github.event.workflow_run.event == 'workflow_run'",
            self.text,
        )
        self.assertIn("id: review", self.text)

    def test_auditor_runs_only_after_successful_python_tests(self):
        auditor_workflow = Path(__file__).parents[1] / ".github" / "workflows" / "agent-independent-auditor.yml"
        text = auditor_workflow.read_text(encoding="utf-8")
        self.assertNotIn("pull_request:", text)
        self.assertIn("workflows: ['Python tests']", text)
        self.assertIn("github.event.workflow_run.conclusion == 'success'", text)

    def test_failed_python_tests_do_not_wait_for_a_nonexistent_auditor(self):
        self.assertIn("trigger_workflow == 'Python tests'", self.role_script)
        self.assertIn("event_conclusion != 'success'", self.role_script)
        self.assertIn("NOT READY — Python tests did not succeed", self.role_script)

    def test_workflow_run_resolves_current_pr_by_head_branch(self):
        expected_branch = "HEAD_BRANCH: " + chr(36) + "{{ github.event.workflow_run.head_branch }}"
        self.assertIn(expected_branch, self.text)
        self.assertIn("current_pr=resolve_open_pr_for_branch(branch)", self.role_script)
        self.assertIn("if current_pr is None:", self.role_script)
        self.assertIn("if event_sha and sha != event_sha:", self.role_script)
        self.assertIn("workflow event is stale", self.role_script)

    def test_closed_or_merged_pr_is_a_successful_terminal_skip(self):
        self.assertIn('if (pr.state !== "open")', self.script)
        self.assertIn('pr.merged_at ? "merged" : "closed"', self.script)
        self.assertIn("no approval polling or merge dispatch", self.script)

    def test_exactly_one_pr_must_match_repository_and_sha(self):
        expected_sha = "TARGET_HEAD_SHA: " + chr(36) + "{{ steps.review.outputs.head_sha }}"
        expected_pr = "TARGET_PR_NUMBER: " + chr(36) + "{{ steps.review.outputs.pr_number }}"
        self.assertIn(expected_sha, self.text)
        self.assertIn(expected_pr, self.text)
        self.assertIn("github.rest.pulls.get", self.script)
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
