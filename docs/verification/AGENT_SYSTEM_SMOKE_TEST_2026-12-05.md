# Agent System Smoke Test and Reliability Evidence — 2026-12-05

**Status:** source and CI verification completed; a live automatic corrective retry has not yet been observed.

This revision supersedes the first smoke note merged in PR #877. That note did not meet the requested source-code citation standard and made claims from project documentation instead of proving the relevant implementation. This report separates implemented behavior, automated tests, workflow wiring, and observed runs.

## 1. Bounded source-context retrieval

- `scripts/cloud_agent/patch_agent.py:53-61` defines separate limits for ordinary context files and explicitly requested files. Ordinary files remain capped at 256 KiB; an explicitly named safe file may be read up to 512 KiB. The overall scan, candidate-file, snippet, and character limits remain bounded.
- `scripts/cloud_agent/patch_agent.py:107-205` implements read-only repository context search, including explicit-path handling, safe-relative-path checks, blocked directories, symlink checks, bounded reads, relevance ranking, and line-numbered excerpts.
- GitHub's current tree metadata reports `app.py` at **265,226 bytes**. It exceeds the ordinary 256 KiB cap but fits within the explicit 512 KiB cap. The change therefore addresses the specific reason the earlier app.py audit could not inspect the file.
- `test_cloud_agent_patch_agent.py:540-564` tests an explicitly requested 380 KiB source file with a marker near line 3,501 and verifies that the explicit-file hard limit still rejects a file when the caller sets a smaller cap.

**Limit:** this does not make every repository file readable. The search remains bounded and returns selected excerpts, not whole-repository contents.

## 2. Previous-attempt context and corrective guidance

- `scripts/fetch_agent_retry_context.py:102-130` validates the workflow run profile and selects only named retryable failed stages.
- `scripts/fetch_agent_retry_context.py:146-194` redacts credential-like values and produces a bounded failure summary.
- `scripts/fetch_agent_retry_context.py:195-224` validates the attempt, gathers failed-stage context, and rejects an unchanged retry when patch generation itself failed with an explicit provider-quota/manual-diagnosis marker.
- `scripts/fetch_agent_retry_context.py:226-245` retrieves the previous attempt's job data and calls `_job_failed_steps(jobs, run)`. Passing the run profile fixes the earlier missing-argument defect that could stop attempt 2 before failure context reached the agent.
- `.github/workflows/cloud-ai-agent-pr-only.yml:154-170` invokes previous-attempt context collection when `github.run_attempt > 1` and passes the resulting context file to the patch agent.
- Regression coverage includes `tests/test_fetch_agent_retry_context.py:73-91` for attempt-2 collection and `:155-165` for allowing a test-failure retry when a provider quota warning came from an earlier successful fallback.

## 3. Automatic retry policy

- `.github/workflows/cloud-agent-auto-retry.yml:3-14` listens for failed or timed-out eligible workflow runs, excludes scheduled runs, and limits the run to three attempts total.
- `.github/workflows/cloud-agent-auto-retry.yml:29-35` runs quota/retryability inspection. Lines `:36-92` validate the originating run and request GitHub's `rerun-failed-jobs` endpoint for failed jobs only.
- `scripts/retry_quota_detection.py:70-99` only inspects provider-quota markers when the failed stage is **Generate bounded patch proposal**. A quota warning from a successful provider fallback must not suppress a later offline-test failure.
- `tests/test_retry_quota_detection.py:101-115` covers that false-positive case.

**Important distinction:** the implemented recovery mechanism reruns eligible failed GitHub Actions jobs and supplies the previous attempt's bounded failure context. It does not create a new owner-authored command. The two corrective retries are bounded; quota-caused patch-generation failures require provider/manual intervention instead of repeated unchanged requests.

**Live-retry evidence:** no post-fix automatic retry after a real failed run has yet been observed. The attempt-2 context and retry-suppression behavior are covered by focused tests and workflow wiring, but that is not the same as an observed end-to-end retry.

## 4. Provider qualification and NVIDIA timeout handling

