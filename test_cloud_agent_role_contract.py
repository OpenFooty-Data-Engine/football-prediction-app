"""Tests for fail-closed three-role capabilities and SHA-bound handoffs."""
import unittest
from dataclasses import FrozenInstanceError

from scripts.cloud_agent.role_contract import (
    Action, HandoffManifest, Role, permits,
)


class RoleCapabilityTests(unittest.TestCase):
    def test_auditor_is_read_only_and_can_only_write_its_report(self):
        self.assertTrue(permits(Role.AUDITOR, Action.READ_REPOSITORY))
        self.assertTrue(permits(Role.AUDITOR, Action.READ_WORKFLOW_LOGS))
        self.assertTrue(permits(Role.AUDITOR, Action.WRITE_REVIEW_REPORT))
        self.assertTrue(permits(Role.AUDITOR, Action.APPROVE_PR))
        for action in (Action.PROPOSE_PATCH, Action.PUBLISH_PR,
                       Action.PREPARE_DECISION_PACKET,
                       Action.MERGE_PR, Action.MERGE_ELIGIBLE_PR, Action.CHANGE_CONTROL_PLANE):
            self.assertFalse(permits(Role.AUDITOR, action))

    def test_evidence_review_cannot_edit_or_approve(self):
        self.assertTrue(permits(Role.EVIDENCE_REVIEW, Action.PREPARE_DECISION_PACKET))
        for action in (Action.PROPOSE_PATCH, Action.PUBLISH_PR,
                       Action.WRITE_REVIEW_REPORT, Action.APPROVE_PR,
                       Action.MERGE_PR, Action.MERGE_ELIGIBLE_PR, Action.CHANGE_CONTROL_PLANE):
            self.assertFalse(permits(Role.EVIDENCE_REVIEW, action))

    def test_engineering_cannot_approve_merge_or_change_control_plane(self):
        self.assertTrue(permits(Role.ENGINEERING, Action.PROPOSE_PATCH))
        self.assertTrue(permits(Role.ENGINEERING, Action.PUBLISH_PR))
        self.assertTrue(permits(Role.ENGINEERING, Action.MERGE_ELIGIBLE_PR))
        for action in (Action.APPROVE_PR, Action.MERGE_PR, Action.CHANGE_CONTROL_PLANE):
            self.assertFalse(permits(Role.ENGINEERING, action))

    def test_unknown_roles_and_actions_fail_closed(self):
        self.assertFalse(permits("owner", Action.MERGE_PR))
        self.assertFalse(permits("auditor", "merge_everything"))

    def test_manifest_is_bound_to_exact_repository_pr_sha_and_files(self):
        sha = "a" * 40
        manifest = HandoffManifest.create(
            "OpenFooty-Data-Engine/football-prediction-app", 42, sha,
            ("app.py", "tests/test_app.py"),
        )
        self.assertTrue(manifest.matches_snapshot(sha, ("app.py", "tests/test_app.py")))
        self.assertFalse(manifest.matches_snapshot("b" * 40, ("app.py", "tests/test_app.py")))
        self.assertFalse(manifest.matches_snapshot(sha, ("app.py",)))
        with self.assertRaises(FrozenInstanceError):
            manifest.head_sha = "b" * 40

    def test_invalid_manifest_inputs_are_rejected(self):
        valid_repo = "OpenFooty-Data-Engine/football-prediction-app"
        with self.assertRaises(ValueError):
            HandoffManifest.create("attacker/repo", 1, "a" * 40, ("app.py",))
        with self.assertRaises(ValueError):
            HandoffManifest.create(valid_repo, 0, "a" * 40, ("app.py",))
        with self.assertRaises(ValueError):
            HandoffManifest.create(valid_repo, 1, "short", ("app.py",))
        with self.assertRaises(ValueError):
            HandoffManifest.create(valid_repo, 1, "a" * 40, ("app.py", "app.py"))
        with self.assertRaises(ValueError):
            HandoffManifest.create(valid_repo, 1, "a" * 40, ())


if __name__ == "__main__":
    unittest.main()
