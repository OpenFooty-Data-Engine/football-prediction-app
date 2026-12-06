# OpenFooty E2E Single-Fixture Acceptance Matrix — 2026-12-06

## Overall result

**NO END-TO-END PASS.** The active App is a read-only OpenFooty v2 picker. The current flow has not reached model invocation, prediction persistence, final-result verification or learning eligibility.

## Active application path

- app.py lines 157–169 enable OpenFooty main-picker mode, call render_openfooty_picker(st), show the read-only boundary and call st.stop(). The legacy provider-specific prediction and ledger path below this stop is unreachable in the active configuration.
- openfooty_picker_ui.py::render_openfooty_picker displays the Engine v2 selection catalogue, requests fixture data, validates the App identity bridge and displays evidence. It explicitly does not populate model inputs, invoke a prediction, or write the ledger.
- openfooty_prediction_gate.py::_assess_openfooty_v2_prediction_action validates the v2 response and fixture identity/readiness, but preserves the hard stop: model component scores are not supplied and prediction_action_ready is false.
- openfooty_client.py validates and returns the separate model_component_evidence_v1 artifact. The active gate does not turn feature completeness into scores or prediction approval.
- data/openfooty_app_team_identity_bridge.v1.json currently has an empty mappings array. No Engine canonical team UUID currently resolves to an App football_teams.team_id through this bridge.

## Candidate evidence comparison

### Everton vs Fulham — GOAL API

- One-source fixture existence: present in retained GOAL API response; no second provider is required for existence.
- Provider fixture ID: cmu74jmj3p3u8qu07wiaw9f4i.
- Provider team IDs: Everton cmr7hvaw43yv8rx0660amc6is; Fulham cmr7hvaw63yvarx06ut7n85z0.
- Competition/season candidate: Premier League / 2026-27.
- Kickoff: 2026-12-06T14:00:00Z.
- Retained schedule request: GET /v1/fixtures/date/2026-12-06; HTTP 200 / COMPLETE.
- Retrieved at: 2026-12-05T12:38:56.626309Z.
- Response SHA-256: 544e33edf5160c0e6cb93739d9cead83ba6cc214c16f41654bf3653a777223bd.
- Canonical identity: candidate Engine team UUIDs exist, but GOAL API team_source_links are not approved and no canonical fixture ID is assigned.
- History/statistics: GOAL API team-results and statistics endpoints have not been probed; 10 completed results per side are not established.

### Millwall vs Sheffield United — OpenFootball

- One-source fixture existence: present in retained OpenFootball feed.
- Collector fixture key: openfootball:fixture:071b0b4702a2656a88f0.
- Competition/season: eng-championship / eng-championship:2026-27.
- Source date/time: 2026-12-08, 19:45 local.
- Retrieved at: 2026-12-06T03:30:10Z; collection run 47603544671; artifact openfooty-csv-47603544671.
- Source status: unknown; source timezone and separate source_record_id are blank. Do not represent the collector-generated key as a provider-native fixture ID or convert local time to UTC without timezone evidence.
- Completed results retained: Millwall 8, Sheffield United 6; required 10 per side. The shortfall is 2 and 4 respectively.
- Engine-side official competition membership decisions exist for both teams, but their App team IDs are not mapped in the active App bridge.

## Model evidence and readiness

- Engine src/openfooty/model_feature_record.py assembles feature evidence; it is not a weighted scoring engine.
- Engine src/openfooty/model_component_evidence_v1.py emits ten fixed component entries but intentionally sets scores to null and scoring_enabled=false while weighted_scoring_not_implemented and prediction_and_training_use_disabled remain blockers.
- Fixed weights remain unchanged: recent form 20%, goals scored 10%, goals conceded 10%, home/away 10%, strength of schedule 15%, player availability 5%, tactical 30% split playing style 6%, defensive structure 7%, attacking approach 7%, tactical compatibility 10%.
- The ten-match history rule remains latest five weighted 60%, previous five 40%. Millwall/Sheffield United are 8/6 in the retained artifact; GOAL API Everton/Fulham history is unprobed.
- No component score may be inferred from raw observations, feature completeness or a separate provider's data. Missing data is not imputed and weights are not redistributed.

## Stage-by-stage acceptance

| Stage | Status | Evidence required to pass |
|---|---|---|
| Fixture existence | Partial — one-source evidence exists for both candidates | One provider's retained fixture record; no multi-provider corroboration requirement |
| Fixture admission | Blocked | Provider-native fixture identity, approved canonical home/away/competition/season mappings, timezone-aware future kickoff, fresh fetch evidence and exact selected fixture ID |
| Full model readiness | Blocked | Ten eligible completed matches per team within current plus immediately preceding season scope; all ten component entries evidence-backed and approved; fixed weights and 60/40 split preserved |
| App model invocation | Not reached | Active OpenFooty handoff must receive exact fixture-bound approved component evidence |
| Durable prediction ledger | Not reached | Prediction record with canonical fixture/team/competition/season IDs, provider namespace/native fixture ID, pre-kickoff timestamp, 1X2 probabilities and feature snapshot |
| Final-result verification | Not reached | Provider-native final result matching the exact fixture, teams, competition/season and verified timestamp |
| Learning eligibility | Not reached | Stored prediction plus verified result; no unverified or post-hoc fabricated training data |

## Conclusion

Fixture existence is evidenced from one source for the candidates above. Neither candidate currently passes the independent identity, kickoff, history and model-evidence gates. The active App has not executed a prediction or written the ledger, so there is no end-to-end success to report. No database writes, identity approvals, predictions, training, imputation, model-weight changes or TVD changes were performed.
