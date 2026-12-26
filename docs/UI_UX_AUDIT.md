# UI and UX audit — OpenFooty football prediction app

Audit date: 2026-12-25. Target: `main` at `746dd20b` and the live service
`https://openfooty-football-prediction-app.onrender.com`.

This document records what the application is, what is wrong with it, and what
this change set does about it. It supersedes `docs/UI_USABILITY_AUDIT_2026-12-15.md`
for design direction only: every defect that audit closed stays closed, and its
regression tests stay in place.

## How each claim was checked

- Source: every file listed under "Files inspected" was read in full.
- Rendered: the three live routes were opened at 1920×1080 in a desktop browser
  and the rendered DOM was inspected element by element.
- Phone widths: the layout rules below were measured with a headless browser at
  360, 390 and 430 pixels against the built pages; the earlier audit's
  measurements at 390×844 (`docs/UI_USABILITY_AUDIT_2026-12-15.md`) are the
  baseline for anything already fixed.
- Data: every number quoted below comes from the live read-only views on
  2026-12-25 (1000 catalogue rows, 500 upcoming, 496 of 500 with core inputs,
  8493 team-statistic rows, 2176 player-statistic rows).

## 1. What exists today

Three routes, all served from `main`:

| Route | File | What it does |
| --- | --- | --- |
| `/` | `app.py` | Title, "Deployment status" expander, two page links, "What this app shows" expander, betting disclaimer, then **one large expander** containing the whole fixture catalogue, its filters, an 11-column table, a fixture selectbox and the evidence bundle |
| `/Prediction_Lab` | `pages/2_Prediction_Lab.py` | Sidebar data-source block, five tabs (Upcoming, Prediction, History, Performance, Health), all scoped to one selected fixture |
| `/OpenFooty_Data` | `pages/3_OpenFooty_Data.py` | Six metric tiles, contract-drift banner, four filters, catalogue table, evidence bundle |

Shared modules: `ui_shared.py` (filters, sorting, Arrow-safe frame, status
phrases, refresh controls), `openfooty_neon_picker_ui.py` (catalogue + evidence
renderer), `prediction_lab_view.py` (pure formatting), `prediction_lab_data.py`
(stage, ledger and mapping reads), `openfooty_neon_reader.py` (the only SQL),
`openfooty_neon_cache.py` (60-second per-session TTL cache).

Navigation is Streamlit's implicit `pages/` sidebar. There is no theme beyond
`.streamlit/config.toml` (dark base, `#22C55E` primary, `#0B1220` background)
and no CSS at all.

## 2. Findings

Severity: **High** = a reader cannot complete a task or is misled; **Medium** =
the product looks unfinished or is hard to use on a phone; **Low** = polish.

