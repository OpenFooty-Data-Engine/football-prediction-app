from pathlib import Path
import unittest


class TestLayer2AuditArtifactArchivalWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        cls.workflow = (
            root / ".github" / "workflows" / "layer2-real-history-parity-audit.yml"
        ).read_text(encoding="utf-8")

    def test_workflow_is_read_only_and_does_not_push_to_main(self):
        self.assertIn("permissions:\n  contents: read", self.workflow)
        self.assertNotIn("git push", self.workflow)
        self.assertNotIn("contents: write", self.workflow)

    def test_report_is_validated_and_preserved_as_a_required_artifact(self):
        self.assertIn("python layer2_real_history_parity_audit.py", self.workflow)
        self.assertIn(
            "python -m json.tool reports/layer2_real_history_parity/latest.json",
            self.workflow,
        )
        self.assertIn("actions/upload-artifact@v4", self.workflow)
        self.assertIn("reports/layer2_real_history_parity/", self.workflow)
        self.assertIn("if-no-files-found: warn", self.workflow)
        self.assertIn("if: always()", self.workflow)
        self.assertIn("retention-days: 90", self.workflow)
        self.assertIn("id: audit", self.workflow)
        self.assertIn("Preserve incomplete audit status", self.workflow)
        self.assertIn("steps.audit.outputs.exit_code != '0'", self.workflow)

    def test_artifact_identity_is_unique_per_workflow_attempt(self):
        self.assertIn("${{ github.run_id }}", self.workflow)
        self.assertIn("${{ github.run_attempt }}", self.workflow)

    def test_audit_remains_manually_dispatchable_and_secret_is_not_printed(self):
        self.assertIn("workflow_dispatch:", self.workflow)
        self.assertIn("PROVIDER_DATABASE_URL: ${{ secrets.PROVIDER_DATABASE_URL }}", self.workflow)
        self.assertNotIn('echo "$PROVIDER_DATABASE_URL"', self.workflow)

    def test_workflow_does_not_introduce_a_fixture_count_cap(self):
        self.assertNotIn("fixture_limit", self.workflow)
        self.assertNotRegex(self.workflow, r"\bLIMIT\s+\d+\b")


if __name__ == "__main__":
    unittest.main()
