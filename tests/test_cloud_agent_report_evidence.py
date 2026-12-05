"""Deterministic evidence validation for source-oriented agent audit reports."""
import unittest
from unittest.mock import patch

from scripts.cloud_agent import patch_agent

from scripts.cloud_agent.patch_agent import (
    InvalidModelResponse,
    validate_report_evidence,
)


class ReportEvidenceValidationTests(unittest.TestCase):
    def setUp(self):
        self.task = (
            "REPORT-ONLY source-code audit: inspect implementation and tests, "
            "cite exact line ranges and evidence"
        )
        self.targets = ["docs/verification/source_audit.md"]
        self.docs = [
            {
                "repo": "football-prediction-app",
                "path": "src/logic.py",
                "line_range": [10, 11],
                "content": "10: source_intent = bool(task)\n11: return source_intent",
            },
            {
                "repo": "football-prediction-app",
                "path": "tests/test_logic.py",
                "line_range": [20, 21],
                "content": "20: def test_source_intent():\n21:     self.assertTrue(source_intent)",
            },
        ]

    def result(self, report):
        return {
            "changes": [{
                "repo": "football-prediction-app",
                "path": self.targets[0],
                "content": report,
            }]
        }

    def valid_report(self):
        return (
            "## Findings\n"
            "- Source evidence\n"
            "- Evidence: \x60src/logic.py:10-11\x60\n"
            "  - Excerpt: \x60source_intent = bool(task)\x60\n"
            "- Test evidence\n"
            "- Evidence: \x60tests/test_logic.py:20-21\x60\n"
            "  - Excerpt: \x60self.assertTrue(source_intent)\x60\n"
        )

    def test_accepts_exact_source_and_test_excerpts(self):
        validate_report_evidence(
            self.result(self.valid_report()), self.task, self.targets, self.docs
        )

    def test_rejects_citation_outside_retrieved_line_range(self):
        report = self.valid_report().replace("src/logic.py:10-11", "src/logic.py:12-13")
        with self.assertRaisesRegex(InvalidModelResponse, "exceeds retrieved lines"):
            validate_report_evidence(self.result(report), self.task, self.targets, self.docs)

    def test_rejects_excerpt_that_does_not_match_source(self):
        report = self.valid_report().replace(
            "source_intent = bool(task)", "source_intent = fabricated(task)"
        )
        with self.assertRaisesRegex(InvalidModelResponse, "does not match"):
            validate_report_evidence(self.result(report), self.task, self.targets, self.docs)

    def test_requires_test_code_when_task_requests_tests(self):
        report = (
            "## Findings\n"
            "- Evidence: \x60src/logic.py:10-11\x60\n"
            "  - Excerpt: \x60source_intent = bool(task)\x60\n"
            "- Evidence: \x60src/logic.py:11-11\x60\n"
            "  - Excerpt: \x60return source_intent\x60\n"
        )
        with self.assertRaisesRegex(InvalidModelResponse, "test-code citation"):
            validate_report_evidence(self.result(report), self.task, self.targets, self.docs)

    def test_rejects_unresolved_placeholders(self):
        with self.assertRaisesRegex(InvalidModelResponse, "placeholder"):
            validate_report_evidence(
                self.result(self.valid_report() + "\nLine range TBD.\n"),
                self.task, self.targets, self.docs,
            )

    def test_rejects_markdown_as_implementation_evidence(self):
        report = self.valid_report().replace(
            "src/logic.py:10-11", "docs/PROGRESS_TRACKER.md:30-30"
        ).replace(
            "source_intent = bool(task)", "760 fixture observations were recorded"
        )
        docs = self.docs + [{
            "repo": "football-prediction-app",
            "path": "docs/PROGRESS_TRACKER.md",
            "line_range": [30, 30],
            "content": "30: 760 fixture observations were recorded",
        }]
        with self.assertRaisesRegex(InvalidModelResponse, "not an implementation-code file"):
            validate_report_evidence(self.result(report), self.task, self.targets, docs)

    def test_feedback_retry_repairs_invalid_evidence_once(self):
        invalid = self.result("## Findings\nNo verifiable evidence blocks.\n")
        valid = self.result(self.valid_report())
        with patch(
            "scripts.cloud_agent.patch_agent.call_model",
            side_effect=[invalid, valid],
        ) as model:
            result = patch_agent.call_model_with_report_evidence_retry(
                "account", "token", self.task, "app", "project",
                self.targets, self.docs,
            )
        self.assertEqual(result, valid)
        self.assertEqual(model.call_count, 2)
        self.assertIn("DETERMINISTIC EVIDENCE VALIDATION REJECTED", model.call_args_list[1].args[2])
        self.assertIn("at least two adjacent Evidence/Excerpt bullet pairs", model.call_args_list[1].args[2])

    def test_feedback_retry_is_bounded_to_one_correction(self):
        invalid = self.result("No evidence.")
        with patch(
            "scripts.cloud_agent.patch_agent.call_model",
            return_value=invalid,
        ) as model:
            with self.assertRaisesRegex(InvalidModelResponse, "at least two evidence blocks"):
                patch_agent.call_model_with_report_evidence_retry(
                    "account", "token", self.task, "app", "project",
                    self.targets, self.docs,
                )
        self.assertEqual(model.call_count, 2)

    def test_non_report_task_does_not_make_a_correction_call(self):
        result = self.result("General documentation without source citations.")
        with patch(
            "scripts.cloud_agent.patch_agent.call_model",
            return_value=result,
        ) as model:
            returned = patch_agent.call_model_with_report_evidence_retry(
                "account", "token", "Write an architecture note",
                "app", "project", self.targets, self.docs,
            )
        self.assertEqual(returned, result)
        model.assert_called_once()

    def test_non_report_tasks_keep_existing_documentation_flexibility(self):
        validate_report_evidence(
            self.result("A general architecture note without source citations."),
            "Write an architecture note",
            self.targets,
            self.docs,
        )


if __name__ == "__main__":
    unittest.main()
