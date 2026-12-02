# OpenFooty competition readiness summary — app-side v1

## Purpose
The app derives a read-only competition/season summary from the validated OpenFooty fixture-selection catalogue v2. It groups exact `competition_id` + `season_id` pairs and reports candidate, selectable and blocked fixture counts, identity review, schedule confirmation, exact kickoff, provenance/freshness and blocker counts.

## Status semantics
- `not_ready`: the competition-season has candidates, but none is selection-ready.
- `partially_ready`: at least one fixture is selectable, but the v2 catalogue does not supply the app's approved seven-component score vector.
- `prediction_ready`: never emitted by this summary. The v2 fixture catalogue is not a model-feature response and cannot establish prediction readiness.

The report deliberately displays canonical competition IDs rather than guessing competition names from provider labels or ordering. A future mapping must come from an explicit, season-scoped canonical competition registry.

## Safety
- The input is validated against the pinned v2 catalogue schema and request correlation.
- This summary is read-only and does not call providers, modify engine/app databases, create canonical identities, approve fixture schedules, invoke the model or write the prediction ledger.
- A selectable fixture remains blocked from standard prediction until the approved model-component evidence is supplied and the existing strict readiness gate passes.
- No fallback to app-side providers is introduced by this summary.

## P12 live readiness snapshot — 2 December 2026

