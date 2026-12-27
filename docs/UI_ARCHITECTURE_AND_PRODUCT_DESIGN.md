# UI architecture and product design

This is the authoritative document for the application's information
architecture, navigation, pages, visual system and quality gates. It supersedes
`docs/UI_UX_AUDIT.md` where the two disagree; that audit is kept as history.

- Audited baseline: `5b2fe45c` (merge of PR #1067).
- Scope: the Streamlit app in this repository. It is a read-only consumer of the
  canonical OpenFooty Neon views and of the Prediction Lab store.
- Not in scope: prediction algorithms, model weights, readiness rules, evidence
  requirements, stage rules and activation gates. None of them change here.

## 1. Audit of the starting point

### 1.1 Implemented and kept

| Area | What exists | Decision |
| --- | --- | --- |
| Navigation | Seven pages behind one grouped sidebar, stable URLs, phone dock | Kept; grouped into four workspaces |
| Design system | Stadium Night and Daylight tokens, one stylesheet, shared builders | Kept and extended |
| Dashboard | Readiness, catalogue snapshot, next fixture, recent stages | Kept; matchday header and recents added |
| Fixtures | Filters, fixture cards, evidence panel, table | Kept; pagination, date range, calendar view, bookmarks |
| Prediction Lab | Stages, movement, gates, provenance, dynamic state | Kept; context and evidence availability improved |
| OpenFooty Data | Coverage matrix, fixture evidence tabs | Kept; data explorer added |
| Prediction History | Timeline, chain integrity, ledger notice | Kept; filters and result comparison added |
| Model Performance | Fit-time validation beside measured ledger metrics | Kept; charts and sample sizes added |
| System Information | Build identity, sources, contract probe, guarantees | Kept; grouped diagnostics and glossary added |
| Read-only boundary | `OPENFOOTY_APP_READONLY_DATABASE_URL`, `v_prediction_*` only | Preserved, unchanged |

### 1.2 Partial, completed in this work

| Area | Gap found | Resolution |
| --- | --- | --- |
| Fixtures | `CARD_LIMIT = 24` hid every later card | Cumulative "Load more" and "Show every fixture" |
| Fixtures | No date range, no calendar, no bookmarkable filters | Date bounds, calendar view, URL-held filters |
| Fixtures | Cards led to an inline evidence panel only | Cards lead to the Match Centre; evidence stays available |
| Navigation | No breadcrumbs, no recents, no search | Breadcrumbs, recent fixtures and destinations, Search |
| Fixture context | Each page re-selected a fixture in its own way | One fixture identifier in the URL, one Match Centre |
| Data states | "0", unknown and not-exposed could read alike | `ui_data_state` vocabulary used on every evidence surface |
| Performance | No calibration or trend chart on Model Performance | Native charts, sample sizes kept beside every figure |

### 1.3 Missing, added

Match Centre, Team profiles, Competition hubs, Team comparison, Football
calendar, Data explorer, Model comparison (evidence-gated), global search,
glossary, onboarding, What's new, saved views, favourites.

### 1.4 Bugs and usability problems found

1. Cards stopped at 24 with no way forward except the table.
2. No URL state on the fixture filters, so no view could be shared.
3. Fixture links pointed at an inline panel; there was no stable fixture page.
4. The sidebar had no wayfinding below the page title.
5. Nothing distinguished "not exposed by the views" from "missing".
6. No browser test covered the data page, history, performance or fixtures.
7. CI had no job that installed Playwright/Chromium, so the visual tests always
   skipped.
8. `docs/UI_UX_AUDIT.md` described a five-tab layout that no longer exists, and
   issue #54 still described Streamlit Community Cloud deployment.

### 1.5 Features that need new Engine contracts

These are reported as not exposed; the app does not approximate them.

- Verified standings table (no standings view is exposed).
- Strength of schedule per team.
- Squad lists and player positions.
- Formation graphics beyond what a stored tactical profile explicitly carries: a pitch
  is drawn only when the profile has a formation and in-pitch positions.
- Model-version paired evaluation (issue #987).

### 1.6 Features delivered from existing data

Team form, goals and home/away records from verified results; head-to-head from
verified results; competition hubs, participating teams and coverage from the
catalogue; calendar grouping; tactical profile presence and confidence;
availability events; readiness; prediction stages and gates.

## 1.7 Routing: one entry point

Page files live in `views/`, not `pages/`. Streamlit treats a `pages/` directory
as its own router: a request for `/Upcoming_Fixtures` runs
`pages/1_Upcoming_Fixtures.py` directly, without `app.py`. Deep links then
skipped the startup guard, the build footer and the workspace navigation, and
showed Streamlit's stock flat sidebar instead. With `views/`, every request runs
`app.py`, `st.navigation` resolves the URL from the registry, and the startup
guard, chrome and footer apply to a bookmark exactly as they do to the
dashboard. URLs are unchanged: they come from `url_path`, not from the file name.
`tests/test_single_entrypoint_routing.py` fails if a `pages/` directory returns.

## 2. Navigation architecture

Four workspaces, one registry (`navigation_registry.py`):

| Workspace | Destinations |
| --- | --- |
| Explore | Dashboard, Fixtures, Match Centre, Teams, Competitions, Calendar, OpenFooty Data |
| Predict | Prediction Lab, Prediction History |
| Evaluate | Model Performance, Model Comparison |
| System | Search, System Information |

- Every original URL is unchanged, including `/` for the dashboard.
- The phone dock keeps Home, Fixtures, Lab and More; More is generated from the
  registry, so it cannot drift.
- A page is added once, in the registry: sidebar, dock, breadcrumbs and search
  all read it.
- Global search is a page (`/Search?q=`) plus a sidebar link on every page. It
  searches pages, fixtures, teams, competitions and stored prediction records,
  and every result states what it is and where it leads.
- Contextual navigation: fixture to either team, to its competition, to the
  Match Centre; Match Centre to the Prediction Lab and to history; history to
  performance.
- Recently viewed fixtures and destinations live in session state only.
- Saved filters and bookmarkable views: filter state is written to the URL;
  named views are kept for the session. Neither is written to the canonical
  store or to the prediction ledger.

## 3. Match Centre

`/Match_Centre?fixture=<id>` is the single fixture destination. Sections:
Overview, Team form, Match statistics, Home/away comparison, Head-to-head,
Player availability, Tactical analysis, Prediction, Prediction history,
Evidence and provenance.

Every section carries a data state: available, partial, missing, unknown, not
exposed, verified zero, conflicting, stale. A section with no evidence says which
of those applies; it never draws a placeholder chart. Tactical graphics are drawn
only when a profile carries an explicit formation and positions.

## 4. Visual identity

Stadium Night and Daylight are preserved. The system adds breadcrumbs, data-state
badges, a matchday header, form strips, scorelines, comparison rows, inline trend
lines, coverage heatmaps, chips and a pitch-striped surface. All graphics are
inline SVG or CSS: no third-party hotlinks, no broken images, no fabricated
crests. Club crests are deliberately not shipped until an approved, licensed
asset set exists; the monogram badge is the fallback.

## 5. Data and security safeguards

- The app remains a read-only consumer. `OPENFOOTY_APP_READONLY_DATABASE_URL`
  supplies the canonical views; `OPENFOOTY_PREDICTION_DATABASE_URL` supplies the
  Lab store; SQLite remains the offline fallback.
- No canonical football-data writes, no new tables for visual features.
- Preferences are session state and URL parameters, never the data store.
- Model weights, tactical subweights, readiness rules and gates are unchanged.
- Missing evidence is never shown as zero or invented to complete a graphic.

## 6. Quality gates

- Unit and integration tests cover the registry, search ranking, pagination,
  data states, calendar grouping, bookmarkable filters and every page's structure.
- Browser tests run against a real Streamlit server at 360, 390, 430, 768, 1024
  and 1440 pixels for every page, check overflow and the dock, capture
  screenshots as CI artifacts, and check focus visibility, labels, heading order,
  touch targets and reduced motion.
- Accessibility checks include token contrast in both themes.
- Performance: page load, cached-read behaviour and query count are measured by
  `scripts/measure_ui_performance.py` and recorded in
  `docs/UI_PERFORMANCE_2026-12-27.md`.

## 4. Verification

| Check | Command | Covers |
| --- | --- | --- |
| Unit and page tests | `python -m pytest -q --ignore=tests/test_browser_viewports.py` | Registry, helpers, every page rendered through `AppTest` with mocked stores |
| Browser layout | `python -m pytest -q tests/test_browser_viewports.py` | Nine routes at 320–1280 px: no horizontal overflow, dock visible on phones and hidden on desktop, More sheet lists the exploration pages, theme switch |
| Routing guard | `python -m pytest -q tests/test_single_entrypoint_routing.py` | No `pages/` directory, every registry file under `views/`, one default page, unique URLs |
| Release smoke | `python deployment_smoke_check.py --deployment-url https://openfooty-football-prediction-app.onrender.com --expected-commit <sha>` | Entry-point imports plus live health; `release_verified` and `deployment_verified` |

Routes exercised by the browser suite: `/`, `/Upcoming_Fixtures`, `/Match_Centre`,
`/Teams`, `/Competitions`, `/Calendar`, `/Search`, `/Prediction_Lab`,
`/System_Information`.

Page tests assert the negative cases that matter: a fixture without results says
so, a team without verified matches is not given a 0-0-0 record, a missing
forecast is named rather than invented, and an unknown fixture id offers the
catalogue instead of an error.
