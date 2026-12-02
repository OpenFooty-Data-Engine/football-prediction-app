# P12.1 — app-to-engine competition/season crosswalk evidence review

## Database export completed

The manual read-only GitHub Actions export succeeded.

- Workflow run: [#46771807843](https://github.com/OpenFooty-Data-Engine/football-prediction-app/actions/runs/46771807843)
- Artifact ID: `15553431176`
- Artifact: `app-canonical-scope-evidence-export-46771807843`
- Export generated: `2026-12-01T23:39:38.337247Z`
- Export JSON SHA-256: `77cb8a86bb7b2fda949463cc17951e12b29f7243bc60a9d5ed131b4a55fa7375`
- Transaction mode: `READ_ONLY_TRANSACTION`
- Database writes: 0; provider requests: 0.

Exact export counts: **4 leagues, 7 seasons, 168 provider entity links and 3 approval-audit rows**.

## Exact app repository IDs

| Competition | App repository ID | Season | App repository season ID |
|---|---|---|---|
| Premier League | `sportmonks:8` | 2025/26 | `sportmonks:25583` |
| Premier League | `sportmonks:8` | 2026/27 | `sportmonks:28083` |
| La Liga | `sportmonks:564` | 2025/26 | `sportmonks:25659` |
| La Liga | `sportmonks:564` | 2026/27 | `sportmonks:27965` |
| Serie A | `sportmonks:384` | 2025/26 | `sportmonks:25533` |
| Serie A | `sportmonks:384` | 2026/27 | `sportmonks:27895` |
| La Liga 2 | `sportmonks:567` | 2026/27 | `sportmonks:28479` |

These are preserved as repository IDs exactly as stored. They are provider-shaped Sportmonks IDs, not renamed as app-owned canonical IDs.

## Candidate crosswalk prepared

The retained engine scope catalogue (`diagnostics/competition_season_scope_catalogue_2026-12-01.json`) independently lists 8 competition-season rows, but **0/8 are prediction-ready** and every app join is explicitly `NOT_JOINABLE_NO_APPROVED_APP_TO_ENGINE_COMPETITION_SEASON_CROSSWALK`. It provides these exact current-season candidate IDs:
- Premier League: `eng-pl` / `eng-pl:2026-27`
- La Liga: `es-laliga` / `es-laliga:2026-27`
- Serie A: `it-serie-a` / `it-serie-a:2026-27`

The engine source catalogue decision is `official_membership_evidence_candidates_only`. Membership is confirmed for these three current scopes, but the engine catalogue records zero approved provider API links and no app join. Based on these scope rows and the exact app repository records, a separate review queue has been prepared with **3 competition candidates and 3 2026/27 season candidates**. It does not change the approved crosswalk config.

## Why no mapping is approved

The export contains only three legacy approval-audit rows:
- API-Football league `39` → app repository league `sportmonks:8`
- API-Football league `140` → app repository league `sportmonks:564`
- API-Football league `135` → app repository league `sportmonks:384`

Each audit reason explicitly says competition-only. The audit table contains no reviewer identity, so none proves a project-owner review. There are **zero season approval-audit rows**. Sportmonks self-links and OpenScores links also have no approval audit.

Consequently:
- 3 competition mappings and 3 season mappings remain candidates only.
- La Liga 2 remains unmapped because no matching engine competition scope exists in the retained catalogue.
- All three 2025/26 app seasons remain unmapped because the inspected engine scope catalogue has no 2025/26 season rows.
- The approved app crosswalk remains empty. No names, season labels, dates or provider IDs were used to silently approve a mapping.

## Next gate

The authenticated project owner (`github:jacksonader003-ship-it`) must review each candidate with retained evidence before an approved mapping is added to `config/app_engine_competition_season_crosswalk.v1.json`. Until then, standings and SoS feature scope remains unverified and ineligible.


## Single project-owner approval enforcement

The app-to-engine crosswalk validator now rejects an `approved` mapping unless it contains evidence references, exactly one authenticated project-owner `reviewer_ids` entry (`github:jacksonader003-ship-it`), and an explicit UTC review timestamp. Pending or blocked rows cannot carry approval metadata. The crosswalk Git-blob pin has been refreshed after adding this policy. The app team identity bridge applies the same single project-owner approval requirement to approved engine-to-app team mappings.

The candidate queue and the approved crosswalk remain separate. No reviewer IDs have been supplied, so no mapping has been promoted.


## Legacy approval-audit disposition under the 2 December owner policy

The three competition-only audit rows contain no reviewer identity and therefore cannot satisfy the authenticated project-owner approval requirement. They remain historical audit evidence only; they are not migrated into the approved crosswalk. The approved crosswalk remains empty until the owner reviews each candidate against retained evidence and records a fresh owner-attributed decision. The absence of a reviewer identity cannot be repaired by assuming the historical actor was the current owner.