Latest read-only audit: [workflow run #46773794280](https://github.com/OpenFooty-Data-Engine/football-prediction-app/actions/runs/46773794280), archived to the `diagnostics-reports` branch.

- Competition-season rows: **7**
- `not_ready`: **7**
- `partially_ready`: **0**
- `prediction_ready`: **0**
- Verified upcoming fixtures: **0**
- Approved app-to-engine crosswalk mappings: **0**
- Engine bridge decision: `NOT_PREDICTION_READY`
- Every app row has `MISSING_APP_CANONICAL_IDENTITY`; all season IDs remain null in the readiness bridge.

Stored fixture counts in the same audit (repository row counts, not daily-volume targets):

| Competition | Season | Stored fixture rows | Participating teams |
|---|---:|---:|---:|
| Premier League | 2025/26 | 380 | 20 |
| Premier League | 2026/27 | 380 | 20 |
| Serie A | 2025/26 | 380 | 20 |
| Serie A | 2026/27 | 0 | 0 |
| La Liga | 2025/26 | 380 | 20 |
| La Liga | 2026/27 | 380 | 20 |
| La Liga 2 | 2026/27 | 11 | 22 |

The 3 competition and 3 current-season crosswalk rows in
`config/app_engine_competition_season_crosswalk_candidates.v1.json` remain
candidates only. The 3 legacy API-Football audit rows do not contain reviewer
identities and cover competition links only; no season approval-audit rows
exist. La Liga 2 and the three 2025/26 app seasons remain unmapped.

The engine bundle now carries the cross-source fixture identity registry and
the app consumes only that bundle-bound registry. It currently contains zero
approved links. The ADP-01 24-hour freshness gate is active, so the retained
11footy snapshot retrieved on 24 November remains stale.

All four optional feature-contract entries continue to report explicit
`NOT_SUPPLIED` or blocked states until reviewed fixture-bound payloads exist.
This snapshot does not authorize predictions or training and does not change
fixture-volume acceptance, model weights, TVD or the ten-match 60/40 history
policy.

Archived reports:
- [Competition readiness latest](https://github.com/OpenFooty-Data-Engine/football-prediction-app/blob/diagnostics-reports/reports/competition_readiness/latest.md)
- [Engine bridge latest](https://github.com/OpenFooty-Data-Engine/football-prediction-app/blob/diagnostics-reports/reports/competition_readiness/engine_bridge_latest.md)

## P12 team-link review control update — 2 December 2026

Engine PR [#1118](https://github.com/OpenFooty-Data-Engine/OpenFooty-Data-Engine/pull/1118) historically introduced a two-person gate for future approved `11footy` team source links. That reviewer-count requirement was superseded on 2 December 2026 by the single authenticated project-owner policy, implemented in engine PR [#1123](https://github.com/OpenFooty-Data-Engine/OpenFooty-Data-Engine/pull/1123). The current validator requires exactly `github:jacksonader003-ship-it`; candidate rows cannot carry approval reviewer metadata and whitespace-normalized duplicate reviewer IDs remain rejected. Existing non-11footy legacy source links are not retroactively converted into owner approvals; re-review is required before relying on a legacy link for a Phase A/Phase C identity decision.

The app consumes only the engine's bundle-bound, approved identity evidence. This engine change does not promote any of the 20 11footy candidate links and does not alter the app team bridge. The 11footy archive retrieved on 24 November remains stale for current fixture selection, so these candidates remain ineligible for current predictions. No prediction or training readiness is implied.

## P12.2 retained fixture and P12.3 team-link technical controls — 2 December 2026

- Engine PR [#1120](https://github.com/OpenFooty-Data-Engine/OpenFooty-Data-Engine/pull/1120) is merged. Its offline regression test validates the retained 380-row cross-source candidate registry: 329 exact-kickoff candidates, 51 blocked kickoff conflicts, zero approved links and 380 unreviewed timezone assumptions.
- Engine PR [#1118](https://github.com/OpenFooty-Data-Engine/OpenFooty-Data-Engine/pull/1118) historically introduced the two-person 11footy reviewer requirement; it was superseded by engine PR [#1123](https://github.com/OpenFooty-Data-Engine/OpenFooty-Data-Engine/pull/1123). Future approved 11footy source links require exactly one authenticated project-owner reviewer, plus evidence; candidate rows cannot carry approval metadata. The 20 retained 11footy team-link candidates remain unapproved.
- The latest offline SoS build [run #46812832011](https://github.com/OpenFooty-Data-Engine/OpenFooty-Data-Engine/actions/runs/46812832011) reports 760 history input rows, zero projected rows, 270 blocked target fixtures and zero emitted SoS features. The engine identity registry validates, but it has zero approved exact-scope 11footy source links.
- The OpenFootball date/time source fields have no timezone specified in the upstream README/schema. The Europe/London interpretation remains a cross-source assumption with review status `UNREVIEWED`; the app must not treat those 329 candidates as approved fixture identities.
- These technical controls do not change the app's current live readiness result: 7/7 competition-season rows not ready, zero approved app-to-engine crosswalk mappings and zero verified upcoming fixtures. No predictions or training are authorized by these candidate registries.

## Engine offline fixture review queue — 2 December 2026

Engine workflow [#46813587182](https://github.com/OpenFooty-Data-Engine/OpenFooty-Data-Engine/actions/runs/46813587182) produced an expanded review packet from an already-retained OpenFootball artifact. It contains 2,916 unique fixture rows across eight competitions: 30 historical official-crosscheck rows and 2,886 explicitly unaudited rows. The companion CSV leaves all reviewer and decision fields blank.

This packet does not change app readiness. Every row remains `selection_ready=false`; canonical fixture/team mappings are absent, lifecycle is unknown, confirmation is unconfirmed, current schedule reconfirmation is required, and the source timezone is missing. The 30-row historical sample includes 12 OpenFootball clock mismatches and 8 missing clock comparisons; the 29 official kickoff-time checks and one broadcaster-only time do not establish current schedule status.

The engine artifact is a review queue only, not an app fixture catalogue. The app still requires approved competition/season and team identity crosswalks, exact fixture identity and current schedule evidence before selection. No provider calls, collection, database writes, predictions or training were performed.

## Single project-owner approval policy — 2 December 2026

The project owner authorized one authenticated project-owner approval to replace the earlier two-distinct-human approval requirements for Phase A and Phase C. The app validators, schemas, tests and review documentation are aligned to `github:jacksonader003-ship-it`; the documentation alignment was merged in app PR [#716](https://github.com/OpenFooty-Data-Engine/football-prediction-app/pull/716), with the Python tests passing in [workflow run #46848477661](https://github.com/OpenFooty-Data-Engine/football-prediction-app/actions/runs/46848477661). This changes who may approve; it does not approve any individual mapping or make a candidate selection-ready. Evidence, exact scope, kickoff/timezone, freshness and conflict gates remain mandatory.

The three legacy competition-only approval-audit rows contain no reviewer identity and remain historical evidence only. They are not migrated into the approved crosswalk. Legacy non-11footy source links are not retroactively converted into owner approvals; re-review is required before Phase A/Phase C reliance. The approved app crosswalk and team bridge remain empty until the owner makes and records fresh decisions.
