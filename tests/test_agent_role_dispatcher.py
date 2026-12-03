"""Tests for the thin adapter over the trusted role contract."""

import unittest
from unittest.mock import patch

from scripts.agent_roles import role_dispatcher
from scripts.cloud_agent.role_contract import Action, Role


class RoleDispatcherTests(unittest.TestCase):
    def test_allowed_action_uses_trusted_policy(self):
        self.assertTrue(role_dispatcher.permits(Role.ENGINEERING, Action.PROPOSE_PATCH))

    def test_disallowed_action_uses_trusted_policy(self):
        self.assertFalse(role_dispatcher.permits(Role.AUDITOR, Action.PROPOSE_PATCH))

    def test_string_values_are_normalized(self):
        self.assertTrue(role_dispatcher.permits("engineering", "propose_patch"))

    def test_unknown_role_raises_value_error(self):
        with self.assertRaisesRegex(ValueError, "Unknown role: hacker"):
            role_dispatcher.permits("hacker", "propose_patch")

    def test_unknown_action_raises_value_error(self):
        with self.assertRaisesRegex(ValueError, "Unknown action: destroy"):
            role_dispatcher.permits("engineering", "destroy")

    def test_role_error_has_priority_when_both_values_are_invalid(self):
        with self.assertRaisesRegex(ValueError, "Unknown role: hacker"):
            role_dispatcher.permits("hacker", "destroy")

    def test_non_string_invalid_values_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "Unknown role"):
            role_dispatcher.permits(None, "propose_patch")
        with self.assertRaisesRegex(ValueError, "Unknown action"):
            role_dispatcher.permits("engineering", None)

    def test_trusted_permits_is_the_only_authorization_source(self):
        with patch.object(role_dispatcher, "_trusted_permits", return_value=True) as trusted:
            self.assertTrue(role_dispatcher.permits("engineering", "propose_patch"))
        trusted.assert_called_once_with(Role.ENGINEERING, Action.PROPOSE_PATCH)


if __name__ == "__main__":
    unittest.main()
