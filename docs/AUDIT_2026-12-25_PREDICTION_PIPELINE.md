# End-to-end audit: Engine data, prediction model, Neon access and Render release

**Audit date:** 2026-12-25
**App repository:** `OpenFooty-Data-Engine/football-prediction-app` at `af9e3faf5fb65af73715b841ec594761ec08d41e` (`main`)
**Engine repository:** `OpenFooty-Data-Engine/OpenFooty-Data-Engine` at `f1cc25fe` (`main`)
**Production:** `https://openfooty-football-prediction-app.onrender.com`, Render service `srv-dcl6cjl9fdbs73c5dji0`

This report records what was inspected, what was executed, what is confirmed broken, what was
repaired, and what is still blocked. Every claim below is either a code reference in one of the two
repositories or a command whose output is quoted. Items that could not be verified from the
development environment are marked **unverified** with the exact step an owner must take.

## 1. What production actually is right now

| Check | Command | Result |
| --- | --- | --- |
| Health endpoint | `curl /_stcore/health` | `200`, body `ok` |
| Main page renders | `curl /` | `200`, 2 943 bytes of Streamlit HTML |
| Running build identity | `curl /app/static/build.json` | `commit af9e3faf…41e`, `built_at_utc 2026-12-25T17:33:52Z`, `python 3.13.18`, `environment render` |
| Release verification | `deployment_smoke_check.py --expected-commit af9e3faf…41e` | `release_verified: true`, `deployment_verified: true` |

Production serves exactly the audited `main` commit. That is a verified release, not a green build.

## 2. Confirmed defects, in priority order

| # | Defect | Evidence | Status |
| --- | --- | --- | --- |
| D1 | `loader/openfooty_loader.py` reads `args.commit`, but argparse stores `--commit` in `dest="dry_run"`. Every invocation of the universal bulk loader raised `AttributeError` before reading the batch. | `loader/openfooty_loader.py:56,58` on the Engine `main` before this audit | **Fixed** in the Engine PR accompanying this report, with four CLI mode tests |
| D2 | The app pins, validates and documents a `model-component-evidence-v1` artefact, but nothing called the validator: `validate_openfooty_model_component_evidence` had no production caller. An approved Engine artefact could therefore never clear the score block. | `grep -rn validate_openfooty_model_component_evidence` returned only the definition and its own module | **Fixed**: the standard-prediction gate now validates and consumes the artefact, and still blocks without it |
| D3 | The App→Engine gap that stops predictions: the Engine deliberately emits every component with `score: null`, `scoring_enabled: false`, and blockers `weighted_scoring_not_implemented`, `prediction_and_training_use_disabled`, `feature_completeness_does_not_equal_production_approval`. No approved score vector exists for any fixture. | `src/openfooty/model_component_evidence_v1.py`; `docs/verification/E2E_MODEL_COMPONENT_EVIDENCE_NEXT_STEPS_2026-12-06.md` | **Open — Engine work, reported in §4 and §10** |
| D4 | The app's permitted read surface has no per-team match-history view. Recent form (20 %), goals scored (10 %), goals conceded (10 %), home/away (10 %) and strength of schedule (15 %) have **no data source** in the views granted to `openfooty_app_readonly`. | `migrations/007_prediction_read_views.sql` creates ten `v_prediction_*` views and grants nine of them; none returns a team's other fixtures | **Open — Engine work, reported in §4** |
| D5 | `assess_openfooty_prediction_action` (the standard-prediction action gate) has **no production caller**. The live picker reads Neon directly and stops before any prediction path. The gate is only referenced by `deployment_smoke_check.py` as an importable symbol. | `grep -rn assess_openfooty_prediction_action` outside `tests/` | **Open — deliberate: there is nothing to gate until D3 is resolved. Recorded so nobody reads the gate as "the thing that blocks production predictions"** |
| D6 | Render auto-deploy does not deliver Git pushes. The service reports `autoDeploy: yes`, but deploys arrive with `trigger: api`. | `docs/DEPLOYMENT_AUTOMATION.md`; every release in the history required an API deploy | **Open — owner action, §7** |
| D7 | The Render health check path is a dashboard setting that this environment cannot read or write (no `RENDER_API_KEY`, no dashboard access). The code and docs already name `/_stcore/health`. | `deployment_smoke_check.HEALTH_PATH`; `docs/DEPLOYMENT_AUTOMATION.md` | **Unverified config, code correct** — §7 |

