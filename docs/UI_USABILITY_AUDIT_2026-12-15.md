# UI and usability audit — football-prediction-app

Scope: `app.py`, every file under `pages/`, and the UI modules they render
(`openfooty_neon_picker_ui.py`, `picker_filters.py`, `openfooty_neon_cache.py`,
`prediction_lab_view.py`, `prediction_lab_data.py`).
No model, prediction, readiness, schema, credential or deployment file was
touched while auditing.

Audited commit: `1f94039e` (branch `fix/app-quality-mobile-reliability`,
PR #1059). Line numbers refer to that commit. PR #1060 and its branch were not
read or touched.

This file holds every recommendation of the audit, confirmed defects and
judgement calls alike. It is not committed; it is the deliverable for approval.

## How each claim was checked

Nothing below is inferred from reading alone when a probe could settle it.

| Method | What it gives |
| --- | --- |
| Headless Chromium, viewport 390x844 and 1440x900 | measured widths, `scrollWidth` vs `clientWidth`, clipped text, screenshots |
| Streamlit `AppTest` with a fabricated catalogue | widget options, rendered messages, rerun behaviour, session-state precedence |
| Code inspection | paths where no probe is possible (for example a live database probe) |

The fabricated catalogue used three fixtures: one future and scheduled, one past
but still `scheduled`, one `completed` whose competition is null. No production
row, credential or network call was involved.

Numbers quoted as "measured" come from those probes. Where a claim is a code
reading rather than a measurement, it says so.

## Severity summary

| Severity | Count | Items |
| --- | --- | --- |
| Critical | 0 | nothing found blocks the app or corrupts data |
| High | 2 | A1, A2 |
| Medium | 10 | A3–A12 |
| Low | 10 | A13–A22 |
| Recommendations | 6 | B1–B6 |

---

# A. Confirmed defects

## A1 — The fixture-evidence tab bar overflows every phone screen (High, mobile)

**Where:** `openfooty_neon_picker_ui.py:164-166`

```python
result_tab, team_tab, player_tab, availability_tab, tactical_tab = st.tabs(
    ["Result", "Team statistics", "Player statistics", "Availability", "Tactics"]
)
```

**What is wrong:** the five labels total 57 characters and render 400 px wide.
The container is 358 px on `pages/3_OpenFooty_Data.py` and 324 px inside the
homepage expander (`openfooty_neon_picker_ui.py:345`). Measured:

```
pages/3  @390x844: tablist width 358, scrollWidth 400
homepage @390x844: tablist width 324, scrollWidth 400
```

The "Tactics" tab sits outside the visible strip. It is reachable by dragging
the strip or with arrow keys, but nothing on screen says so, and the tab that
holds the tactical evidence is the one a reader is least likely to discover.
This is the same defect class that was fixed for the Lab tab bar
(`pages/2_Prediction_Lab.py:221-223`, now measured at exactly 358/358).

**Reproduce:**
1. Configure a read-only URL, or render the component with a fabricated catalogue.
2. Open `/OpenFooty_Data` at 390x844, or the homepage expander.
3. Measure the first `[role="tablist"]`: `scrollWidth` 400, `clientWidth` 358/324.

**Expected:** every tab label visible at 390 px, as the Lab tab bar now is.

**Recommended correction:** shorten the labels in the shared renderer, which
fixes both surfaces at once. `["Result", "Team", "Player", "Availability",
"Tactics"]` is 35 characters and fits; keep the total at or below 42 characters,
which is what the Lab proves fits at 358 px.

**Suggested regression test:** extend `tests/test_mobile_layout.py` with a case
that renders `render_fixture_evidence` through `AppTest` and asserts the sum of
the tab label lengths is at most 42, mirroring `TabLabelTests`. A browser
assertion (`scrollWidth == clientWidth`) is stronger; the `AppTest` version
needs no browser.

## A2 — A fixture link is silently overridden and the URL is rewritten (High)

**Where:** `pages/2_Prediction_Lab.py:205-219`

```python
requested_fixture = st.query_params.get("fixture", "")
selected_fixture = resolve_fixture_selection(fixtures, requested_fixture)
if fixtures:
    selected_fixture = st.selectbox(
        "Fixture", fixtures, index=fixtures.index(selected_fixture),
        key="lab_fixture",
        help="The URL keeps this fixture, so a forecast can be shared as a link.",
    )
    if selected_fixture != requested_fixture:
        st.query_params["fixture"] = selected_fixture
```

**What is wrong:** Streamlit gives a widget's session-state value precedence
over the `index=` argument. Once the user has selected a fixture, an inbound
`?fixture=` for a different fixture is ignored, and the next line then
**overwrites the URL with the stale selection**, destroying the requested value.
The help text promises the opposite.

Measured with two fixtures and `AppTest`:

```
run1  ?fixture=<second>, fresh session -> shows second, URL keeps second
run2  user selects <first>              -> shows first, URL first
run3  ?fixture=<second>                 -> shows FIRST, URL rewritten to first
```

Opening a shared link in a fresh tab works, which is why this passes a casual
check. The failure appears in the common case: a reader already has the Lab open
and pastes or follows a link to a different fixture.

**Reproduce:** open `/Prediction_Lab?fixture=<A>`, select fixture B in the
selectbox, then change the URL to `?fixture=<A>` and reload. The page shows B and
the address bar is rewritten to B.

**Expected:** the URL selects the fixture whenever it names one that exists.

**Recommended correction:** write the requested fixture into the widget state
before the widget is created, and only then render it:

```python
if fixtures and requested_fixture in fixtures:
    st.session_state["lab_fixture"] = requested_fixture
```

Keep the `st.query_params` write for user-driven changes only, comparing against
the widget's value after it is created.

**Suggested regression test:** an `AppTest` case that sets
`app.query_params["fixture"]`, runs, selects another fixture, sets the parameter
back, reruns, and asserts the selectbox value equals the parameter and that
`app.query_params["fixture"]` still equals it.

## A3 — The Data page volume tiles contradict each other (Medium)

**Where:** `pages/3_OpenFooty_Data.py:84-102`

```python
upcoming  = [row for row in fixtures if (kickoff := as_utc(row.get("kickoff_utc"))) is not None and kickoff >= now]
completed = [row for row in fixtures if row.get("lifecycle_status") == "completed"]
...
metrics[0].metric("Real fixtures", len(fixtures))
metrics[1].metric("Completed", len(completed))
metrics[2].metric("Upcoming", len(upcoming))
```

**What is wrong:** "Completed" is keyed on `lifecycle_status`, "Upcoming" on the
kick-off instant. The two are not complementary, so a row can be counted twice
or not at all. Measured with a three-row catalogue: `Real fixtures 3`,
`Completed 1`, `Upcoming 3` — the visible tiles claim four fixtures of three,
and the scheduled-but-past fixture appears in no tile. On a phone these six
tiles fill the first screen, so the contradiction is the first thing a reader
sees.

**Reproduce:** open `/OpenFooty_Data` with a catalogue containing a completed
fixture whose kick-off is in the future, or a scheduled fixture whose kick-off
has passed.

**Expected:** tiles a reader can add up, or labels that state their basis.

**Recommended correction:** derive both from one predicate, for example
completed = `lifecycle_status == "completed" and kickoff < now`, upcoming =
`kickoff >= now`, and add a "No kick-off / stale" tile for the remainder; or
rename the tiles to "Marked completed" and "Kick-off in future" so the overlap is
explicit.

**Suggested regression test:** a three-row catalogue in which one row is both
future and completed and one is past and scheduled; assert
`Completed + Upcoming + Other == Real fixtures`.

**Resolved (2026-12-27):** the period tiles are now "Kick-off passed" and
"Kick-off next 7 days", both derived from the kick-off clock alone, so
`Real fixtures == passed + next 7 days + undated + later`. A kick-off more than
seven days out is `later`, not upcoming; see `fixture_windows.py` and
`docs/UI_UX_REDESIGN_2026-12-26.md` §6.

## A4 — The Data page competition filter has a blank option (Medium)

**Where:** `pages/3_OpenFooty_Data.py:109-114`

```python
competition_names = sorted({str(row.get("competition_name") or "") for row in fixtures})
selected_competition = st.selectbox("Competition", ["All competitions", *competition_names])
```

**What is wrong:** a fixture with no competition name contributes the empty
string, which becomes a real dropdown entry. Measured: `AppTest` options
`['All competitions', '', 'League A']`; in the browser the option list is
`["All competitions", "", "Premier League"]` — an unlabelled 40 px row that
filters to "fixtures with no competition". The homepage picker does not have this
problem because `picker_filters.competition_options` (`picker_filters.py:51-59`)
discards blanks, so the same filter behaves differently on the two surfaces.

**Reproduce:** open `/OpenFooty_Data` with a fixture whose `competition_name` is
null and open the Competition selectbox.

**Expected:** no blank option; either omit the rows or label the option
"Competition unknown".

**Recommended correction:** call `picker_filters.competition_options(fixtures)`;
if unknown-competition rows must stay filterable, add an explicit
"Competition unknown" option mapped to the empty value.

**Suggested regression test:** render the page with a null-competition row and
assert no selectbox option is empty.

## A5 — Raw machine codes are shown to readers (Medium)

**Where:** `openfooty_neon_picker_ui.py:79-95` (the catalogue table),
`openfooty_neon_picker_ui.py:124-126` (the humanised form), and
`pages/3_OpenFooty_Data.py:120-125` (the filter options)

**What is wrong:** the table and the filter pass stored codes through untouched,
while the evidence header 30 lines later humanises the same field through
`_status_label` (`openfooty_neon_picker_ui.py:329-334`). Measured table cells:
`Lifecycle = scheduled/completed`, `Core inputs = core_inputs_present /
core_inputs_missing`; measured filter options: `core_inputs_missing`,
`core_inputs_present`, `unknown`. The evidence header for the same fixture says
"Model inputs: core inputs present".

**Reproduce:** open the homepage picker or `/OpenFooty_Data` and read the
"Lifecycle" and "Core inputs" columns, then the "Core-input status" filter.

**Expected:** one spelling of each state across the app, in words.

**Recommended correction:** apply `_status_label` inside `fixture_table_rows`
and when building the readiness filter options. Keep the stored code out of the
reader's vocabulary entirely.

**Suggested regression test:** assert no value in `fixture_table_rows(...)`
contains an underscore, and that the readiness options equal the humanised
labels.

## A6 — Five different messages describe one missing configuration (Medium)

**Where:** `pages/2_Prediction_Lab.py:134-143` (sidebar), `:227-241` (Upcoming),
`:259-260` (Prediction), `:347-348` (History), `:422-426` (Performance),
`:580-581` (Health)

**What is wrong:** with no database configured, the same condition produces one
sidebar warning, one error and four infos, and two of them assert something the
page cannot know. Measured with `AppTest`:

```
error : No database is configured, so the Lab cannot tell whether any forecast stages exist. ...
info  : No forecast is available.
info  : No forecast stages are stored yet.
info  : No database is configured, so ledger evaluation is unavailable. ...
info  : Database not configured; ledger counts are unavailable.
```

"No forecast stages are stored yet" and "No forecast is available" state a fact
about stored history that the Upcoming tab explicitly says cannot be known
without a database. A reader who lands on the History tab is told the store is
empty when the truth is "unknown".

**Reproduce:** run the page with `OPENFOOTY_PREDICTION_DATABASE_URL`,
`DATABASE_URL` and their secrets all unset, then visit each tab.

**Expected:** every tab distinguishes "no database configured" from "database
configured, nothing stored", with consistent wording.

**Recommended correction:** one helper returning `(level, message)` per
connection state — the pattern already used for drift in `drift_display_state`
(`openfooty_contract_drift.py:255-280`) — called from each tab's empty branch.

**Suggested regression test:** render with no database and assert (a) no element
contains "stored yet", and (b) the Upcoming, Prediction and History tabs all
contain the same connection sentence.

## A7 — The failure message names the wrong data source (Medium)

**Where:** `pages/2_Prediction_Lab.py:157-161`

```python
except Exception as error:  # noqa: BLE001 - page boundary
    st.error(
        "Prediction history could not be loaded from PostgreSQL: "
        f"{type(error).__name__}"
    )
```

**What is wrong:** the handler covers both the PostgreSQL and the SQLite path
(`load_stage_records(store_file, database_url=database_url or None)`), but the
text always says PostgreSQL. Measured with no database configured and a loader
failure: `Prediction history could not be loaded from PostgreSQL: TypeError`,
while the sidebar on the same screen says "History: local SQLite file only".

**Reproduce:** configure no lab database, make `load_stage_records` raise, load
the page.

**Expected:** the message names the source actually used, or nothing at all.

**Recommended correction:** `f"Prediction history could not be loaded
({type(error).__name__})"` before the source phrase, and append the source only
when `database_url` is set — `lab_connection_source` already knows which name
supplied it.

**Suggested regression test:** raise from the SQLite path and assert the text
contains neither "PostgreSQL" nor a credential.

## A8 — The Data page truncates the catalogue silently (Medium)

**Where:** `pages/3_OpenFooty_Data.py:42-48` versus
`openfooty_neon_picker_ui.py:300-302,414-418`

**What is wrong:** both surfaces request 1000 rows. The picker warns when the cap
is hit ("older fixtures are missing. Narrow the competition filter to see
them."); the Data page has no such check, so on a full catalogue it presents a
partial list as complete. `catalogue_is_truncated` is referenced only from the
picker (the single use is `openfooty_neon_picker_ui.py:414`).

**Reproduce:** render `/OpenFooty_Data` with a 1000-row catalogue; no warning
appears.

**Expected:** the same cap warning the picker shows.

**Recommended correction:** reuse `catalogue_is_truncated` and `CATALOGUE_LIMIT`
on the Data page instead of the literal `1000`.

**Suggested regression test:** a 1000-row catalogue produces one warning on the
Data page.

## A9 — The same catalogue UI is implemented twice and has already diverged (Medium)

**Where:**
- table rows: `openfooty_neon_picker_ui.py:79-95` versus `pages/3_OpenFooty_Data.py:156-175` (the same eleven columns)
- label: `openfooty_neon_picker_ui.py:50-55` versus `pages/3_OpenFooty_Data.py:176-183`
- filtering: `picker_filters.filter_rows` (`picker_filters.py:69-102`) versus `pages/3_OpenFooty_Data.py:127-148`
- period values: `picker_filters.PERIODS` versus the literal list at `pages/3_OpenFooty_Data.py:117`
- "Showing X of Y" caption: `openfooty_neon_picker_ui.py:410-413` versus `pages/3_OpenFooty_Data.py:151-154`
- security caption: `openfooty_neon_picker_ui.py:459-462` versus `pages/3_OpenFooty_Data.py:204-208`
- refresh: `openfooty_neon_picker_ui.py:359-362` (clears catalogue and selection) versus `pages/3_OpenFooty_Data.py:37-38` (cache only) versus `pages/2_Prediction_Lab.py:144-146` (cache plus `st.rerun()`)

**What is wrong:** these duplicates are the mechanism behind A3, A4, A5 and A8:
each fix must be made twice and has been made once. The refresh buttons even have
different labels for the same action.

**Reproduce:** diff the two code paths; or change the picker's period list and
watch the Data page keep the old one.

**Expected:** one implementation per widget, imported by both surfaces.

**Recommended correction:** move the table builder, label builder and filter row
into `openfooty_neon_picker_ui.py` (or a new `catalogue_view.py`), and let
`pages/3` keep only its metrics, drift banner and extra core-input filter.

**Suggested regression test:** assert `pages/3_OpenFooty_Data.py` imports
`fixture_table_rows` and does not build a fixture dict inline; a golden test that
renders both surfaces from one catalogue and compares the two frames is stronger.

## A10 — The contract probe runs with no loading indicator (Medium)

**Where:** `pages/3_OpenFooty_Data.py:63-68`

```python
drift = cached_read(
    st, database_url, "contract_drift",
    lambda: check_contract_drift(database_url),
)
```

**What is wrong:** `check_contract_drift` opens a connection and runs a catalogue
query (`openfooty_contract_drift.py:200-210`), and `database_connection.py`
retries three times with a 10 s connect timeout (`DEFAULT_ATTEMPTS = 3`,
`DEFAULT_CONNECT_TIMEOUT = 10`). The catalogue read above has a spinner (`:41`);
this one does not, and it runs after the page's main spinner has closed. On a slow
or unreachable database the page appears frozen for up to about 30 s, then again
after the 60 s cache TTL (`openfooty_neon_cache.py:16`).

**Reproduce:** point the app at a host that blackholes connections and open the
Data page; observe no spinner and no progress text between "Last fetched" and the
metrics.

**Expected:** visible progress, or the drift check deferred to an expander that
runs on demand.

**Recommended correction:** wrap the call in
`with st.spinner("Checking the Neon view contract…"):`, and consider moving it
into an expander whose body runs only when opened.

**Suggested regression test:** a Playwright timing assertion that a spinner is
visible within 300 ms of load when the probe is slow; in `AppTest`, at minimum a
source-level assertion that the `check_contract_drift` call sits inside a
`st.spinner` block.

## A11 — One browser, two entry points, two feature sets (Medium)

**Where:** `app.py:236` (homepage renders the full picker) versus
`pages/3_OpenFooty_Data.py` (a second browser of the same data)

**What is wrong:** both surfaces list the same catalogue, select a fixture and
render the same evidence tabs. They differ in ways a reader cannot predict: the
picker has "Sort by", the truncation warning, better empty states and the fixture
period filter, while the Data page has volume metrics, a core-input filter and
the drift banner. The homepage also hides its browser inside an expander headed
"OpenFooty Neon canonical data — read-only" (`openfooty_neon_picker_ui.py:345`),
so the first control a visitor sees is "Refresh Neon fixtures" under an
operator-facing heading.

**Reproduce:** compare the two pages; there is no link from the Data page back to
the picker, or from the Lab to either.

**Expected:** a landing page that orients and links, and one browser.

**Recommended correction:** keep `pages/3` as the browser (it has the metrics and
the status banner), reduce the homepage to title, status summary and links, and
delete the duplicate picker render. If the picker must stay on the homepage, give
both surfaces the same filter set.

**Suggested regression test:** once consolidated, assert `app.py` does not call
`render_openfooty_neon_picker`.

## A12 — No path to a fixture that has no stored stage (Medium)

**Where:** `pages/2_Prediction_Lab.py:164` (`fixtures = fixture_ids(records)`) and
`:227-241` (the empty state)

**What is wrong:** the Lab's fixture list is built from stored stage records, so a
fixture that exists in the catalogue but has no forecast cannot be selected —
which is exactly the fixture a reader wants to ask about ("why is there no
forecast for Saturday?"). The only guidance offered is a developer command: "run
`scripts/run_prediction_stage.py --database-url` to record an early stage"
(`:230-234`). The reason such a fixture has no forecast is already computed
elsewhere: `evidence_caveats` (`openfooty_neon_picker_ui.py:312-326`) lists the
missing components per fixture on the Data page.

**Reproduce:** have a catalogue fixture with no stored stage; the Lab's fixture
selectbox does not list it and no tab explains why.

**Expected:** either the Lab lists catalogue fixtures with a "no forecast" state
and the caveats, or its empty state points the reader to the Data page rather
than to a CLI command.

**Recommended correction:** keep the Lab's stored-stage scope (it is the honest
one), but replace the CLI sentence with a link to the Data page fixture evidence,
which already explains the missing inputs.

**Suggested regression test:** with no records and a configured database, assert
the empty state contains a link to `/OpenFooty_Data` and no `scripts/` command.

## A13 — The homepage navigation entry is called "app" (Low)

**Where:** `app.py` filename; measured sidebar navigation
`['app', 'Prediction Lab', 'OpenFooty Data']` at 1440x900

**What is wrong:** Streamlit derives the entry label from the filename, so the
home page appears in the sidebar as "app" next to two human labels.

**Reproduce:** open the app at desktop width and read the sidebar navigation.

**Expected:** "Home" or "Overview".

**Recommended correction:** renaming `app.py` changes the deployment start
command and static paths (`build_info`, `render.yaml`), which this audit must not
touch. Do it only with the owner's approval, together with the deployment change.
A code-only alternative is `st.navigation`/`st.Page`, which is a larger refactor
and belongs in its own change.

**Suggested regression test:** once renamed, assert the first navigation entry
label is not "app".

## A14 — Operator detail is printed on the public landing page (Low)

**Where:** `app.py:189` and `app.py:193-199`

**What is wrong:** every visitor sees `Deployment build:
openfooty-neon-picker unknown-commit` and, whenever `GITHUB_REPORT_TOKEN` is
absent (the normal local and preview case), a five-line paragraph about Render
telemetry, `/app/static/build.json` and release verification. Measured on the
local deployment: both are present above the page links.

**Reproduce:** run the app without `GITHUB_REPORT_TOKEN`.

**Expected:** the landing page carries product information; build and telemetry
detail live behind a "Status" expander or a separate page.

**Recommended correction:** move both behind one collapsed expander
("Deployment status") or onto the Data page footer next to the existing security
caption.

**Suggested regression test:** the landing page contains no "static/build.json"
string outside an expander.

## A15 — Two messages for the same missing URL on the homepage (Low)

**Where:** `app.py:177-182` and `openfooty_neon_picker_ui.py:351-357`

**What is wrong:** the same condition produces a warning ("Data source: Neon
read-only URL not configured — the picker is disabled.") and, inside the expander,
an info with instructions ("Add OPENFOOTY_APP_READONLY_DATABASE_URL to Streamlit
Secrets to enable the read-only OpenFooty Neon fixture picker."). Two severities,
two sentences, one cause.

**Reproduce:** run the app with no read-only URL configured.

**Expected:** one message that says what is missing and what to do.

**Recommended correction:** delete the page-level warning and keep the
instructive info, or feed both from one helper.

**Suggested regression test:** exactly one element on the landing page mentions
`OPENFOOTY_APP_READONLY_DATABASE_URL`.

## A16 — Probability deltas have no unit (Low)

**Where:** `prediction_lab_view.py:78-79`, rendered at
`pages/2_Prediction_Lab.py:369-379`

**What is wrong:** `pp_delta` returns `"+1.2"` and the header is "Home Δ", while
every probability on the same page is a percentage. The column is percentage
points; a reader can reasonably read it as a ratio.

**Reproduce:** open a fixture with more than one stage and read the change table.

**Expected:** `+1.2 pp`, or a header that says "Home Δ (pp)".

**Recommended correction:** suffix " pp" in `pp_delta`, or rename the headers.

**Suggested regression test:** `pp_delta(0.012) == "+1.2 pp"`.

## A17 — A kick-off metric shows the word "started" (Low)

**Where:** `prediction_lab_view.py:48-57`, rendered at
`pages/2_Prediction_Lab.py:246-249`

**What is wrong:** `days_until` returns `"started"` for a past kick-off, and the
caller labels the tile "Kickoff", so the tile reads "Kickoff: started" with no
time. For a settled fixture the reader gets no interesting value at all.

**Reproduce:** select a fixture whose kick-off has passed.

**Expected:** either the elapsed or absolute time, or a tile labelled "Time to
kick-off" so "started" reads as an answer.

**Recommended correction:** keep `days_until` for the countdown, and show the
kick-off itself (`record["kickoff_at_utc"]`) when it is in the past.

**Suggested regression test:** a past kick-off renders a timestamp, not
"started", under a "Kickoff" label.

## A18 — Section headings are bold paragraphs for assistive technology (Low, accessibility)

**Where:** `pages/2_Prediction_Lab.py:402,471,489,508,513,529` (six
`st.write("**…**")`) and `openfooty_neon_picker_ui.py:147,275` (two
`st.markdown("**…**")`)

**What is wrong:** these are visual headings ("Probability mapping validation",
"By competition", "Error attribution", "Readiness preflight", "Tactical
assessments") rendered as bold text inside a paragraph. Screen-reader heading
navigation skips them, and the visual hierarchy differs from the `st.subheader`
used elsewhere on the same pages.

**Reproduce:** inspect the rendered DOM: `<p><strong>By competition</strong></p>`
rather than an `h2`/`h3`.

**Expected:** real headings.

**Recommended correction:** `st.subheader(...)` or `st.markdown("### …")` for each
of the eight.

**Suggested regression test:** assert the Lab renders no `st.write` call whose
value starts with `**`, and that the heading count matches the sections.

## A19 — JSON dumps are unreadable on a phone (Low, mobile)

**Where:** `openfooty_neon_picker_ui.py:268` (tactical profile),
`pages/3_OpenFooty_Data.py:76-77,80-81` (drift details)

**What is wrong:** raw JSON blocks are long, horizontally scrolling and
unstructured at 390 px, and the tactical tab already states the same profile in a
heading line above. On a phone the block dominates the tab.

**Reproduce:** open the Tactics tab at 390x844.

**Expected:** the summary first, raw payload on request.

**Recommended correction:** wrap `st.json` in a collapsed `st.expander("Raw
payload")`.

**Suggested regression test:** no `st.json` call renders outside an expander.

## A20 — Container width jumps between pages (Low, visual consistency)

**Where:** `app.py:185` (`layout="wide"`), `pages/2_Prediction_Lab.py:66` and
`pages/3_OpenFooty_Data.py:20` (`layout="centered"`)

**What is wrong:** measured content width at 1440x900: homepage 1140 px, Data page
736 px. The same eleven-column catalogue table is rendered at both widths, and
the layout shifts when a reader moves between pages. This may well be deliberate;
it is recorded because the audit asked for visual consistency, and because the
narrow container is what makes the A1 tab overflow as tight as it is.

**Reproduce:** open the homepage and then the Data page at 1440x900 and compare
the left edge.

**Expected:** one deliberate choice.

**Recommended correction:** decide per page and document it — wide for the two
catalogue surfaces, centered for the Lab — or make all three centered and let the
tables scroll.

**Suggested regression test:** none needed; this is a visual decision.

## A21 — Refresh controls disagree in label and in effect (Low)

**Where:** `openfooty_neon_picker_ui.py:359-362`,
`pages/3_OpenFooty_Data.py:37-38`, `pages/2_Prediction_Lab.py:144-146`

**What is wrong:** three controls, two labels ("Refresh Neon fixtures", "Refresh
data" twice), two placements (inline, sidebar), and no confirmation on any of
them. The Lab's also clears widget state via `st.rerun()`; the Data page's clears
only the read cache.

**Reproduce:** click each in turn; nothing tells the reader the refresh happened,
beyond the "Last fetched" caption quietly changing.

**Expected:** one label, one behaviour, one confirmation.

**Recommended correction:** a shared `refresh_button(st, label="Refresh data")`
that clears the cache, resets dependent widget keys and calls
`st.toast("Refreshed")`.

**Suggested regression test:** after a click, a toast or a changed "Last fetched"
caption is present.

## A22 — Upload failures expose raw exception text (Low)

**Where:** `app.py:220-224` and `app.py:225-229`

**What is wrong:** these banners print `str(upload_error)` directly, while every
other failure surface withholds the message ("The underlying message is withheld
because it can include connection strings or SQL text.",
`pages/2_Prediction_Lab.py:386-389,445-448,587-590`). An HTTP client error can
carry a URL, and the redaction helper only guards the uploaded trace
(`_redact_runtime_trace`, `app.py:67-74`), not this banner.

**Reproduce:** make `upload_report_to_github` raise while `GITHUB_REPORT_TOKEN` is
set, then reload.

**Expected:** the exception class only, consistent with the rest of the app.

**Recommended correction:** use `type(error).__name__`, or pass the message
through `_redact_runtime_trace` first.

**Suggested regression test:** an upload failure whose message contains a token
renders no token.

---

# B. Recommendations (not defects — judgement calls for the owner)

**B1 — Give the Lab a "no forecast for this fixture" view** once A12 is decided:
list catalogue fixtures, not only stored ones, and show the caveats that already
exist. This is a product decision, not a bug.

**B2 — Replace the long "Inspect fixture evidence" selectbox with a
search-first control** (`openfooty_neon_picker_ui.py:438-440`,
`pages/3_OpenFooty_Data.py:184`). At the 1000-row cap the list is enormous on a
phone. Streamlit's selectbox accepts typing, but nothing tells the reader that. A
caption ("type to search") would be the minimal change.

**B3 — Add an active-filter summary and a clear-all control**
(`openfooty_neon_picker_ui.py:389-402`, `pages/3_OpenFooty_Data.py:110-125`). Four
filters with no reset affordance beyond clearing a text box by hand.

**B4 — Show the Data page's core-input distribution as one chart instead of six
tiles** (mobile density; `pages/3_OpenFooty_Data.py:95-102`). Six stacked tiles
consume the first screen at 390 px, measured.

**B5 — De-duplicate the dynamic-state block** that appears in both the Prediction
tab (`pages/2_Prediction_Lab.py:306-343`) and the Health tab (`:597-612`), in two
different formats for the same artifact. One block, linked from the other.

**B6 — Consider a shared `display_frame`/`_table` helper for all three surfaces.**
The Lab has one (`pages/2_Prediction_Lab.py:71-77`); the picker and the Data page
each call `st.dataframe(pd.DataFrame(...))` directly, with their own Arrow-safety
logic (`openfooty_neon_picker_ui.py:58-76` versus `prediction_lab_view.py:20-36`).
Two implementations of the same protection will drift.

---

# C. Checked and found sound (so nobody re-investigates)

| Area | Result |
| --- | --- |
| Homepage at 390 px | no horizontal overflow, no clipped text (`docScroll == docClient == 390`) |
| Data page at 390 px | no overflow; the 2- and 3-column rows stack to full width |
| Lab tab bar at 390 px | 358/358, exactly fits |
| Lab grids at 390 px | render as scrolling dataframes, 358/324 px inside a 358 px column |
| Picker filter row at 390 px | three selectboxes stack to full width, no clipping |
| Filtering out the selected fixture | Streamlit resets the selectbox to the first remaining fixture; no exception |
| Empty catalogue | distinct, sensible message on both surfaces |
| Empty "upcoming" period | distinct message from "no filter match" (picker, `:419-430`) |
| Error rendering | exception class only, with an expander for safe diagnostics |
| Evidence tabs when a fixture has no results or statistics | one explicit info per tab, no blank panels |
| Lab "no database" versus "database, no stages" | distinguished on the Upcoming and Performance tabs (the other tabs are A6) |
| Competitions list on the homepage | blanks excluded (`picker_filters.competition_options`) |
| Deep link to a fixture in a fresh session | works |
| "Last fetched (UTC)" caption | reports the read it follows; not stale (checked with an injected clock) |

# D. Out of scope, observed only

- The deployed Lab reports "The database returned no forecast stages" against the
  production prediction database. That is a pipeline fact, not a UI defect.
- "Upcoming core-input ready 1/3" (`pages/3_OpenFooty_Data.py:100`) carries a
  data-completeness meaning; this audit evaluated how it is presented, not
  whether the underlying status is correct.

# E. Suggested order of work

1. A1 — one-line label change, fixes both surfaces.
2. A2 — a broken promise in the UI text.
3. A9, then A3, A4, A5, A8 — consolidate first so the four corrections are made
   once.
4. A6 and A7 — message consistency in the Lab.
5. A10, A11, A12 — feedback, navigation and the missing-fixture gap.
6. Low items in any order.

---

# F. Implementation status (2026-12-15)

Every finding in sections A and B now has a decision. The fixes are pinned by
`tests/test_ui_audit_regressions.py`: 33 of its 34 tests fail against the code
this audit measured, and the thirty-fourth exercises `ui_shared`, which did not
exist then. `ui_shared` absorbed `picker_filters.py`, so the shared surface grew
by no module: the app-surface guard in `tests/test_module_boundary.py` still
holds at 23.

| Item | Status | What changed |
| --- | --- | --- |
| A1 | Fixed | Evidence tabs are `Result / Team / Player / Availability / Tactics`. Measured again at 390x844: tablist 324/324 on the homepage and 358/358 on the Data page, against 400/324 before. |
| A2 | Fixed | The `fixture` parameter is applied to the widget state when it has changed since this session last applied it, so a followed link and the browser Back button both win, and a reader's own choice is still written back to the URL. |
| A3 | Fixed | The period tiles are derived from the kick-off alone (`Real / Kick-off passed / Kick-off in future`) so they add up; the lifecycle flag and undated rows are stated in the caption beneath them. |
| A4 | Fixed | A fixture without a competition contributes no blank option. |
| A5 | Fixed | `fixture_display_rows` humanises stored codes for rendering, booleans read Yes/No, a missing status reads "unknown", and the readiness filter offers phrases instead of `core_inputs_present`. The row itself keeps the stored value, so a filter and a test still reason about the fact rather than the wording. |
| A6 | Fixed | `ledger_notice` and `empty_history_notice` give one wording per condition on all five tabs, and the "no stages" sentence is the same in Upcoming, Prediction and History. |
| A7 | Fixed | The load failure names the source that failed (or "from PostgreSQL" only when that is where it read) and never calls a local SQLite failure a PostgreSQL failure. |
| A8 | Fixed | The catalogue cap is reported, and the reader is told that narrowing the competition filter reveals the rest. |
| A9 | Fixed | `pages/3_OpenFooty_Data.py` uses `fixture_table_rows`, `fixture_label`, `showing_text`, `competition_options` and `readiness_options`; the second table and the hardcoded period list are gone. |
| A10 | Fixed | The contract probe runs inside `st.spinner("Checking the Neon view contract…")`. |
| A11 | Partly fixed | The expander is now "Fixture browser — read-only". The picker still opens as an expander rather than a first-class page, and the two entry points still differ in their sort/period controls; merging them needs a product decision about what the homepage is for. |
| A12 | Fixed | When the Lab has a readable database but no stored stages, it says so and links to the fixture browser. |
| A13 | Not changed | The `/app` path comes from the entry-point filename. Renaming it would break every existing link and the deployment's URL checks, while the visible label already reads "Prediction Lab". |
| A14 | Fixed | `Deployment status` expander holds the build tag and the telemetry note. |
| A15 | Fixed | One status line, starting "Data source:", names the setting and the fix; the picker stays silent about it by default. |
| A16 | Fixed | The unit is named once in the column header (`Home Δ (pp)`), so every cell carries it without the text repeating in each one. |
| A17 | Fixed | `kickoff_summary` shows the instant and "ended" for a started match and keeps the countdown for a future one. |
| A18 | Fixed | Sections are `st.subheader`; no `st.write("**…**")` heading remains in the app. |
| A19 | Fixed | The tactical profile JSON is inside an expander, and no raw payload renders inline. |
| A20 | Fixed | All three pages pin `layout="centered"`. |
| A21 | Fixed | One `refresh_button` with one label and one toast, used by all three surfaces. |
| A22 | Fixed | Upload failures pass through `_redact_runtime_trace` and are cut at 300 characters. |
| B2 | Done | "Type in the box to search the list." |
| B3 | Done | `Clear filters` on both surfaces. |
| B5 | Done | One `_dynamic_state` loader and one issue renderer serve both tabs. |
| B6 | Done | `ui_shared.display_frame`; `prediction_lab_view.display_frame` re-exports it. |
| B1 | Deferred | A "no forecast for this fixture" view is a product decision about listing catalogue fixtures the Lab cannot score; A12 now gives the reader a route instead of a dead end. |
| B4 | Deferred | Replacing six tiles with a chart needs a plotting dependency; the tiles were made additive and are now the honest numbers, which was the defect. |

Verification after the change: 1627 tests pass (4 skipped, 474 subtests), the
suite's coverage floor reports 84% on application code with `ui_shared` at 90%,
`deployment_smoke_check.py` passes 88 of 88 checks, and the 390x844 measurement
above was repeated against the fixed pages. No prediction algorithm, feature,
readiness rule, stage rule, schema, credential or production data was touched.

## G. Auditor reconciliation (2026-12-23)

The independent auditor rejects a change set that removes a test assertion with
no identical replacement, and it was right about this branch: nine guards had
been rewritten rather than kept. Eight are restored verbatim, with the behaviour
they protect made stronger; one cannot be restored as written.

| Guard | Why it moved | Where it stands |
| --- | --- | --- |
| `metric[:2] == ["1", "0"]` | the period tiles were re-ordered to make them add up | restored: the tiles now read Real / Kick-off passed / Kick-off in future, and the full triple is pinned as well |
| `rows[0]["Core inputs"] == "core_inputs_present"` | A5 humanises stored codes | restored: `fixture_table_rows` keeps the stored code, `fixture_display_rows` renders the phrase, and both are pinned |
| `pp_delta(-0.05) == "-5.0"` | A16 needs the unit to be visible | restored: `pp_delta` is unit-free and the column header reads `Home Δ (pp)` |
| `pp_delta(0.1234) == "+12.3"` | same | restored, plus a test that the Lab header names the unit |
| `assertFalse(rows[0]["Away profile"])` | A5 renders booleans as words | restored: the row carries the boolean and the display row reads "No" |
| `len(app.dataframe) >= 4` | a record blocked on the V1 input contract carries no component scores, so the Lab renders three grids | restored: the four-grid test renders a record with an approved contract; a separate test renders the blocked record and pins three grids plus the named blocker |
| `"**Readiness preflight**" in st.markdowns` | A18 requires that bold paragraph to become a real heading | **replaced, not restored**: the heading is asserted as a subheader and the bold paragraph is asserted absent. The original line asserted the defect A18 removes, so no honest replacement can be identical |
| `"render_openfooty_neon_picker(st)" in statements` | the homepage passed an extra argument | restored: the picker is silent about a missing URL by default (A15) and the homepage calls it with one argument |
| `len(APP_MODULES) <= 23` | a new shared module was added | restored: `picker_filters` folded into `ui_shared`, so the app surface grew by no module |

The single remaining auditor finding is the A18 guard above. Clearing it means
either keeping the bold-paragraph heading, which re-introduces the accessibility
defect, or refining the auditor rule so a paired `assertNotIn` plus a real
heading counts as an equivalent replacement.
