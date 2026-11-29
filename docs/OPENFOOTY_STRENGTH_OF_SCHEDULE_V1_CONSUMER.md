# OpenFooty strength-of-schedule v1 consumer

The app pins the engine's `strength-of-schedule-feature.v1.schema.json` and validates it in `openfooty_strength_of_schedule.py`.

## Consumer boundary

- The adapter accepts only `opponent-strength-asof-v1` payloads that pass schema and semantic validation.
- The requested fixture ID, competition, season, kickoff and both team IDs must match exactly.
- Team IDs are compared literally. The adapter does not resolve names, aliases, provider namespaces or canonical identity links.
- The adapter preserves raw feature evidence and provenance. It does not calculate or adjust opponent ratings.
- Incomplete evidence remains incomplete. A missing team history or opponent rating is never imputed or renormalized.
- The adapter emits no prediction score or probabilities and explicitly keeps prediction execution disabled.

## Integration status

This is a read-only consumer module and contract pin. It does not yet load this feature artifact into the Streamlit prediction path. That connection must wait until the engine publishes the artifact through an agreed versioned delivery path and the relevant team IDs are confirmed to be in the same approved canonical namespace as the selected fixture.
