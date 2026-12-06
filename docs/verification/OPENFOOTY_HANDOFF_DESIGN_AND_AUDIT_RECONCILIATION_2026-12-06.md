# OpenFooty Handoff Design and Audit Reconciliation (Design #855 & Audit #857)

## Current verified application state

- app.py lines 157–169 enable OpenFooty main-picker mode, render render_openfooty_picker(st), and call st.stop(). The legacy prediction/ledger path below that stop is unreachable in the active configuration.
- openfooty_picker_ui.py::render_openfooty_picker is explicitly read-only. It displays the Engine v2 selection catalogue, requests fixture data, validates the App identity bridge and displays evidence; it does not populate model inputs, invoke a prediction or write the ledger.
- openfooty_prediction_gate.py::_assess_openfooty_v2_prediction_action validates the v2 response and selected fixture identity/readiness, but preserves the hard stop because approved component scores are not supplied and prediction_action_ready is false.
- openfooty_client.py validates and returns model_component_evidence_v1. The Engine producer deliberately emits null scores and scoring_enabled=false until the scoring algorithms/evidence are approved.
- data/openfooty_app_team_identity_bridge.v1.json has an empty mappings array. There is no Engine-canonical-team-UUID to App football_teams.team_id mapping in the active bridge.

## Fixture evidence — one provider is enough for existence

### GOAL API — Everton vs Fulham

- One-source fixture existence: evidenced in retained GOAL API response; no second provider is required for existence.
- Native fixture ID: cmu74jmj3p3u8qu07wiaw9f4i.
- Provider team IDs: Everton cmr7hvaw43yv8rx0660amc6is; Fulham cmr7hvaw63yvarx06ut7n85z0.
- Candidate competition/season: Premier League / eng-pl:2026-27.
- Kickoff: 2026-12-06T14:00:00Z.
- Retained request: GET /v1/fixtures/date/2026-12-06; HTTP 200 / COMPLETE.
- Retrieved at: 2026-12-05T12:38:56.626309Z; response SHA-256 544e33edf5160c0e6cb93739d9cead83ba6cc214c16f41654bf3653a777223bd.
- Gap: GOAL API team_source_links are not approved and no canonical fixture UUID is assigned. Team results/statistics endpoints have not been probed; 10 completed results per side are not established.

### OpenFootball — Millwall vs Sheffield United

- One-source fixture existence: evidenced in the retained OpenFootball feed.
- Collector-generated fixture key: openfootball:fixture:071b0b4702a2656a88f0.
- Competition/season: eng-championship / eng-championship:2026-27.
- Source date/time: 2026-12-08, 19:45 local; retrieved at 2026-12-06T03:30:10Z; collection run 47603544671; artifact openfooty-csv-47603544671.
- Source status: unknown; timezone and separate source_record_id are blank. The collector-generated key is not a separately verified provider-native fixture ID.
- Completed results retained: Millwall 8; Sheffield United 6; required 10 per side.
- Engine official competition membership decisions exist for both teams, but no App team IDs are mapped in the active App bridge.

## Canonical identity and schema gaps

1. **Canonical fixture UUID:** No approved immutable canonical fixture UUID is assigned to either candidate. A provider-native fixture ID must be retained separately from the canonical fixture UUID.
2. **Competition/season identity:** Candidate competition and season IDs exist, but the selected provider-to-canonical competition/season joins must be explicitly approved and fixture-bound.
3. **Provider namespace/native fixture ID:** Store the exact provider namespace and native fixture ID. Do not label the OpenFootball collector key as a provider-native ID. GOAL API has a retained native ID, but its source link is not approved.
4. **Team identity:** The App identity bridge is empty. Engine-side official membership evidence for Millwall/Sheffield and candidate UUIDs for Everton/Fulham do not establish App football_teams.team_id values.
5. **Schedule/freshness:** Require timezone-aware future kickoff, source retrieval timestamp and freshness. OpenFootball's local time cannot be converted to UTC without timezone evidence.
6. **Model score evidence:** Engine feature records are not model scores. The ten fixed component entries currently have null scores and scoring_enabled=false. The active App gate blocks; no score may be inferred from feature completeness.
7. **Result verification:** A final result must match the exact provider namespace/native fixture ID, canonical fixture/team/competition/season identities and verified 90-minute score before any learning eligibility.
8. **Ledger identity:** A durable prediction record must preserve canonical fixture UUID, provider namespace/native fixture ID, canonical team IDs, competition/season IDs, pre-kickoff timestamp, 1X2 probabilities, model version and feature-evidence references.

## Dependency order

1. Retain fixture existence from one source; do not demand cross-provider corroboration.
2. Complete source-native fixture identity, approved canonical team/competition/season mappings, timezone-aware kickoff and fresh source evidence.
3. Verify ten eligible completed matches per team within current plus immediately preceding season scope; latest five weighted 60%, previous five 40%. Preserve shortfalls; no imputation.
4. Validate and approve all ten fixed model component scores/evidence entries without changing weights.
5. Update the active App gate to consume the exact fixture-bound approved component-evidence artifact.
6. Implement the gated prediction invocation and durable ledger record.
7. Verify the final result against the exact fixture identity; only then mark learning eligible.

## Guardrails and conclusion

Preserve the active v2 read-only boundary and st.stop until all prerequisites pass. Do not fall through to legacy code. No provider cross-check is required merely to establish fixture existence, but canonical identity, schedule, freshness and model evidence remain independent gates. No database writes, identity approvals, predictions, training, imputation, weight changes or TVD changes were performed.

**Overall: NO END-TO-END PASS.** The current App-to-Engine handoff is blocked by the empty App identity bridge and the absence of approved model component scores, in addition to candidate-specific fixture/history gaps.