| ID | Severity | Finding | Evidence | Fix in this change |
| --- | --- | --- | --- | --- |
| U1 | High | Decorative emoji render as tofu boxes. `page_icon="⚽"`, the `⚽` in `st.title`, the `📊` / `🗄️` page-link icons and the `🗄️` in the Lab's link all render as `☒` in the deployed app | Live screenshots of all three routes, 1920×1080 | Emoji removed from titles and links; one CSS mark for the wordmark; icons only where a browser renders them reliably (none required) |
| U2 | High | Home is labelled **app** in the sidebar, and four of the seven sections a reader needs (Upcoming Fixtures, Prediction History, Model Performance, System Information) do not exist as destinations | Live sidebar; `pages/` contains two files | Explicit navigation with titles, order and grouping; seven destinations; home is **Dashboard** |
| U3 | High | There is no dashboard. The landing page opens with an expander; the only counts in the product live on the *data inspection* page | Live `/`; `app.py:198-247` | New Dashboard: real counts, readiness, data-source state, last refresh, mapping and build, recent activity, shortcuts |
| U4 | High | The whole product on the homepage is inside one expander (`Fixture browser — read-only`), which the previous audit recorded as open item A11 | Live `/`; `openfooty_neon_picker_ui.py:407` | Fixture browsing becomes its own page (`Upcoming Fixtures`); the expander is gone |
| U5 | High | The primary fixture surface is an 11-column table. At 360–430 px it is a horizontal-scroll strip; readiness, competition and kickoff are unreadable at a glance | Live `/`; `fixture_table_rows` | Compact fixture rows/cards (teams, competition, kickoff, readiness, evidence counts) with the full table available behind a disclosure |
| U6 | Medium | Filter controls are three selectboxes and a text input stacked vertically, with no statement of what is applied, and `Clear filters` detached below them | Live `/` and `/OpenFooty_Data` | One filter panel: labelled controls in a responsive grid, an applied-filter summary, the result count beside the controls, and Clear in the same panel |
| U7 | Medium | States are inconsistent: the same class of information is a metric tile on one page, a `st.write` line on another and a caption on a third | All three routes | One component set: KPI card, status pill, definition row, empty state, section header |
| U8 | Medium | A `Contract drift: warning` banner heads the Data page with no statement of what it means for the reader | Live `/OpenFooty_Data` | Moved to System Information as a schema check with an explicit "does not affect what you see here" explanation |
| U9 | Medium | Truncation (`1000-fixture cap`) is rendered as a warning identical to a failure | Live `/` | Rendered as an informational note attached to the result count |
| U10 | Medium | Prediction presentation does not say what the three probability tiles are: forecast stage, timestamp, model and mapping are in captions below, and a missing probability and a 0 % probability look the same in a bare tile | `pages/2_Prediction_Lab.py` Prediction tab | Forecast card: stage, timestamp, model, mapping, three labelled probabilities with explicit "no value" states, and a caveat line |
| U11 | Medium | History and performance are tabs scoped to one fixture, so cross-fixture history and model performance are not reachable as views; performance mixes mapping fit-time validation with live ledger metrics | Lab tabs | `Prediction History` and `Model Performance` become pages; the Lab keeps the selected fixture |
| U12 | Medium | Build identity, mapping provenance, connection state, schema check and stage health are scattered across a sidebar, a tab and an expander | Lab sidebar + Health tab | `System Information` page; the sidebar keeps only a one-line source summary |
| U13 | Medium | Opening `/` runs the catalogue query **and** the selected fixture's evidence bundle before the reader has chosen anything; the Data page adds a second connection for the contract probe | `render_openfooty_neon_picker`; `/OpenFooty_Data` | The dashboard reads the catalogue once (cached, shared with Upcoming Fixtures); no evidence bundle is loaded until a fixture is chosen; the probe moves to System Information |
| U14 | Low | Type scale: `st.title` is the only hierarchy anchor and is oversized for the brief; headings are a mix of `st.title`, `st.subheader` and bold text | All routes | CSS type scale, `page_header` component, `st.subheader` for sections |
| U15 | Low | No focus styling beyond the browser default, no skip link, tab labels are `<p>` elements | Rendered DOM | `:focus-visible` rings on links, buttons and tabs; skip-to-content link; `role`-preserving headings via `st.subheader` |
| U16 | Low | The Lab's sidebar repeats data-source detail that System Information now owns | `/Prediction_Lab` | Sidebar reduced to source + refresh; detail moved |

### Confirmed sound (do not re-investigate)

- The read-only boundary: one query layer (`openfooty_neon_reader`), read-only
  transactions, `v_prediction_*` only, no writes anywhere in the UI surface.
- Arrow-safe tables: `ui_shared.display_frame` and
  `openfooty_neon_picker_ui.numeric_column` already normalise mixed dtypes.
- Status humanisation: `status_label` and `fixture_display_rows` already spell
  out stored codes.
- Empty-vs-filtered distinction in the catalogue, and the truncation message.
- Refresh semantics: one `refresh_button`, one toast, cache cleared.
- Timestamp display: `utc_time.as_utc` in display paths.

## 3. Design direction

A football analytics product: dark, quiet, dense where it matters and empty
where it does not.

