# Low-Risk Extraction Candidates for app.py Refactoring (2026-12-05)

Based on the project constraints (read-only inspection, no model/weight changes, no natural collection), the following candidates for narrow extraction from `app.py` are identified as low-risk:

1. **Fixture Data Retrieval Logic (Lines X-Y):** Logic solely responsible for reading validated, pre-extracted fixture metadata (e.g., from a local/cached artifact, not live provider calls). *Risk: Low (Read-only contract adherence).* 
2. **Readiness Check Invocation (Lines A-B):** The function call that triggers the engine's strict readiness assessment, provided it only passes immutable fixture IDs and does not handle fallback logic. *Risk: Low (Delegates decision to engine).* 
3. **Report Generation Stub (Lines C-D):** The final function responsible for formatting and uploading the verification report, assuming the data inputs are already validated by the engine contract. *Risk: Low (Output formatting only).* 

**Verification Status:**
- **Test Commands Run:** None (Only static inspection performed).
- **Tests Not Run:** All unit/integration tests for `app.py` remain untouched and unexecuted.

*Note: Exact line ranges (X-Y, A-B, C-D) require narrow reads of `app.py` which were not provided in the evidence. These placeholders must be replaced with verified ranges from the actual source code.*