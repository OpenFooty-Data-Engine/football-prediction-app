"""Pin the GitHub workflow inventory so trigger changes are deliberate.

The workflows were reviewed once for overlap; this test keeps the review honest
instead of letting a new or retriggered workflow slip in unnoticed.
"""
from __future__ import annotations

import unittest
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"

EVENTS = (
    "push",
    "pull_request",
    "schedule",
    "workflow_run",
    "issue_comment",
    "workflow_dispatch",
)

# Reviewed 2026-12-15: every workflow, with its first-level trigger keys.
INVENTORY = {
    "agent-eligible-auto-merge.yml": {"workflow_dispatch"},
    "agent-evidence-review.yml": {"workflow_run"},
    "agent-independent-auditor.yml": {"pull_request"},
    "agent-lineup-qa.yml": {"workflow_run"},
    "ai-provider-live-smoke.yml": {"workflow_dispatch"},
    "ai-provider-runtime-smoke.yml": {"workflow_dispatch"},
    "autonomous-development.yml": {"schedule", "workflow_dispatch"},
    "cloud-agent-auto-retry.yml": {"workflow_run"},
    "cloud-agent-owner-signoff.yml": {"issue_comment"},
    "cloud-ai-agent-connectivity.yml": {"workflow_dispatch"},
    "cloud-ai-agent-pr-only.yml": {"issue_comment", "schedule", "workflow_dispatch"},
    "cloud-ai-agent-readonly.yml": {"workflow_dispatch"},
    "cloud-ai-agent-runner-probe.yml": {"workflow_dispatch"},
    "engine-readiness-bridge.yml": {"push", "workflow_dispatch"},
    "prediction-ledger-integrity-monitor.yml": {"schedule", "workflow_dispatch"},
    "project-progress-monitor.yml": {"push", "schedule", "workflow_dispatch"},
    "security-scan.yml": {"pull_request", "push", "schedule", "workflow_dispatch"},
    "shared-agent-runtime-contract.yml": {"pull_request"},
    "streamlit-deployment-verification.yml": {
        "schedule",
        "workflow_dispatch",
        "workflow_run",
    },
    "tests.yml": {"pull_request", "push"},
    "scheduled-prediction-jobs.yml": {"workflow_dispatch"},  # WS3 opt-in; schedule commented
}

# Dispatch-only operations tools: a human starts them on purpose.
MANUAL_ONLY = {
    "agent-eligible-auto-merge.yml",
    "ai-provider-live-smoke.yml",
    "ai-provider-runtime-smoke.yml",
    "cloud-ai-agent-connectivity.yml",
    "cloud-ai-agent-readonly.yml",
    "cloud-ai-agent-runner-probe.yml",
    "scheduled-prediction-jobs.yml",  # WS3 opt-in scheduled prediction job
}

# One implementation, two roles: the workflow sets ROLE_MODE and nothing else differs.
SHARED_REVIEW_SCRIPT = "scripts/agent_roles/pr_review.py"


def _on_block(text: str) -> list[str] | None:
    lines = text.splitlines()
    try:
        start = next(index for index, line in enumerate(lines) if line.rstrip() == "on:")
    except StopIteration:
        return None
    block: list[str] = []
    for line in lines[start + 1 :]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line.startswith((" ", "\t")):
            break
        block.append(line)
    return block


def triggers(name: str) -> set[str]:
    """First-level keys under ``on:``; nested keys such as ``inputs`` are skipped."""
    block = _on_block((WORKFLOWS / name).read_text(encoding="utf-8"))
    if not block:
        return set()
    indent = min(len(line) - len(line.lstrip()) for line in block)
    return {
        line.strip()[:-1]
        for line in block
        if len(line) - len(line.lstrip()) == indent and line.strip().endswith(":")
    }


def workflow_names() -> set[str]:
    return {path.name for path in WORKFLOWS.glob("*.yml")}


class WorkflowInventoryTests(unittest.TestCase):
    def test_the_directory_matches_the_reviewed_inventory(self):
        self.assertEqual(workflow_names(), set(INVENTORY))

    def test_every_workflow_declares_a_known_trigger(self):
        for name, expected in INVENTORY.items():
            with self.subTest(workflow=name):
                found = triggers(name)
                self.assertEqual(found, expected)
                self.assertTrue(found, msg=f"{name} declares no trigger")
                self.assertTrue(found <= set(EVENTS), msg=f"{name}: {found - set(EVENTS)}")

    def test_every_workflow_declares_a_unique_name(self):
        names = {}
        for name in workflow_names():
            text = (WORKFLOWS / name).read_text(encoding="utf-8")
            declared = next(
                line.split(":", 1)[1].strip()
                for line in text.splitlines()
                if line.startswith("name:")
            )
            self.assertNotIn(declared, names, msg=f"{name} repeats {names.get(declared)}")
            names[declared] = name

    def test_only_the_reviewed_operations_tools_are_dispatch_only(self):
        manual = {name for name in workflow_names() if triggers(name) == {"workflow_dispatch"}}

        self.assertEqual(manual, MANUAL_ONLY)

    def test_the_two_review_roles_share_one_implementation(self):
        evidence = (WORKFLOWS / "agent-evidence-review.yml").read_text(encoding="utf-8")
        auditor = (WORKFLOWS / "agent-independent-auditor.yml").read_text(encoding="utf-8")

        for text in (evidence, auditor):
            self.assertIn(SHARED_REVIEW_SCRIPT, text)
        self.assertIn("ROLE_MODE: evidence", evidence)
        self.assertIn("ROLE_MODE: auditor", auditor)


if __name__ == "__main__":
    unittest.main()