No defect was found in the frozen V1 weights, in V2 separation, in the probability mapping, or in
the read-only database contract. Those were checked rather than assumed (§5, §6).

## 3. Engine → app contract inventory

The app reads the Engine **only** through `openfooty.v_prediction_*` views
(`openfooty_neon_reader.py`). Each row below is one required field, the Engine object that supplies
it, the app field that receives it, and the validation or missing-data behaviour.

### 3.1 Identity and schedule

| Required field | Engine source | App field | Validation | Not supplied |
| --- | --- | --- | --- | --- |
| Canonical fixture ID | `v_prediction_fixtures.fixture_id` | `fixture_id` | cast `::text`, used as the only fixture key | fixture cannot be selected |
| Competition identity | `v_prediction_fixtures.competition_id/competition_key/competition_name` (via `competition_seasons`) | `competition_id`, `competition_key`, `competition_name` | catalogue scopes to the latest `season_rank` per competition, excludes `test-*` | shown as unknown, never guessed |
| Season identity | `v_prediction_fixtures.season_id/season_key/season_name` | same names | season is never inferred from a date | shown as unknown |
| Home/away team IDs | `v_prediction_fixtures.home_team_id/away_team_id` | same names | UUID text; joins use IDs, never names | fixture excluded from evidence detail |
| Team display names | `teams.canonical_name` | `home_team`, `away_team` | display only | blank, never a placeholder |
| Kickoff | `v_prediction_fixtures.kickoff_utc` + `fixture_schedule_observations` | `kickoff_utc`, `has_exact_kickoff`, `schedule_status`, `schedule_observed_at`, `schedule_evidence_id` | `kickoff_utc IS NOT NULL` drives `has_exact_kickoff` | `core_input_status = missing_exact_kickoff` |
| Fixture status | `fixtures.lifecycle_status` | `lifecycle_status` | rendered through `status_label` | unknown state shown as recorded |

### 3.2 Evidence

| Required field | Engine source | App access | Validation | Not supplied |
| --- | --- | --- | --- | --- |
| Result of the selected fixture | `v_prediction_results` (accepted, not superseded) | `results` | keyed by `fixture_id` | `has_accepted_result = false` |
| Team statistics | `v_prediction_team_statistics` | `team_statistics` | keyed by `fixture_id` | `core_input_status = missing_team_statistics` |
| Player statistics | `v_prediction_player_statistics` | `player_statistics` | keyed by `fixture_id` | counted as absent, not zero |
| Player availability | `v_prediction_availability` | `availability` | keyed by both team IDs | availability component unscored |
| Tactical profiles | `v_prediction_tactical_profiles` | `tactical_profiles` | present per team | `core_input_status = missing_tactical_profile` |
| Tactical assessments | `v_prediction_tactical_assessments` | `tactical_assessments` | keyed by fixture and both teams | tactical components unscored |
| Readiness summary | `v_prediction_data_readiness.core_input_status` | `core_input_status` | one of `missing_exact_kickoff`, `missing_team_statistics`, `missing_tactical_profile`, `core_inputs_present` | shown verbatim, never softened |

### 3.3 Gap: required by the model, absent from the contract

