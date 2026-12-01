# Official standings comparison v1 — app consumer

The app consumes the engine's `openfooty-official-standings-comparison-v1` artifact read-only and pins the exact engine schema.

The validator checks that:
- Blocked comparisons have explicit reasons and no field-level comparisons.
- Exact matches contain only exact field results and no unresolved conflicts.
- Conflict results contain machine-readable non-exact fields.
- Official table positions remain unranked until competition-specific tie-break rules are adjudicated.
- Neither canonical standings nor model-feature eligibility can be promoted.

The app does not retrieve official tables, modify source snapshots, rank teams or write to engine storage.
