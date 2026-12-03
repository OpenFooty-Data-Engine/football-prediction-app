import unittest
from scripts.agent_roles.role_dispatcher import Role, Action, RoleContract, RoleDispatcher

class TestAgentRoleDispatcher(unittest.TestCase):
    def setUp(self):
        self.contract = RoleContract()
        self.dispatcher = RoleDispatcher(self.contract)
        self.context = {"id": "run_123", "repo": "football-prediction-app"}

    def test_auditor_cannot_propose(self):
        """Ensures the auditor cannot initiate a patch proposal (Requirement: Line 104 failure fix)."""
        result = self.dispatcher.dispatch_action(
            Role.AUDITOR, 
            Action.PROPOSE_PATCH, 
            self.context
        )
        self.assertEqual(result["status"], "REJECTED")
        self.assertIn("does not have permission", result["reason"])

    def test_auditor_denial_for_all_mutations(self):
        """Verify auditor is strictly read-only for all mutation actions."""
        mutations = [Action.PROPOSE_PATCH, Action.PUBLISH_PR, Action.APPROVE_PR, Action.MERGE_PR]
        for action in mutations:
            with self.subTest(action=action):
                result = self.dispatcher.dispatch_action(Role.AUDITOR, action, self.context)
                self.assertEqual(result["status"], "REJECTED", f"Auditor should not be able to {action.name}")

    def test_engineering_permissions(self):
        """Verify engineering can propose and publish as permitted by contract."""
        # Propose
        res_prop = self.dispatcher.dispatch_action(Role.ENGINEERING, Action.PROPOSE_PATCH, self.context)
        self.assertEqual(res_prop["status"], "ACCEPTED")
        
        # Publish
        res_pub = self.dispatcher.dispatch_action(Role.ENGINEERING, Action.PUBLISH_PR, self.context)
        self.assertEqual(res_pub["status"], "ACCEPTED")

        # Cannot Approve/Merge (Only Owner)
        res_app = self.dispatcher.dispatch_action(Role.ENGINEERING, Action.APPROVE_PR, self.context)
        self.assertEqual(res_app["status"], "REJECTED")

    def test_evidence_review_denial(self):
        """Verify evidence-review role cannot mutate code/state."""
        mutations = [Action.PROPOSE_PATCH, Action.PUBLISH_PR, Action.APPROVE_PR, Action.MERGE_PR]
        for action in mutations:
            with self.subTest(action=action):
                result = self.dispatcher.dispatch_action(Role.EVIDENCE_REVIEW, action, self.context)
                self.assertEqual(result["status"], "REJECTED")

    def test_owner_full_authority(self):
        """Verify owner can perform all actions including merge."""
        actions = [Action.PROPOSE_PATCH, Action.PUBLISH_PR, Action.APPROVE_PR, Action.MERGE_PR, Action.READ_ONLY_INSPECT]
        for action in actions:
            with self.subTest(action=action):
                result = self.dispatcher.dispatch_action(Role.OWNER, action, self.context)
                self.assertEqual(result["status"], "ACCEPTED")

    def test_auditor_can_inspect(self):
        """Verify auditor can perform read-only inspection."""
        result = self.dispatcher.dispatch_action(Role.AUDITOR, Action.READ_ONLY_INSPECT, self.context)
        self.assertEqual(result["status"], "ACCEPTED")

if __name__ == "__main__":
    unittest.main()
