# P12.2 — app-side cross-source fixture identity consumer

## Status
The app consumer validates the engine's v1 cross-source registry and can prove an approved exact relation between the SoS source-native target record and the selected v2 fixture. It deliberately does not make a feature eligible: freshness, competition/season crosswalk and full evidence-scope gates remain separate requirements.

## P11 remains unchanged
The selected v2 response still binds to its own `source_identity.source_id` and `source_identity.source_fixture_id`. This consumer does not compare those values to the SoS source-native ID. It requires a single approved registry link that independently contains both source records.

## Exact binding requirements
- SoS target `source_id`, `source_record_id`, `record_hash`, source competition/season IDs and explicit UTC kickoff match one registry source record exactly.
- Selected v2 `source_identity` source ID and fixture ID and selected UTC kickoff match the other registry source record exactly.
- Registry approval requires two different source namespaces, exact UTC kickoff equality, evidence references, the authenticated project owner (`github:jacksonader003-ship-it`), review timestamp and canonical fixture UUID.
- Canonical fixture UUID, competition, season and ordered home/away canonical team UUIDs must exactly match the selected fixture.
- Candidate, blocked, stale/missing registry, duplicate, hash mismatch, source mismatch or tuple mismatch remains ineligible.

## Safety
This consumer only validates. It performs no provider collection, writes, canonical ID creation, approvals, prediction or training. It does not assess freshness, nor does it claim the existing stale 11footy snapshot is usable. The return value explicitly reports `feature_eligible: false` and `freshness_assessed: false`; a later integrated gate must combine this result with freshness and competition/season approval.


## Review-control alignment

The app requires the authenticated project owner (`github:jacksonader003-ship-it`) for any approved canonical fixture link, matching the engine contract and the project's single project-owner canonical identity review control. Missing, additional, or non-owner reviewer identities remain invalid. The app does not create approvals.


## Bundle transport integration

The engine's companion feature bundle now embeds the exact cross-source identity registry snapshot and includes it in the bundle SHA-256. The app validates that registry as part of bundle validation and passes only the bundle-bound registry to the SoS consumer. The committed registry is empty, so the app currently rejects any attempt to bind a source-native SoS target through an unapproved or absent link. A separate out-of-band registry cannot override the validated bundle.


## Source retrieval and kickoff timezone provenance

The app consumer now validates source retrieval timestamps and the declared timezone basis for both records. A source-reported timezone must be explicit; a cross-source competition-timezone assumption must leave the source timezone field null and be marked as an assumption. Any approved link that depends on such an assumption requires `kickoff_assumption_review_status=REVIEWED`. The retained OpenFootball EPL rows have a blank timezone field, so the Europe/London interpretation inherited from 11footy remains unreviewed and cannot be used by an approved link.
