import unittest
from scripts.cloud_agent.signoff_merge import BOOTSTRAP_PATHS, is_bootstrap_pr, is_manual_agent_pr

class SignoffEligibilityTests(unittest.TestCase):
    def test_exact_sha_owner_command_eligibility_requires_agent_branch(self):
        marker='Owner sign-off eligibility: exact-SHA owner command.'
        self.assertTrue(is_manual_agent_pr({'head':{'ref':'agent/review-workflows'},'body':marker}))
        self.assertTrue(is_manual_agent_pr({'head':{'ref':'monitor/project-progress-30m'},'body':marker}))
        self.assertFalse(is_manual_agent_pr({'head':{'ref':'feature/review-workflows'},'body':marker}))
        self.assertFalse(is_manual_agent_pr({'head':{'ref':'agent/review-workflows'},'body':'no marker'}))

    def test_bootstrap_allowlist_is_exact(self):
        pr={'number':739,'head':{'ref':'agent/role-control-plane-bootstrap'},'title':'feat: activate isolated auditor and evidence workflows','body':'One-time signoff gate bootstrap.'}
        self.assertTrue(is_bootstrap_pr(pr, list(BOOTSTRAP_PATHS)))
        self.assertFalse(is_bootstrap_pr(pr, list(BOOTSTRAP_PATHS)+['unexpected.py']))
        wrong_pr=dict(pr, number=740)
        self.assertFalse(is_bootstrap_pr(wrong_pr, list(BOOTSTRAP_PATHS)))

if __name__=='__main__': unittest.main()
