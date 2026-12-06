# E2E Application Identity Bridge Mapping Audit (2026-12-06)

## Audit scope and current App bridge

This is a read-only review. No database writes, identity approvals or registry modifications were performed.

The App registry data/openfooty_app_team_identity_bridge.v1.json currently has:
- registry version: openfooty-app-team-identity-bridge-v1
- App namespace: football_teams.team_id
- mappings: [] (zero Engine-to-App mappings)

Therefore, no selected Engine canonical team UUID can currently be resolved through the active App bridge. This is an App-side mapping gap; it does not mean all Engine-side canonical evidence is absent.

## Candidate mapping evidence

| Team | Provider namespace / source team ID | Engine canonical team UUID candidate | Competition / season | Evidence status | App team ID |
|---|---|---|---|---|---|
| Everton | goal_api / cmr7hvaw43yv8rx0660amc6is | 9a1b3a22-3f75-4e27-ab05-244db9bcf971 | eng-pl / eng-pl:2026-27 | Candidate UUID in official_profile_correction_2026-12-04.json; GOAL API source link not approved (provider_api_links_approved=0) | Not established |
| Fulham | goal_api / cmr7hvaw63yvarx06ut7n85z0 | afc8affa-f823-454d-baee-826ec761f2d0 | eng-pl / eng-pl:2026-27 | Candidate UUID in official_profile_correction_2026-12-04.json; GOAL API source link not approved (provider_api_links_approved=0) | Not established |
| Millwall | openfootball_football_json / openfootball:team:67f7ab89a959c41c3f4d | 54f4c917-95c6-4237-8944-fbd086298a46 | eng-championship / eng-championship:2026-27 | Confirmed official membership decision; membership ID 310dd447-d02f-433f-ba1e-b422c5ad438a | Not established |
| Sheffield United | openfootball_football_json / openfootball:team:cdd003ec323adc70182b | 5978881f-513f-475f-a404-14d900cbff6c | eng-championship / eng-championship:2026-27 | Confirmed official membership decision; membership ID 61a3b7c1-2bef-4e35-b9d9-3ad4de2d8eb3 | Not established |

### Evidence provenance

- GOAL API fixture candidate and provider IDs: Engine docs/verification/E2E_GOAL_API_SINGLE_SOURCE_CANDIDATE_2026-12-06.md; retained response artifact #15932846882, raw/003_544e33edf516.json.
- Everton/Fulham candidate canonical UUIDs: Engine data/identity/evidence/official_profile_correction_2026-12-04.json. The file explicitly records provider_api_links_approved=0; these UUIDs are candidate targets, not approved GOAL API links.
- Millwall/Sheffield United canonical UUIDs and source-team IDs: Engine data/identity/openfootball_seed_2026-11-29/official_membership_decisions.v1.json. Both rows are decision=confirmed for EFL Championship 2026/27 and include official competition membership evidence. This is a confirmed membership decision record; do not conflate it with an App bridge mapping or a separate production team_source_links approval.
- Current App bridge: data/openfooty_app_team_identity_bridge.v1.json; mappings array is empty.

## Remaining gap and next safe action

1. Identify the exact App football_teams.team_id for each relevant canonical team using read-only SELECTs against the configured CockroachDB, if a read-only connection becomes available. No database credentials or live DB query capability were available to this audit agent.
2. Prepare an owner-review mapping proposal scoped by canonical team UUID, App team ID, competition ID, season ID, provider namespace/native team ID, and exact evidence references.
3. Keep GOAL API Everton/Fulham mappings as candidates until their provider source links are explicitly approved. The Millwall/Sheffield United Engine membership decisions are confirmed, but their App team IDs are still unknown.
4. Do not populate the App bridge or approve any mapping automatically. Require explicit owner review before changing the registry.

## Conclusion

Engine-side identity evidence is materially stronger for the OpenFootball Millwall/Sheffield United pair (confirmed competition-season membership decisions) and contains candidate canonical UUIDs for the GOAL API Everton/Fulham pair. However, the active App identity bridge remains empty and no App football_teams.team_id values have been verified. The fixture picker therefore cannot yet complete its Engine-to-App team identity handoff. No identity mapping, database write, prediction, training or model-weight change was made.