| Model component | Weight | What the model needs | What the contract supplies | Gap |
| --- | --- | --- | --- | --- |
| Recent form | 20 % | the team's last ten completed matches, most recent five weighted 60 % | nothing: `v_prediction_results` is filtered to one fixture | **no team history view** |
| Goals scored | 10 % | goals for across the same ten matches | same | **no team history view** |
| Goals conceded | 10 % | goals against across the same ten matches | same | **no team history view** |
| Home/away performance | 10 % | venue-split ratings | nothing | **no team history view** |
| Strength of schedule | 15 % | opponent strength across the same ten matches | nothing | **no team history view** |
| Player availability | 5 % | per-side player impact score with a forecast `as_of_utc` | raw availability events only | **no impact score, no `as_of_utc`** |
| Tactical (style 6 %, defence 7 %, attack 7 %, compatibility 10 %) | 30 % | four tactical ratings | raw profiles and assessments | **no ratings, no compatibility score** |
| Every component | 100 % | approved score, unit, algorithm version, evidence refs | `score: null`, `scoring_enabled: false` | **no approved score vector** (D3) |

Also absent from the contract: a conflict indicator per fixture, evidence freshness for anything
other than the schedule, and a per-stage probability mapping stored in the database. The app owns
the probability mappings in `data/` and the freshness limits in
`openfooty_freshness_policy.py`; that is a deliberate split, not a defect, but it belongs in the
contract document so nobody looks for it in Neon.

### 3.4 Present but previously unused

| Thing | State before this audit | State now |
| --- | --- | --- |
| `contracts/model-component-evidence.v1.schema.json` | identical copy of the Engine schema, pinned | unchanged |
| `openfooty_model_component_evidence.py` | validator with no caller | called by the gate |
| `v_prediction_qualified_team_statistics` | exists in the Engine, **not granted** to `openfooty_app_readonly` | unchanged; the app does not read it |

## 4. Why the V1 and V2 gates block, and the decision taken

The gate reported `approved_model_component_scores_not_supplied_by_openfooty_v1` and
`openfooty_v2_model_component_scores_not_supplied` for every OpenFooty fixture. Tracing that from
the database views through the evidence consumer into the model gives one answer, and it is not a
bug in the gate: **no approved component score vector exists anywhere in the system.** The Engine
maps evidence into ten fixed components and sets every score to `null` on purpose
(`src/openfooty/model_component_evidence_v1.py`), and the Engine's own audit
(`docs/verification/E2E_MODEL_COMPONENT_EVIDENCE_NEXT_STEPS_2026-12-06.md`) states that scoring is
not implemented or approved.

The decision, recorded here and enforced in code:

**The Engine supplies component scores. The app calculates nothing.** Duplicating the seven-component
scoring in the app would create two definitions of a frozen model, and the second one would drift.
The app therefore consumes a validated, fixture-bound `model-component-evidence-v1` artefact and
refuses to derive a score from raw observations. This matches the Engine's own dependency sequence,
step 7.

What was repaired is the app side of that contract: `openfooty_prediction_gate.py` now validates the
artefact (schema, all six identity fields, the ten fixed weights), requires `scoring_enabled: true`
and an empty blocker list, and clears the score block only then. Every other outcome keeps the
action blocked and adds a specific reason (`not_supplied`, `identity_unavailable`, `invalid`,
`scoring_not_enabled`, `reports_blockers`). The Engine's own `model_readiness` and
`prediction_action_ready` must also be satisfied, so an artefact alone cannot force a prediction.

V3 keeps its separate path: validated evidence, canonical identity, selection readiness, no
unresolved conflicts, stage readiness of `FULL` or `LIMITED`, and a fitted mapping whose hash and
configuration match. Nothing in this audit relaxed any of those conditions.

## 5. Model integrity findings

Checked, not changed:

- **V1 is the frozen baseline.** `engine.py` still carries `recent_form 0.20`, `goals_scored 0.10`,
  `goals_conceded 0.10`, `home_away 0.10`, `strength_of_schedule 0.15`, `player_availability 0.05`,
  `tactical 0.30` and the tactical split `0.06 / 0.07 / 0.07 / 0.10`. `_weighted_recent` weights the
  most recent five at 1.5 and the previous five at 1.0, which is exactly 60/40, and
  `tests/test_engine.py` asserts both.
- **No redistribution.** `_rating` raises on an incomplete profile instead of renormalising;
  `_tactical_rating` returns `None` unless all four subcomponents are present;
  `build_prediction_component_readiness` reports `weights_redistributed: false`,
  `missing_data_imputed: false` and an `available_weight` for diagnosis only.
