# OpenFooty v2 fixture catalogue duplicate-identity gate

The app validates the v2 fixture selection catalogue before displaying selectable
rows. This additional semantic gate rejects duplicate fixture identities across
the entire returned catalogue, including rows that are blocked and therefore
cannot currently be selected.

The gate checks three exact, non-name-based keys:

1. Canonical fixture UUID, when assigned.
2. Canonical competition + season + home team UUID + away team UUID + exact UTC
   kickoff, when all fields are present. This catches the same canonical event
   projected under different fixture UUIDs.
3. Provider namespace + provider-native fixture ID. Source IDs remain namespaced;
   identical IDs from different providers are not conflated.

A duplicate is a catalogue validation error, not a merge instruction. The app
does not choose a preferred row, infer an identity, create mappings, or approve
schedule evidence. Blocked candidate rows remain blocked. No provider collection,
database writes, prediction execution, ledger writes, model-weight changes, or
missing-data imputation are performed by this validation.

The gate is covered by offline tests for each duplicate-key class and by the
existing valid blocked-catalogue example.

## Separate Gates

The duplicate-identity gate is a distinct gate from the following:

- **Source Identity Match Gate:** Validates that the source record's `source_kickoff_timezone_basis` is correctly set and that the source's reported timezone is used or the competition assumption is explicitly documented.
- **Approved Competition-Season Scope Gate:** Validates that the fixture's `canonical_competition_id` and `canonical_season_id` are within the approved scope defined by the project owner.
- **Freshness Gate:** Validates that the source record's `source_retrieved_at_utc` is within the configured freshness threshold.
- **Feature Eligibility Gate:** Validates that the fixture has all required model features (e.g., team statistics, availability) to be used for prediction.

A fixture can pass the duplicate-identity gate but still be blocked by any of the other gates.