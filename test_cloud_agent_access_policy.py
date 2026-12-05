"""Regression tests for cloud-agent access-mode boundaries."""
import unittest
from scripts.cloud_agent.access_policy import parse_targets, safe_target, requires_owner_signoff
class AccessPolicyTests(unittest.TestCase):
    def test_project_mode_allows_source_tests_docs_config_and_ordinary_workflows(self):
        for path in ("app.py","src/providers/feed_adapter.py","tests/test_feed.py","docs/architecture.md","config/project_scope.json",".github/workflows/ci.yml"):
            self.assertTrue(safe_target("project",path),path)
    def test_project_mode_blocks_agent_security_and_generated_state(self):
        for path in (".github/workflows/cloud-ai-agent-pr-only.yml",".github/workflows/cloud-agent-owner-signoff.yml",".github/workflows/cloud-agent-owner-signoff.yaml","scripts/cloud_agent/access_policy.py","scripts/cloud_agent/poll_owner_commands.py",".env","config/provider_secret.json","data/fixtures.json","reports/run.json","requirements.txt","pyproject.toml","db/migrations/001.sql","output.csv"):
            self.assertFalse(safe_target("project",path),path)
    def test_workflow_patch_proposer_and_owner_poller_changes_require_owner_signoff(self):
        self.assertTrue(requires_owner_signoff(["app.py",".github/workflows/ci.yml"]))
        self.assertTrue(requires_owner_signoff(["scripts/cloud_agent/patch_agent.py"]))
        self.assertTrue(requires_owner_signoff(["scripts/cloud_agent/poll_owner_commands.py"]))
        self.assertFalse(requires_owner_signoff(["app.py","tests/test_app.py"]))
    def test_patch_proposer_is_the_only_agent_script_project_mode_can_target(self):
        self.assertTrue(safe_target("project","scripts/cloud_agent/patch_agent.py"))
        self.assertFalse(safe_target("test_only","scripts/cloud_agent/patch_agent.py"))
        self.assertFalse(safe_target("project","scripts/cloud_agent/access_policy.py"))
        self.assertTrue(safe_target("project","scripts/cloud_agent/auto_merge_pr.py"))
        self.assertTrue(requires_owner_signoff(["scripts/cloud_agent/auto_merge_pr.py"]))
    def test_retry_supervisor_and_context_helpers_require_owner_signoff(self):
        for path in (
            "scripts/retry_quota_detection.py",
            "scripts/fetch_agent_retry_context.py",
            "scripts/retry_run_logs.py",
        ):
            self.assertTrue(safe_target("project", path), path)
            self.assertTrue(requires_owner_signoff([path]), path)
    def test_verification_reports_require_owner_signoff_but_general_docs_do_not(self):
        self.assertTrue(requires_owner_signoff(["docs/verification/audit.md"]))
        self.assertTrue(safe_target("project", "docs/verification/audit.md"))
        self.assertFalse(requires_owner_signoff(["docs/architecture.md"]))
    def test_agent_review_and_merge_control_plane_changes_require_owner_signoff(self):
        for path in (
            "scripts/agent_roles/pr_review.py",
            "scripts/agent_roles/merge_eligible_pr.py",
        ):
            self.assertTrue(safe_target("project", path), path)
            self.assertTrue(requires_owner_signoff([path]), path)
    def test_test_only_remains_narrow(self):
        self.assertTrue(safe_target("test_only","test_example.py"))
        self.assertFalse(safe_target("test_only","engine.py"))
        self.assertFalse(safe_target("test_only","src/engine.py"))
    def test_duplicate_and_count_limits_fail_closed(self):
        with self.assertRaises(ValueError): parse_targets("test_a.py,test_a.py","test_only")
        with self.assertRaises(ValueError): parse_targets(",".join(f"src/module_{i}.py" for i in range(16)),"project")
if __name__=="__main__": unittest.main()