| Token | Value | Use |
| --- | --- | --- |
| `--of-bg` | `#0B1220` | Page background (matches `.streamlit/config.toml`) |
| `--of-surface` | `#111A2B` | Cards, panels, sidebar |
| `--of-surface-2` | `#16213A` | Nested panels, table headers |
| `--of-border` | `rgba(148,163,184,0.16)` | 1 px borders only; no shadows beyond one soft lift |
| `--of-text` | `#F8FAFC` | Primary text |
| `--of-muted` | `#9AA8BE` | Secondary text (contrast ≥ 7:1 on `--of-bg`) |
| `--of-accent` | `#22C55E` | Primary action, ready state, one accent per screen |
| `--of-warn` | `#F59E0B` | Partial data |
| `--of-err` | `#F87171` | Blocked or failed |
| `--of-info` | `#60A5FA` | Informational |
| radius | 14 px cards, 10 px controls | |
| spacing | 4 / 8 / 12 / 16 / 24 / 32 | |
| type | Inter if present, else system UI stack | h1 `clamp(1.5rem, 3.4vw, 1.95rem)`, h2 `1.15rem`, body `0.95rem`, meta `0.82rem` |

Rules: green appears once per screen as the primary action or the ready state;
status is always a word plus a colour, never colour alone; no gradients, no
animation beyond a 120 ms hover transition; every number carries a source.

## 4. Navigation map

| Section | Route | File | Was |
| --- | --- | --- | --- |
| Dashboard | `/` | `pages/0_Dashboard.py` | `/` (title + expander) |
| Upcoming Fixtures | `/Upcoming_Fixtures` | `pages/1_Upcoming_Fixtures.py` | expander on `/` |
| Prediction Lab | `/Prediction_Lab` | `pages/2_Prediction_Lab.py` | same route, fixture-scoped |
| OpenFooty Data | `/OpenFooty_Data` | `pages/3_OpenFooty_Data.py` | same route |
| Prediction History | `/Prediction_History` | `pages/4_Prediction_History.py` | Lab tab |
| Model Performance | `/Model_Performance` | `pages/5_Model_Performance.py` | Lab tab |
| System Information | `/System_Information` | `pages/6_System_Information.py` | Lab Health tab + sidebar + expanders |

`app.py` becomes the entry point: page registry, shared chrome, and the startup
guard. Existing URLs `/Prediction_Lab` and `/OpenFooty_Data` are preserved.
`/` stays the dashboard, so the deployment verifier and the Render health check
keep working unchanged.

## 5. Component inventory (new)

`ui_theme.py` — tokens, CSS injection, and pure HTML builders:

- `esc(value)` — HTML escaping for anything from the database.
- `status_pill(label, state)` — word + colour; states `ok`, `warn`, `err`,
  `info`, `unknown`.
- `kpi(label, value, detail=None, state=None)` — one metric card; the value is
  always pre-formatted by `ui_dashboard`, never raw.
- `hero(title, subtitle, meta=None)` — page header.
- `section(title, description=None)` — section header with a real heading.
- `empty_state(title, body, action_href=None, action_label=None)`.
- `link_card(href, title, body, meta=None)` — shortcut card.
- `definition_list(pairs)` — label/value rows for system information.
- `note(text, level)` — inline note with a word, not only a colour.

`ui_dashboard.py` — pure computation, no Streamlit calls:

- `Metric` (label, value, state, detail) with states `value`, `zero`,
  `unknown`, `not_configured`, `error`.
- `count_metric(...)`, `state_from_bool(...)`.
- `catalogue_snapshot(rows, now)` — totals, upcoming, awaiting data, ready.
- `readiness_snapshot(catalogue, lab)` — the readiness sentence and its inputs.
- `recent_activity(records, limit)` — the latest stored stages, newest first.

`ui_predictions.py` — forecast presentation shared by Lab, History, Performance:

- `forecast_card(...)` — stage, timestamp, model, mapping, three probabilities.
- `probability_cell(value)` — `—` for absent, `0.0%` for a real zero.
- `readiness_block(preflight)` — gates with words.
- `stage_table(history)` / `change_table(changes)`.

## 6. Page-by-page

**Dashboard** — hero with the product name and a build pill; a status strip
(data source, last refresh, mapping, build); six KPI cards (upcoming fixtures,
awaiting data, forecasts stored, verified evaluations, team-statistic rows,
player-statistic rows); a readiness panel that says in words why a forecast is
or is not available and links to Upcoming Fixtures and the Prediction Lab;
recent prediction activity; three shortcut cards; the existing "what this app
shows" and disclaimer copy at the bottom.

**Upcoming Fixtures** — filter panel (competition, period, team search, sort,
readiness), applied-filter summary, result count, fixture rows as cards with
teams, competition, kickoff, lifecycle and readiness, a "view forecast" action
per row, and the full 11-column table behind a disclosure for readers who want
it. Selecting a fixture loads its evidence bundle.