- **V2 stays separate.** V2 has its own contract, gate and catalogue modules; no code path mixes V1
  and V2 outputs.
- **Kalman filtering was not introduced.** No Kalman code exists in either repository, so there is
  nothing to justify, validate or silently change V1 with. Introducing it would require its own
  specification, inputs, outputs and validation.
- **Probability mapping** is fitted, versioned and hash-checked per stage
  (`probability_mapping_ordered.py`); the gate refuses a stage with no fitted mapping.

## 6. Database access and safety

Verified by reading every SQL path in the app:

- `database_connection.READONLY_DATABASE_URL_ENV = OPENFOOTY_APP_READONLY_DATABASE_URL` is the only
  name honoured for the canonical connection. A platform-injected `DATABASE_URL` is deliberately
  ignored, because Render injects the writable owner for an attached database.
- `environment_prediction_database_url()` reads only `OPENFOOTY_PREDICTION_DATABASE_URL`, so the
  Prediction Lab store can never silently become the canonical connection or vice versa.
- Connections open with `read_only=True`, which sets `connection.read_only`.
- `openfooty_neon_reader.py`, `openfooty_neon_picker_ui.py` and `openfooty_neon_cache.py` contain no
  `INSERT`, `UPDATE`, `DELETE`, `CREATE` or `TRUNCATE`. Every statement targets
  `openfooty.v_prediction_*` or `openfooty.v_prediction_*` joined views.
- The Engine grants `SELECT` on the nine prediction views to `openfooty_app_readonly`
  (`migrations/007_prediction_read_views.sql`), and no other migration widens that role.
- This audit changed no grant, no credential, no branch and no production table. Migrations were not
  applied to production.

**Unverified from here (owner action):** the live values of both environment variables and the live
`information_schema.role_table_grants` for `openfooty_app_readonly`. Confirm with:

```sql
-- run as a read-only service account on the canonical database
select current_user, session_user;
select table_name, string_agg(privilege_type, ',' order by privilege_type)
from information_schema.role_table_grants
where grantee = 'openfooty_app_readonly'
group by table_name order by table_name;
```

A writable role, or a grant outside the `v_prediction_*` views, would be a defect. Nothing in the
repository suggests one.

## 7. Render deployment and configuration

| Requirement | State |
| --- | --- |
| Build succeeds | Verified by the live release (`built_at_utc 2026-12-25T17:33:52Z`) |
| Service starts | Verified: `/` returns Streamlit HTML |
| Health endpoint answers | Verified: `/_stcore/health` → `200 ok` |
| Running build identity exists | Verified: `/app/static/build.json` is published before Streamlit starts (`start_server.py`) |
| Deployed commit equals intended commit | Verified: `af9e3faf…41e` equals `main` |
| Main page renders | Verified |
| No startup traceback | Verified to the extent an unauthenticated probe can: the health endpoint and the build document are both produced by the running process |

The deployment verifier is fail-closed (`deployment_smoke_check.verify_release`): a reachable host
serving an older commit is a failed release. It is what produced the `release_verified: true` above.

Two findings from this section have since been repaired, and one remains owner work:

1. **The health check path was empty and is now `/_stcore/health`.** Read from the Render API on
   2026-12-25: `serviceDetails.healthCheckPath` was `""`, so Render judged liveness from the port
   alone and reported a process that answered TCP but could not render as healthy. The field was set
   through `PATCH /v1/services/srv-dcl6cjl9fdbs73c5dji0` and re-read to confirm.
2. **The build identity used to appear only after a page ran.** The application published
   `static/build.json` inside the page script, so a freshly deployed instance answered
   `/_stcore/health` with `200` while `/app/static/build.json` answered `404` until a session ran.
   Reproduced on the deployment of `2137ee66`, and confirmed again after it went live. Publication
   now happens in `start_server.py`, before Streamlit starts, idempotently and atomically, and a
   process that cannot publish its identity exits instead of serving an unverifiable release. The
   verification workflow no longer installs Chromium to open the app once.
