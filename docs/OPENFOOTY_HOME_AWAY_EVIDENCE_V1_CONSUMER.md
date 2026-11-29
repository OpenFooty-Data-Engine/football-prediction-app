# OpenFooty home/away evidence v1 consumer

The app pins the engine's `home-away-performance-evidence.v1` schema and validates the complete evidence envelope before exposing it.

## Consumer boundary

- Exact canonical fixture UUID, competition, season and kickoff must match the selected fixture.
- Home and away canonical team UUIDs must match the selected fixture sides in the same order.
- History chronology, score-derived outcomes, venue aggregates and fixture/result provenance are revalidated.
- Incomplete history and empty venue samples remain explicit.
- Raw evidence is preserved; no model score, probability or prediction is generated.
- Missing values are not imputed and other component weights are not redistributed.

This is a read-only contract consumer. It does not yet connect the evidence to the Streamlit prediction path. Production integration remains blocked until the engine publishes the feature through the agreed artifact delivery path and the canonical identity registries contain reviewed mappings.
