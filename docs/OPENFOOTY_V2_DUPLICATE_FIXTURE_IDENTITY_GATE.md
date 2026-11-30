# OpenFooty v2 fixture catalogue duplicate-identity gate

The app validates the v2 fixture selection catalogue before displaying selectable
rows. This additional semantic gate rejects duplicate fixture identities across
the entire returned catalogue, including rows that are blocked and therefore
cannot currently be selected.

The validator checks three exact, non-name-based keys:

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
