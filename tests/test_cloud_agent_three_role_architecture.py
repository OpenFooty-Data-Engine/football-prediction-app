"""Contract tests for the staged three-role agent architecture.

These tests validate the documented design contract only. They deliberately do
not claim that independent role workflows or permission boundaries are deployed.
"""
from pathlib import Path
import unittest


DOC = Path(__file__).resolve().parents[1] / "docs" / "REMOTE_AI_AGENT_SETUP.md"


class ThreeRoleArchitectureContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = DOC.read_text(encoding="utf-8")
        cls.normalized = " ".join(cls.text.split())

    def test_all_three_roles_are_defined(self):
        for role in ("Engineering", "Independent auditor", "Evidence and owner-review"):
            with self.subTest(role=role):
                self.assertIn(f"**{role}**", self.text)

    def test_roles_require_distinct_enforced_execution_paths(self):
        self.assertIn("distinct validated command/entry point", self.text)
        self.assertIn("distinct concurrency group", self.text)
        self.assertIn("permission policy", self.text)
        self.assertIn("validated in code", self.text)

    def test_auditor_is_read_only_and_cannot_approve_or_merge(self):
        self.assertIn("read-only repository and workflow-log access", self.text)
        self.assertIn("cannot push commits, edit files, approve or merge PRs", self.normalized)

    def test_evidence_review_pauses_for_authenticated_owner_decision(self):
        self.assertIn("pauses at the owner-decision boundary", self.text)
        self.assertIn("separately authenticated owner action", self.text)
        self.assertIn("cannot manufacture, replay, or infer that authorization", self.text)

    def test_handoffs_are_sha_bound_and_idempotent(self):
        self.assertIn("immutable handoff manifests", self.text)
        self.assertIn("stale-SHA rejection", self.text)
        self.assertIn("Handoffs are idempotent", self.text)

    def test_free_tier_parallelism_is_bounded_and_fails_closed(self):
        self.assertIn("cap simultaneous model calls", self.text)
        self.assertIn("initial target:", self.text)
        self.assertIn("fail closed when quota is exhausted", self.text)
        self.assertIn("Do not enable paid overage or automatic billing", self.text)

    def test_terminal_notifications_and_owner_gate_are_explicit(self):
        self.assertIn("terminal notification", self.text)
        self.assertIn("Only a separately authenticated owner action", self.normalized)
        self.assertIn("SHA-bound owner-signoff process", self.text)

    def test_current_shared_pipeline_is_not_misrepresented_as_three_agents(self):
        self.assertIn("still a **single engineering pipeline**", self.text)
        self.assertIn("are **not operational yet**", self.text)
        self.assertIn("not proof of deployed role isolation", self.text)


if __name__ == "__main__":
    unittest.main()