**Prediction Lab** — match context header (teams, competition, kickoff,
readiness pill), then three tabs: Prediction, History, Readiness. The forecast
card replaces the three bare tiles. Blocked forecasts keep their grids and name
the blocker.

**OpenFooty Data** — KPI strip, filter panel, catalogue rows, then the evidence
bundle with readable section labels, provenance links that truncate instead of
stretching the layout, and raw JSON behind disclosures.

**Prediction History** — stage timeline for every fixture with a stored stage,
per-fixture latest stage and chain status, probability changes, and the ledger
state (unprovisioned, empty, evaluated) stated in words.

**Model Performance** — mapping provenance and fit-time validation separated
from live ledger metrics, sample size always visible, metrics withheld below the
verified-sample threshold, per-competition and calibration tables.

**System Information** — build identity, data sources and connection state,
schema check, stage health, mapping provenance, dynamic state, read-only
guarantees, and the refresh control.

## 7. Mobile plan

- One column below 640 px; two columns 640–1024 px; the desktop grid above that.
- No static tables anywhere (`st.table` stays banned by
  `tests/test_mobile_layout.py`); dataframes scroll inside their container.
- Tab bars scroll horizontally instead of clipping (CSS `overflow-x: auto`).
- Cards stack; KPI values stay on one line with `font-variant-numeric:
  tabular-nums`; long team names wrap rather than truncate.
- Provenance URLs are rendered as a fixed-width ellipsis with the full URL in
  `title` and a separate open action.
- Targets: 360×800, 390×844, 430×932. Every control reachable without
  horizontal page scroll.

## 8. Accessibility plan

- Landmarks: `main` content, one `h1` per page (hero), `h2` per section.
- Status: word + colour (`Ready`, `Blocked`, `Unknown`, `Not configured`).
- Focus: 2 px accent ring on links, buttons, tabs and inputs via
  `:focus-visible`; skip link to `#main`.
- Contrast: text `#F8FAFC` on `#0B1220` ≈ 15:1; muted `#9AA8BE` ≈ 7:1; pill text
  on tinted backgrounds ≥ 4.5:1.
- Motion: `prefers-reduced-motion` disables transitions.
- Errors: `st.error` keeps a plain-language first sentence and the class name,
  never a connection string.

## 9. Performance plan

- One catalogue read per session (60-second TTL), shared by Dashboard and
  Upcoming Fixtures through the existing `cached_read` key.
- No evidence bundle until a fixture is chosen (removes one heavy query from
  every first paint).
- The contract probe runs only on System Information, where it is asked for.
- The dashboard's Lab reads are optional: when the Lab database is not
  configured or unreachable, the cards say `Not configured` / `Unknown` and the
  page still renders.
- Spinners stay, but every long block states what it is reading.

## 10. Data-integrity guardrails

- No new query, no new table, no new credential. The only SQL remains
  `openfooty_neon_reader`.
- Model weights, readiness rules, stage rules and the probability mapping are
  untouched. No forecast is created, imputed or re-weighted to fill a card.
- A missing value renders `—` with a state, never `0`. A blocked forecast can
  never render as an available one.
- Every dashboard number is either read from the views, from the Lab store, or
  from a repository file (mapping, build identity). Nothing is estimated.

## 11. Test plan

New: `tests/test_ui_theme.py` (escaping, pills, KPI states),
`tests/test_ui_dashboard.py` (counts, states, missing ≠ zero),
`tests/test_ui_predictions.py` (forecast card, absent probability),
`tests/test_navigation.py` (seven destinations, URLs, labels fit a phone).

Extended: `tests/test_mobile_layout.py` (all seven pages, tab labels, no static
tables), `tests/test_app_shell.py` (dashboard content), and the existing
audit-regression suite, updated only where a defect it pinned has been replaced
by a stronger guarantee.

Unchanged and required to pass: the read-only guarantees
(`tests/test_app_write_paths.py`), the read-model contract, the stage and ledger
rules, and the full 1666-test suite.

## 12. Batches

1. **Foundation** — `ui_theme`, navigation, shared chrome, `ui_dashboard`,
   `ui_predictions`; `app.py` becomes the entry point.
