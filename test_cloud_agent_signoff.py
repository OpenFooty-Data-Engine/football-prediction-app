"""Unit tests for explicit owner sign-off command parsing."""
import unittest
from scripts.cloud_agent import signoff_merge

class SignoffCommandTests(unittest.TestCase):
    def test_signoff_authorization_uses_comment_author_not_app_sender(self):
        event = {
            "sender": {"login": "chatgpt-codex-connector[bot]"},
            "comment": {"user": {"login": signoff_merge.OWNER}},
        }
        self.assertTrue(signoff_merge.is_owner_comment(event))
        event["comment"]["user"]["login"] = "untrusted-user"
        self.assertFalse(signoff_merge.is_owner_comment(event))

    def test_app_pr_signoff_binds_to_current_pr_and_exact_sha(self):
        self.assertEqual(signoff_merge.parse_command("/cloud-agent signoff merge " + "a"*40, "731"),
                         ("app", 731, "a"*40))

    def test_engine_pr_signoff_requires_explicit_target_number(self):
        self.assertEqual(signoff_merge.parse_command("/cloud-agent signoff merge engine 42 " + "b"*40, "731"),
                         ("engine", 42, "b"*40))

    def test_short_sha_and_non_numeric_engine_pr_are_rejected(self):
        for command in ("/cloud-agent signoff merge " + "d"*39,
                        "/cloud-agent signoff merge engine 0 " + "e"*40,
                        "/cloud-agent signoff merge engine x " + "f"*40):
            with self.assertRaises(ValueError):
                signoff_merge.parse_command(command, "731")

    def test_invalid_or_unbound_signoff_is_rejected(self):
        for command in ("/cloud-agent signoff merge latest",
                        "/cloud-agent signoff merge " + "A"*40,
                        "/cloud-agent signoff merge engine " + "c"*40):
            with self.assertRaises(ValueError):
                signoff_merge.parse_command(command, "731")

if __name__ == "__main__":
    unittest.main()
