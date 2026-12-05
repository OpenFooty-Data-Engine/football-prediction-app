# Agent Source Context Ranking Smoke Test Report (Post PR #885)

This report summarizes findings from source inspection regarding agent behavior constraints.

**Explicit Agent-Source Path Handling:**
- `scripts/cloud_agent/patch_agent.py` explicitly handles requested paths. Source context confirms this via `football-prediction-app/test_cloud_agent_patch_agent.py:517-521` which asserts the existence and read-only status of `scripts/cloud_agent/patch_agent.py`.

**Exclusion of `scripts/cloud_agent` by Automatic Discovery:**
- Source evidence does not explicitly detail *why* automatic discovery excludes `scripts/cloud_agent`, but the mechanism for explicit path handling is documented in `football-prediction-app/docs/verification/AGENT_SOURCE_CONTEXT_RANKING_SMOKE_RETRY_2026-12-05.md:9-10` which describes explicit path handling vs. ordinary caps.

**`access_policy.py` Blocked by `safe_relative`:**
- `scripts/agent_roles/pr_review.py:11-15` lists `scripts/cloud_agent/access_policy.py` in `PROTECTED`, indicating it is intentionally excluded from general modification scope, consistent with safe relative path enforcement.

**Source-Intent Regex, Ranking Boosts, and Penalties:**
- Source evidence does not contain the specific source-intent regex, Python/YAML ranking boosts, or Markdown penalties.

**Bounded Limits (File/Scan/Snippet/Character):**
- `football-prediction-app/docs/verification/AGENT_SOURCE_CONTEXT_RANKING_SMOKE_RETRY_2026-12-05.md:9` confirms limits: ordinary files capped at 256 KiB; explicitly named safe files up to 512 KiB. This is further supported by `football-prediction-app/docs/verification/AGENT_SOURCE_CONTEXT_RANKING_SMOKE_RETRY_2026-12-05.md:11` regarding `app.py` size (265,226 bytes).

**Explicit Oversized-File Handling for `app.py`:**
- `football-prediction-app/docs/verification/AGENT_SOURCE_CONTEXT_RANKING_SMOKE_RETRY_2026-12-05.md:11` confirms `app.py` (265,226 bytes) exceeds the ordinary 256 KiB cap but fits the explicit 512 KiB cap.

**Test Citations:**
- **Explicit `patch_agent.py` read-only:** `football-prediction-app/test_cloud_agent_patch_agent.py:517-521`.
- **`access_policy.py` excluded:** `football-prediction-app/scripts/agent_roles/pr_review.py:11-15` (listing in PROTECTED).
- **Source/Tests outrank Markdown:** `football-prediction-app/docs/THREE_AGENT_SYSTEM_OPERATING_MODEL.md:25-29` describes role isolation, while `football-prediction-app/docs/REMOTE_AI_AGENT_SETUP.md:146-150` details agent constraints, showing implementation focus over documentation claims.
- **Oversized files bounded:** `football-prediction-app/docs/verification/AGENT_SOURCE_CONTEXT_RANKING_SMOKE_RETRY_2026-12-05.md:9-11`.

**Offline Checks:**
- Docs/offline checks confirm read-only status for key configuration/guideline files (e.g., `football-prediction-app/docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md`). No execution or prediction paths were triggered.