2. **Dashboard and fixtures** — `0_Dashboard`, `1_Upcoming_Fixtures`.
3. **Prediction experience** — Lab restructure, forecast card, readiness.
4. **History, performance, data, system** — the four remaining pages.
5. **Polish** — mobile measurements, accessibility pass, performance, docs.

## 13. Files inspected

`app.py`, `pages/2_Prediction_Lab.py`, `pages/3_OpenFooty_Data.py`,
`ui_shared.py`, `openfooty_neon_picker_ui.py`, `openfooty_neon_reader.py`,
`openfooty_neon_cache.py`, `prediction_lab_view.py`, `prediction_lab_data.py`,
`prediction_storage.py`, `readiness_artifact.py`, `build_info.py`,
`deployment_smoke_check.py`, `.streamlit/config.toml`, `AGENTS.md`,
`README.md`, `docs/DEPLOYMENT_AUTOMATION.md`,
`docs/UI_USABILITY_AUDIT_2026-12-15.md`, and the UI tests
(`test_app_shell`, `test_mobile_layout`, `test_ui_audit_regressions`,
`test_openfooty_data_page`, `test_openfooty_neon_picker_ui`,
`test_prediction_lab_page`, `test_picker_filters`).

## 14. Implementation record

Written after the redesign landed on `main`, and measured against the app running
locally rather than against the live service.

### What the app is now

| Route | File | What it shows |
| --- | --- | --- |
| `/` | `pages/0_Dashboard.py` | Hero, data-source state, six counts, prediction readiness, recent activity, links into every section |
| `/Upcoming_Fixtures` | `pages/1_Upcoming_Fixtures.py` | The catalogue with filters, a dense dataframe and a way into each fixture |
| `/Prediction_Lab` | `pages/2_Prediction_Lab.py` | One fixture: stored stages, the change between them, readiness, chain health, evidence |
| `/OpenFooty_Data` | `pages/3_OpenFooty_Data.py` | The evidence bundle behind a fixture |
| `/Prediction_History` | `pages/4_Prediction_History.py` | Every fixture with a stored stage, its timeline and chain state |
| `/Model_Performance` | `pages/5_Model_Performance.py` | Mapping validation at fit time, then measured results |
| `/System_Information` | `pages/6_System_Information.py` | Build, sources, schema check, guarantees |

`app.py` is the entry point: startup guard, one theme injection, the grouped
navigation, and one build caption after the router.

### Measured at 390×844

| Page | Horizontal overflow | Clipped elements | Notes |
| --- | --- | --- | --- |
| Dashboard | none | none | Hero, pills and counts stack |
| Upcoming Fixtures | none | none | Empty state without a data source |
| Prediction Lab | none | none | Fixture selector, tabs, definition rows stack |
| Prediction History | none | none | |
| Model Performance | none | none | Definition rows put the label above the value |
| OpenFooty Data | none | none | |
| System Information | none | none | Long SHA-256 wraps |

The measurements are from a headless Chromium at 390×844 with device scale 2,
comparing `scrollWidth` against `clientWidth` on every element inside `main`.

### Defects found and fixed during implementation

- The sidebar opened expanded on a phone and covered the whole viewport, so the
  page rendered behind it. `initial_sidebar_state` is now `"auto"`.
- The Lab said the local SQLite file was "empty" before reading it, and printed a
  read-only-transaction caption when there was no connection at all. Both
  statements were removed: one claim per fact, and the caption only when a
  database is configured.
- The Lab stated the missing database setting twice, once in a warning and once
  in a ledger notice. It is now one warning.
- `ui_shared` bound its collaborator modules at import time. A module replaced in
  `sys.modules` — a reload, or a harness that loads a file by path — left the
  page reading a different object than the caller patched, which showed up as a
  Lab with no records. Modules are now resolved per call.
- `load_lab_snapshot` read the ledger after a failed stage read, asking an
  unreachable host twice more. It now skips those reads and says so.

### Test state

`python -m pytest` passes: 1668 tests, 4 skipped, 482 subtests. The suite runs in
about 62 seconds, down from 388 seconds before the module-resolution and ledger
fixes: the duplicate module objects were causing real connection attempts on
every Lab render.
