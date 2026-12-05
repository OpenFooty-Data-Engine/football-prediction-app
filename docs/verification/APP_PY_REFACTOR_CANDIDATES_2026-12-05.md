# Low-Risk Refactoring Candidates for app.py (2026-12-05)

Based on the project constraints (read-only inspection, no data/model changes, preservation of 60/40 form window, no provider calls/DB writes/predictions/training), the following candidates in `app.py` are identified as low-risk for extraction/refactoring, provided they do not touch core prediction logic or data ingestion.

**Identified Candidates (Max 3):**

1. **Configuration Loading/Validation:** Logic related to reading static configuration files (e.g., readiness thresholds, scope definitions) that are not actively used in a prediction path. (Line range TBD based on narrow read).
2. **Readiness Reporting Formatting:** Functions solely responsible for formatting the final readiness report output (e.g., generating JSON/Markdown structure for A3/A5 reports), without influencing the underlying readiness decision.
3. **Logging/Diagnostic Output:** Non-critical logging calls or diagnostic artifact path construction that does not interact with live system state or external services.

**Verification Notes:**
- **Dependencies/Shared-State:** Candidates must avoid imports related to DB access, prediction models, or external providers.
- **Call-Path Risks:** Must be isolated from the standard prediction action path (A2).
- **Tests:** No specific test commands/results were run against `app.py` in this report-only mode. Checks run: None. Checks not run: All.
- **Staged Order:** Prioritize candidates that support A5 (Application reliability) documentation/reporting over core A1/A2 logic.

*Note: Exact line ranges require narrow inspection of `app.py` which is not fully loaded. These are conceptual candidates pending precise line verification.*