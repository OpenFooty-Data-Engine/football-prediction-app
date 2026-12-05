# Agent Evidence Format Acceptance Report

## Findings

1. Source-intent detection is implemented in `scripts/cloud_agent/patch_agent.py` via the `mode == 'test_only'` scope restriction logic.
- Evidence: `scripts/cloud_agent/patch_agent.py:1181-1182`
- Excerpt: `if mode == 'test_only':
        scope = ('Only supplied Python test files may change. Tests must be deterministic/offline, never weaken '`

2. The test `test_source_intent_ranks_code_and_tests_above_markdown_docs` in `test_cloud_agent_patch_agent.py` verifies that source and test files rank ahead of Markdown documentation.
- Evidence: `test_cloud_agent_patch_agent.py:644-644`
- Excerpt: `def test_source_intent_ranks_code_and_tests_above_markdown_docs(self):`