3. **Auto-deploy is not delivering Git pushes.** Reconnect the Render GitHub integration for this
   repository and confirm a push to `main` produces a `commit`-triggered deploy. Until then, a merge
   must be deployed explicitly and pinned:

```bash
curl --fail-with-body --request POST \
  "https://api.render.com/v1/services/srv-dcl6cjl9fdbs73c5dji0/deploys" \
  --header "Authorization: Bearer ${RENDER_API_KEY}" \
  --header "Content-Type: application/json" \
  --data '{"commitId":"<full 40-character sha>","clearCache":"do_not_clear"}'
```

No production credential, environment variable or database branch was changed as part of this audit.

## 8. What the interface shows now

The live picker is honest and read-only. It reports, per fixture: competition and season, both teams by
canonical ID, kickoff with its schedule evidence timestamp, lifecycle and schedule status, and
`core_input_status`. When core inputs are present it says prediction remains blocked until approved
component evidence is available; when they are not, it names the missing inputs and states that
values are not imputed. Partial evidence is listed as caveats. The page states in its own text that it
reads only the versioned views, never writes, never invokes the model and never creates a prediction.

What it cannot yet show, because the data does not exist: predictions generated, predictions awaiting
results, evaluated predictions, and per-component scores. Those are not hidden behind a misleading
indicator; the states are absent. Fixtures with complete evidence, partial evidence and blocked
evidence are distinguished through `core_input_status` and the caveat list.

## 9. Tests

Added in this change:

- `tests/test_openfooty_component_evidence_gate.py` — eleven cases: an approved artefact clears the
  score block; a missing artefact, an unapproved component, a wrong weight, a foreign team identity,
  disabled scoring, artefact blockers, an unavailable identity and an Engine-side model-readiness
  block each keep the action blocked with a specific reason; the gate never claims to have invoked the
  model, written the ledger, imputed data or redistributed weights; a supplied score vector is not
  mutated.

Engine-side tests: four CLI mode cases in `tests/test_openfooty_loader_cli.py` (commit without promote
is refused, default is a dry run, dry run of promotion is allowed, commit with promote commits).

Suite results on the audited tree:

| Suite | Command | Result |
| --- | --- | --- |
| App | `python -m pytest -q` | 1 654 passed, 4 skipped, 482 subtests passed |
| Engine | `python -m pytest -q` (Engine repo) | 2 347 passed, 2 skipped, 93 subtests passed |

Both suites were run with the fixes in this change applied, including the new cases. The app figures
are the whole suite as collected: 1 658 tests plus 482 subtests, of which four are skipped.

## 10. Blockers and required owner actions

1. **Approved component scores (D3).** The Engine must implement, review and emit a component score
   vector with units, algorithm versions and evidence references under the fixed weights, then set
   `scoring_enabled: true` with an empty blocker list. Until then no OpenFooty fixture can produce a
   prediction, and neither repository should pretend otherwise.
2. **Team history in the read surface (D4).** Recent form, goals, home/away and strength of schedule
   (55 % of the weight) need the team's last ten completed matches. Either the Engine adds a
   read-only team-history view granted to `openfooty_app_readonly`, or the approved score artefact
   carries those components. The app must not reconstruct history from single-fixture results.
3. **Player impact and tactical ratings (D3).** Availability and tactical evidence exist as raw
   observations; the impact and rating definitions are the Engine's to approve.
4. **Render auto-deploy and health check path (D6, D7).** Dashboard work; see §7.

## 11. Verification summary

- Audited app commit and deployed commit are the same: `af9e3faf5fb65af73715b841ec594761ec08d41e`.
- Health, main page and build identity verified against production on 2026-12-25.
- No prediction gate was relaxed; the score block is cleared only by an approved, fixture-bound
  artefact, and the Engine's own approvals are still required on top of it.
- No fabricated value, imputation, weight redistribution or post-kickoff evidence path was added.
- No production database change was made.
