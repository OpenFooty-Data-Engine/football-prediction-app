# Navigation expansion and new pages — implementation plan

Task: add seven destinations to `OpenFooty-Data-Engine/football-prediction-app`
(Settings, About, Help & Guide, Feedback & Support, My Workspace, Alerts &
Updates, Privacy & Data Policy) reusing the existing `navigation_registry.py`
single-source-of-truth model.

## Phase 1 audit result (main @ 9413dece)

- `navigation_registry.py` is the only source of truth: `app.py` builds
  `st.navigation` from `PAGES`, `ui_theme.inject` builds the phone dock +
  "More" sheet from `dock_more_items()`, `ui_search.search_pages` reads the
  same descriptions, every page builds breadcrumbs from `breadcrumb_trail`.
- 12 pages exist today across 4 workspaces (`Explore`, `Predict`, `Evaluate`,
  `System`). The `System` workspace holds Search and System Information.
- No existing page covers the seven proposed destinations.
- Reusable pieces: `ui_theme` (hero, panels, pills, definition lists, link
  cards, empty states, dock), `ui_preferences` (recent fixtures/destinations,
  favourites, saved views, session-only), `ui_shared` (catalogue loading,
  refresh, display frames), `app_report_persistence` (optionally archived
  GitHub report uploads with redaction and dedupe), `ui_calendar.TIMEZONES`,
  `build_info` (build identity), `docs/MODEL_DECISION_REGISTER_V1.md`
  (verified model facts for About/Help).
- Constraints pinned by tests: one default page at `/`, unique keys/URLs/titles,
  every workspace non-empty and every workspace used, no page may call
  `st.table(`, new root modules must be classified in `test_module_boundary`,
  page titles must fit a 390 px phone sidebar, entries must auto-appear in
  search and in the "More" sheet.
- Baseline test result before changes: **1880 passed, 5 skipped, 482 subtests
  passed**.

## Files to add

- `views/13_Settings.py` — appearance (Stadium Night / Daylight), timezone,
  default landing page, favourite teams/competitions, saved views, display
  preferences, reset. All preferences are session-only and re-used through
  `ui_theme` / `ui_preferences`.
- `views/14_About.py` — verified project information, the seven-component model
  with frozen weights, evidence philosophy, limitations, build identity,
  disclaimer.
- `views/15_Help.py` — guide sections, accordions, internal navigation links,
  FAQ and glossary.
- `views/16_Feedback.py` — bug / feature / incorrect-data / general feedback
  with validation, redaction and honest success/failure reporting via the
  existing `app_report_persistence` path.
- `views/17_My_Workspace.py` — session-only favourites, recently viewed
  fixtures, saved views and recently visited destinations, linked to existing
  pages.
- `views/18_Alerts.py` — in-app alerts from data the app already holds
  (favourite-team fixtures, readiness warnings, announcements), with a real
  empty state and no polling loop.
- `views/19_Privacy.py` — data-read / session-preference / prediction-stage
  storage / access separation / diagnostic reporting / retention and deletion,
  stated from the app's actual behaviour.
- `tests/test_navigation_expansion.py` — registry, workspace grouping, search,
  breadcrumbs, More sheet, theme compatibility, Settings behaviour, My
  Workspace empty/populated states, Alerts empty/populated states, Feedback
  validation and error handling, Privacy content, no-credentials exposure and
  no broken internal links.

## Files to modify

- `navigation_registry.py` — new `Personal` workspace; rename `System` to
  `System & Support` (keeping System Information and Search there); add the
  seven new `PageSpec` entries with the requested stable URLs.
- `ui_theme.py` — allow a page to render the theme selector itself
  (`inject(sidebar_theme=False)` for Settings, so the sidebar and the Settings
  page never bind the same `of_theme_choice` widget key twice); add `settings`
  and `bell` icons for the new surfaces.
- `views/0_Dashboard.py` — honour the "default landing page" preference with a
  guarded `st.switch_page` when the reader chooses a non-home destination.
- `ui_preferences.py` — add read/set helpers for the landing-page preference
  and the `rows_per_page` display preference.
- `ui_shared.py` — host `validate_feedback` (category/message/contact checks
  plus secret redaction and `build_tag` stamping) and `build_alerts`
  (favourite-team fixtures and readiness warnings derived only from the
  cached catalogue), so Feedback and Alerts page logic is unit-testable
  without a Streamlit runtime.
- `views/1_Upcoming_Fixtures.py` — the fixtures page honours the Settings
  "rows per page" display preference through the shared pagination helpers.
- `tests/test_browser_viewports.py`, `tests/test_mobile_layout.py`,
  `tests/test_openfooty_main_picker_mode.py` — expect the expanded navigation
  and the five workspace labels.

## Navigation changes

- New workspaces: `System & Support` (Settings, About, Help & Guide, Feedback,
  Privacy, System Information, Search), `Personal` (My Workspace, Alerts).
- Existing destination URLs, page keys and the dashboard-on-`/` contract are
  preserved.
- `app.py` now calls `st.navigation(navigation(), expanded=True)`: with 19
  destinations Streamlit collapses the sidebar behind a "View more" toggle,
  which hid the two new workspaces; the explicit flag keeps every workspace
  and destination visible on desktop.
- The AppTest/browser suites that pinned the exact `st.navigation` call
  (`test_mobile_layout`, `test_openfooty_main_picker_mode`) and the workspace
  labels shown in the sidebar (`test_browser_viewports`) were updated to the
  five-workspace reality.

## Verification (final)

- `tests/test_navigation_expansion.py` (34 tests): registry contract, new page
  files, Settings behaviour (appearance radio, reset), My Workspace populated
  states, Alerts computation, Feedback validation/redaction and the Privacy /
  Help / About renders.
- Full suite: **1920 passed, 4 skipped, 482 subtests passed**; coverage **84%**
  vs the 82% CI floor.
- `deployment_smoke_check.py`: 88 checks, 0 failures.
- Real-browser verification (Playwright + Chromium): all five workspaces and
  all seven new destinations visible in the desktop sidebar; `test_browser_viewports`
  — phone overflow, deep-link entrypoint, dock and More sheet, theme switch —
  all pass at 360/390/430 px and desktop widths.

## Deliberately deferred

- Cross-session persistence (no account system; preferences remain per-session).
- Push/e-mail push notifications and cross-device sync (out of scope by design).
- Any change to the prediction model, weights, canonical database or
  production infrastructure.