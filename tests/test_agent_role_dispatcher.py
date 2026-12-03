import unittest
from scripts.agent_roles.role_dispatcher import permits

class TestRoleDispatcher(unittest.TestCase):
    def test_valid_permits(self):
        self.assertTrue(permits("engineering", "propose"))
        self.assertTrue(permits("auditor", "audit"))
        self.assertTrue(permits("evidence_review", "review"))
        self.assertTrue(permits("engineering", "notify"))

    def test_invalid_permits(self):
        # Engineering cannot audit
        self.assertFalse(permits("engineering", "audit"))
        # Auditor cannot propose
        self.assertFalse(permits("auditor", "propose"))

    def test_unknown_role_error(self):
        with self.assertRaisesRegex(ValueError, "Unknown role: hacker"):
            permits("hacker", "propose")

    def test_unknown_action_error(self):
        with self.assertRaisesRegex(ValueError, "Unknown action: destroy"):
            permits("engineering", "destroy")

    def test_combined_invalid_role_priority(self):
        # When both are invalid, role error should be raised first
        with self.assertRaisesRegex(ValueError, "Unknown role: hacker"):
            permits("hacker", "destroy")

    def test_combined_invalid_action_error(self):
        # When role is valid but action is invalid, action error is raised
        with self.assertRaisesRegex(ValueError, "Unknown action: destroy"):
            permits("engineering", "destroy")

if __name__ == "__main__":
    unittest.main()
