# OpenFooty standings reconstruction v1 — consumer contract

The app consumes `openfooty-standings-reconstruction-v1` read-only. The pinned schema at `contracts/standings-reconstruction.v1.schema.json` must remain byte-identical to the engine's schema.

The validator in `openfooty_standings_evidence.py` independently checks:

- JSON Schema and timestamp/knowledge-cutoff semantics
- Unique fixture and team IDs, with deterministic team-ID row ordering
- Played = wins + draws + losses
- Goal difference = goals for − goals against
- Clean sheets do not exceed matches played
- Home and away metrics sum exactly to overall metrics
- Points before deductions recompute from the explicitly carried official points system
- Points after deductions reconcile to the retained applied event deltas and require a complete official deduction register
- Final points require complete result and deduction registers and consistent reconciliation status
- Unverified table positions, opponent strength, canonical promotion and model-feature eligibility remain blocked

The app does not fetch providers, write to engine storage, recalculate team performance or change prediction readiness/weights. This v1 contract is evidence display and validation only; standings ranking and feature activation remain later work.
