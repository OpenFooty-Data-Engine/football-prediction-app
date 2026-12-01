# OpenFooty table ranking v1 — app consumer

The app consumes `openfooty-table-ranking-v1` read-only using the byte-identical engine schema.

It validates:
- Blocked rankings carry reasons and no ranked rows.
- Ranked outputs cite a supported official rule and have no blocking reasons.
- Team IDs are unique and rows are ordered by position range.
- Unresolved positions have explicit tie-break statuses and bounded position ranges.
- A fully ranked status cannot contain unresolved positions.
- Canonical standings and model-feature eligibility remain false.

The app does not apply tie-break rules, fetch rule documents, choose fallback ranks, or write to engine storage.
