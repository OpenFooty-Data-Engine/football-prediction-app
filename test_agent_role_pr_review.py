import unittest
from unittest.mock import patch
from scripts.agent_roles.pr_review import changed_path_findings, check_state, secret_findings, resolve_audit_conclusion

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
    def test_auditor_completion_uses_its_own_conclusion(self):
        self.assertEqual(resolve_audit_conclusion(739,'a'*40,'Agent Role - Independent Auditor','success'),'success')
    def test_ci_completion_looks_up_auditor_for_same_sha(self):
        response={'workflow_runs':[{'name':'Agent Role - Independent Auditor','event':'pull_request','pull_requests':[{'number':739}],'run_number':2,'conclusion':'success'}]}
        with patch('scripts.agent_roles.pr_review.api',return_value=response) as request:
            self.assertEqual(resolve_audit_conclusion(739,'b'*40,'Python tests','success'),'success')
        self.assertIn('b'*40,request.call_args.args[1])

    def test_ci_completion_does_not_reuse_auditor_from_another_pr(self):
        response={'workflow_runs':[{'name':'Agent Role - Independent Auditor','event':'pull_request','pull_requests':[{'number':738}],'run_number':3,'conclusion':'success'}]}
        with patch('scripts.agent_roles.pr_review.api',return_value=response):
            self.assertEqual(resolve_audit_conclusion(739,'c'*40,'Python tests','success'),'missing')

if __name__=='__main__': unittest.main()
