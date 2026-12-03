import unittest
from scripts.agent_roles.pr_review import changed_path_findings, check_state, secret_findings

class RoleReviewTests(unittest.TestCase):
    def test_control_plane_paths_are_flagged(self):
        findings=changed_path_findings(['.github/workflows/cloud-ai-agent-pr-only.yml','scripts/cloud_agent/access_policy.py'])
        self.assertEqual(len(findings),2)
    def test_sensitive_paths_are_flagged(self):
        self.assertEqual(len(changed_path_findings(['data/catalog.csv','scripts/provider/collector.py'])),2)
    def test_ordinary_test_path_is_not_flagged(self):
        self.assertEqual(changed_path_findings(['tests/test_app.py']),[])
    def test_credential_patterns_are_detected(self):
        self.assertTrue(secret_findings(["+TOKEN = 'ghp_"+'A'*30+"'"]))
    def test_check_states_fail_closed(self):
        self.assertEqual(check_state([{'name':'test','status':'completed','conclusion':'success'}])[0],'passed')
        self.assertEqual(check_state([{'name':'test','status':'in_progress'}])[0],'pending')
        self.assertEqual(check_state([{'name':'test','status':'completed','conclusion':'failure'}])[0],'failed')
        self.assertEqual(check_state([])[0],'unknown')
    def test_role_workflow_checks_do_not_block_project_status(self):
        self.assertEqual(check_state([{'name':'Read-only PR audit','status':'in_progress'}])[0],'unknown')

if __name__=='__main__': unittest.main()