- `scripts/provider_model_qualification.py:20-24` sets a maximum of three preferred candidates, 30 seconds for model discovery, 60 seconds per qualification request, and a 180-second total qualification budget per provider.
- `scripts/provider_model_qualification.py:193-258` enforces the budget, stops after the first preferred candidate passes the exact patch schema, and stops candidate probing on explicit quota exhaustion.
- `scripts/cloud_agent/patch_agent.py:509-585` classifies explicit NVIDIA quota/billing markers as quota exhaustion while a generic NVIDIA 429 without quota detail remains transient. Gemini HTTP 429 follows the existing quota classification. The same range also allows bounded request timeouts to be passed to provider HTTP helpers.
- `scripts/cloud_agent/patch_agent.py:644-682` caches only successful model qualification for the lifetime of the agent process. The cache key uses provider, configured model, and a SHA-256 digest of the API key; the raw key is not stored in the cache.
- Tests: `tests/test_provider_model_qualification.py:64-93` covers quota short-circuiting and bounded discovery/probe timeouts; `:100-127` distinguishes NVIDIA quota exhaustion from a transient 429. `test_cloud_agent_patch_agent.py:376-410` covers qualification-cache reuse, credential isolation, and the absence of raw API keys in the cache.

**Limit:** qualification overhead is now bounded and repeated qualification is cached within a run. Normal runtime inference still uses the configured runtime request timeout; these changes do not guarantee that NVIDIA's remote inference service will never time out.

## 5. Test-integrity review and owner-signoff boundaries

- `scripts/agent_roles/pr_review.py:16-122` detects removed test functions/assertions using exact normalized signal matching, handles renamed test paths through `previous_filename`, and fails closed when test diffs are unavailable. It does not claim semantic equivalence from matching assertion counts.
- `scripts/agent_roles/pr_review.py:290-315` includes incomplete patch evidence in the reviewer decision.
- `tests/test_agent_role_pr_review.py:79-116` covers same-count but different assertion replacements, test-function renames, and test files renamed out of discovery paths. Lines `:129-145` cover fail-closed evidence when a test patch is unavailable.
- `scripts/cloud_agent/access_policy.py:12-19` requires owner sign-off for agent review/merge control-plane files and all `docs/verification/` reports. `test_cloud_agent_access_policy.py:21-30` verifies verification reports require owner review while ordinary documentation does not.

This last policy change prevents report-only verification PRs from automatically merging without an owner evidence review.

## 6. PR-check waiting and exact-SHA owner sign-off

- `scripts/cloud_agent/auto_merge_pr.py:9-11` sets a bounded 20-minute wait and 15-second polling interval; `:36-64` waits for PR workflow runs and refuses to merge unless the relevant checks are present and successful.
- `tests/test_cloud_agent_auto_merge_wait.py:23-54` covers delayed workflow appearance, successful checks, and the no-checks timeout.
- `scripts/cloud_agent/signoff_merge.py:26-98` parses the exact head SHA, validates the owner/PR state and changed paths, checks PR workflow runs, and merges only the signed-off SHA.
- Successful exact-SHA owner-signoff runs observed: **#47502026394** (PR #870), **#47502124812** (PR #876), and **#47502663843** (PR #878).
- The latest main-branch Python test run after the reliability changes and verification-report policy change was **#47502691238**, conclusion **success**, on main commit `466f72e881077e0c7982b046cb7088d4e558b369`.

## 7. Smoke-run observation and conclusion

- Cloud-agent smoke run **#47502283616** completed its first attempt: patch generation succeeded, the fixed offline test profile succeeded, and PR #877 was created and merged.
- The report generated by that run was not evidence-compliant; it relied on documentation references where implementation and test references were required. That report has been corrected here, and verification-report PRs now require owner sign-off.
- This first-attempt success demonstrates task execution and PR publication, **not** automatic corrective retry after failure.
- The retry implementation, quota scoping, bounded provider qualification, source-context limits, test-integrity checks, and sign-off boundaries are now implemented and covered by focused tests. A real post-fix automatic retry remains the outstanding operational verification.

