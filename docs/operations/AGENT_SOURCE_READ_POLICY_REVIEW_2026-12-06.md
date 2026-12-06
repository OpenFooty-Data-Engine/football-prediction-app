# Agent Source Read Policy Review (2026-12-06)

## Context
This document reviews the constraints governing the Cloud Agent's ability to read source code from coordinated repositories, specifically addressing PR #805 (provider qualification/diagnostics) and PR #935 (file size limits).

## Current Constraints & Blockers
- **Max File Chars:** 50,000 bytes.
- **Max Total Chars:** 200,000 bytes.
- **Blocker:** The active `app.py` in `football-prediction-app` is approximately 68.5 KB, exceeding the 50k limit, preventing agent inspection (e.g., task 7B-7 failure).

## PR #935 Analysis
PR #935 proposes increasing `MAX_FILE_CHARS` to 80,000 bytes while maintaining `MAX_TOTAL_CHARS` at 200,000 bytes, and includes 60k-file tests.

## Safety Assessment
- **Security Impact:** Minimal. The change is a size limit adjustment, not a policy relaxation on restricted paths (e.g., control plane, secrets).
- **Policy Integrity:** Access policies (e.g., in `test_cloud_agent_access_policy.py`) remain enforced; this change only affects the *readability* of existing, permitted files.
- **Recommendation:** PR #935 is safe to owner-signoff as it resolves a functional blocker (reading app.py) without weakening security or violating existing constraints.

## Conclusion
**Yes, PR #935 is required for future agents to read `app.py`** and other larger, permitted source files. The proposed limit increase is justified by the current application size.
