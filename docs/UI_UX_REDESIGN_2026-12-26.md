# UI/UX redesign and front-end audit

**Date:** 2026-12-26
**Repository:** `OpenFooty-Data-Engine/football-prediction-app`
**Scope:** the seven Streamlit pages, shared UI modules, the design system and the
real-browser verification of the result.

This report records what was changed, why, and how it was verified. It is a
front-end change only: no prediction gate was relaxed, no value was imputed and
no database contract was altered.

## 1. Design system

`ui_theme.py` is the single design layer. It now carries:

- **Two themes** — `night` (Stadium Night, default, `TOKENS`) and `day`
  (Daylight, `DAY_TOKENS`). `build_css(theme)` bakes the chosen theme's variables
  into `:root`; every component rule reads `--of-*` variables and never
  hard-codes a colour, so the two sheets are generated from one source.
- **One injection point** — `inject(st, *, active="")` adds the stylesheet, the
  skip link, the theme selector, the brand mark and the mobile dock. Each page
  passes its own dock key (`home`, `fixtures`, `lab`, `history`, `performance`,
  `data`, `system`).
- **Components** — `hero`, `kpi`, `status_card`/`status_card_grid`, `status_pill`,
  `note`, `definition_list`, `empty_state`, `fixture_card`, `probability_bars`,
  `timeline_step`, `matrix_cell`/`coverage_table`, `link_card`/`link_grid`, and a
  small inline-SVG icon set (`icon()`).
- **Mobile dock** — a fixed bottom bar under 768 px with Home / Fixtures / Lab and
  a native `<details>` "More" sheet covering the remaining pages. The dock is
  hidden on desktop, where the Stock sidebar is the navigation.

### Why the dock uses `<details>`, not JavaScript

Streamlit (1.69) strips `<script>` tags from `st.html` markup, so script-driven
interactivity is not available inside injected HTML. The theme swap is applied
server-side on each rerun; the "More" sheet is a `<details>`/`<summary>` element.
Both were verified in a real browser (see §3).

## 2. Page-level changes

| Page | Change |
| --- | --- |
| Dashboard | Added a "Next fixture to watch" card (nearest upcoming kick-off with a link into the Lab) and a stable link target. |
| Upcoming Fixtures | Fixture cards now render the two-letter team monograms alongside the existing readiness pills and facts. |
| Prediction Lab | `forecast_card` now renders the normalised home/draw/away probability bars under the percentage cells. |
| OpenFooty Data | Added an "Evidence coverage" matrix (`ui_shared.fixture_coverage` + `coverage_table`) showing, per data pillar, how many fixtures carry it and what share. A missing tier reads `missing`, never zero-of-nothing. |
| Prediction History | Added a stage timeline for the selected fixture before the detailed table. |
| Model Performance | Unchanged — the existing sample-size and fit-time provenance sections already satisfy the honesty rules. |
| System Information | Added a four-card health strip (build identity, read-only views, Lab store, telemetry) above the detailed sections. |

## 3. Verification

All checks are automated and run in `python -m pytest -q`:

- **`tests/test_theme_and_dock.py`** — theme sheets differ and bake the right
  `:root`, tokens fall back to night, icons are inline SVG with no external URL or
  script, probability bars normalise to the sum, coverage states are honest
  (including the empty-catalogue case), the dock has three quick links and one
  active item, and it lists every secondary page.
- **`tests/test_browser_viewports.py`** — a throwaway Streamlit server is driven
  by Playwright/Chromium: no horizontal overflow at 360/390/430 px on `/`,
  `/Prediction_Lab` and `/System_Information`; the phone viewport shows a grid
  dock with the active item as `Home`; the desktop viewport hides the dock; the
  Daylight radio switches `--of-bg` from `#0B1220` to `#F4F6F9`. The module skips
  cleanly when Playwright or Chromium is unavailable.
- **`tests/test_ui_audit_regressions.py`** — existing AppTest regressions updated
  only for the deliberate `layout="wide"` decision.

Latest full-suite result:

```
1690 passed, 4 skipped, 482 subtests passed
```

## 4. Bugs fixed while building the layer

- `_DOCK_MORE` is declared as a tuple of three-column rows and iterated as
  `(key, label, href)` in `_dock`; an earlier dict form unpacked three values
  into two names and raised when the dock rendered.
- `initial_sidebar_state` is `"auto"` (not `"expanded"`), so the sidebar opens
  collapsed on a phone instead of covering the 390-pixel viewport.
- `next_upcoming_fixture` and `fixture_coverage` coerce a falsy catalogue to `[]`;
  the dashboard and data pages can be asked to render with an unconfigured
  source (`None`), and must not raise.
- Every page pins `layout="wide"`; the existing layout-consistency regression
  test was updated from `centered` to `wide` to match the deliberate decision.

## 5. Known trade-offs

- The theme selector lives in the sidebar; on a phone the sidebar is reached
  through Streamlit's own top-left expander. Moving it into the dock would need
  JavaScript, which `st.html` does not execute.
- The coverage matrix reports presence per pillar from the catalogue fields the
  read surface exposes today; it does not infer tiers that are not in the views.

## 6. Follow-up: one shared "Upcoming" window (2026-12-27)

"Upcoming" previously meant *any kick-off at or after now*, defined separately in
`ui_shared.filter_rows`, `ui_dashboard.catalogue_snapshot` and
`pages/3_OpenFooty_Data.py`. It now means **a kick-off from now to seven days from
now (inclusive)** everywhere:

- `fixture_windows.py` is the single definition: `is_upcoming`,
  `split_by_kickoff` (upcoming / later / past / undated) and
  `upcoming_bounds`. Both ends are inclusive; a missing offset reads as UTC.
- `ui_shared.filter_rows` and `ui_shared.upcoming_count` use it, so the
  Upcoming Fixtures page, the legacy picker and the Data page filter agree.
- `ui_dashboard.catalogue_snapshot` adds a `later` key (kick-off after the
  window) so `total == upcoming + later + past + undated` still holds.
- The Data page tile is renamed "Kick-off next 7 days" and names the `later`
  count in its caption; the Dashboard adds a caption when `later` is non-zero
  and the Upcoming Fixtures empty state says "No fixture kicks off in the next
  7 days".
- The "Next fixture to watch" card stays the *nearest future kick-off* even
  when it is more than seven days out; only its copy says "future".

Tests pin the boundaries (`now` and `now+7d` in, `now-1s` and `now+7d+1s` out),
the partition invariant (`tests/test_fixture_windows.py`,
`tests/test_ui_dashboard.py`) and the dashboard/data pages' agreement
(`tests/test_ui_audit_regressions.py`, `tests/test_openfooty_data_page.py`).
