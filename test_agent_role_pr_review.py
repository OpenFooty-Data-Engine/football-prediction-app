import unittest
from unittest.mock import patch
from scripts.agent_roles.pr_review import (
    approval_eligibility_findings, changed_path_findings, check_state, secret_findings,
    resolve_audit_conclusion, resolve_pr_number,
)

class RoleReviewTests(unittest.TestCase):
    def test_control_plane_paths_are_flagged(self):
        findings=changed_path_findings(['.github/workflows/cloud-ai-agent-pr-only.yml','scripts/cloud_agent/access_policy.py'])
        self.assertEqual(len(findings),2)
    def test_sensitive_paths_are_flagged(self):
        self.assertEqual(len(changed_path_findings(['data/catalog.csv','scripts/provider/collector.py'])),2)
    def test_auditor_control_plane_cannot_self_approve(self):
        findings=changed_path_findings(['scripts/agent_roles/pr_review.py','.github/workflows/agent-independent-auditor.yml'])
        self.assertEqual(len(findings),2)
    def test_approval_rejects_forks_drafts_and_auditor_self_authored_prs(self):
        base={'state':'open','draft':False,'base':{'repo':{'full_name':'OpenFooty-Data-Engine/football-prediction-app'}},'head':{'repo':{'full_name':'OpenFooty-Data-Engine/football-prediction-app'}},'user':{'login':'contributor'}}
        self.assertEqual(approval_eligibility_findings(base,'openfooty-independent-auditor'),[])
        fork={**base,'head':{'repo':{'full_name':'external/fork'}}}
        self.assertTrue(approval_eligibility_findings(fork,'openfooty-independent-auditor'))
        draft={**base,'draft':True}
        self.assertTrue(approval_eligibility_findings(draft,'openfooty-independent-auditor'))
        self_pr={**base,'user':{'login':'openfooty-independent-auditor[bot]'}}
        self.assertTrue(approval_eligibility_findings(self_pr,'openfooty-independent-auditor'))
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

    def test_optional_blacksmith_proof_skip_does_not_block_ready_status(self):
        checks=[
            {'name':'Python 3.11 checks','status':'completed','conclusion':'success'},
            {'name':'Read-only PR audit','status':'completed','conclusion':'success'},
            {'name':'Proof','status':'completed','conclusion':'skipped'},
        ]
        state, labels=check_state(checks)
        self.assertEqual(state,'passed')
        self.assertNotIn('Proof: skipped',labels)

    def test_other_skipped_checks_remain_fail_closed(self):
        checks=[{'name':'Required validation','status':'completed','conclusion':'skipped'}]
        self.assertEqual(check_state(checks)[0],'failed')
    def test_auditor_completion_uses_its_own_conclusion(self):
        self.assertEqual(resolve_audit_conclusion(739,'a'*40,'Agent Role - Independent Auditor','success'),'success')

    def test_ci_completion_finds_auditor_from_exact_sha_check_run(self):
        sha='b'*40
        response={'check_runs':[{'name':'Read-only PR audit','status':'completed','conclusion':'success','id':22}]}
        with patch('scripts.agent_roles.pr_review.api',return_value=response) as request:
            self.assertEqual(resolve_audit_conclusion(740,sha,'Python tests','success'),'success')
        self.assertIn('/commits/'+sha+'/check-runs',request.call_args.args[1])

    def test_ci_completion_does_not_accept_missing_auditor_check(self):
        sha='c'*40
        response={'check_runs':[{'name':'Python 3.11 checks','status':'completed','conclusion':'success','id':23}]}
        with patch('scripts.agent_roles.pr_review.api',return_value=response):
            self.assertEqual(resolve_audit_conclusion(740,sha,'Python tests','success'),'missing')

    def test_resolve_pr_number_uses_exact_head_sha_and_base_repository(self):
        sha='e'*40
        response=[
            {'number':740,'head':{'sha':sha},'base':{'repo':{'full_name':'OpenFooty-Data-Engine/football-prediction-app'}}},
            {'number':741,'head':{'sha':'f'*40},'base':{'repo':{'full_name':'OpenFooty-Data-Engine/football-prediction-app'}}},
            {'number':742,'head':{'sha':sha},'base':{'repo':{'full_name':'attacker/other-repo'}}},
        ]
        with patch('scripts.agent_roles.pr_review.api',return_value=response) as request:
            self.assertEqual(resolve_pr_number(sha),740)
        self.assertIn('/commits/'+sha+'/pulls',request.call_args.args[1])

    def test_resolve_pr_number_rejects_ambiguous_associations(self):
        sha='1'*40
        response=[
            {'number':740,'head':{'sha':sha},'base':{'repo':{'full_name':'OpenFooty-Data-Engine/football-prediction-app'}}},
            {'number':743,'head':{'sha':sha},'base':{'repo':{'full_name':'OpenFooty-Data-Engine/football-prediction-app'}}},
        ]
        with patch('scripts.agent_roles.pr_review.api',return_value=response):
            with self.assertRaises(RuntimeError):
                resolve_pr_number(sha)

if __name__=='__main__': unittest.main()
