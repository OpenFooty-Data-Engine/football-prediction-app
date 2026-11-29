# OpenFooty home/away evidence v1 consumer

The app pins the engine's `home-away-performance-evidence.v1` schema and validates the complete evidence envelope before exposing it.

## Consumer boundary

- Exact canonical fixture UUID, competition, season and kickoff must match the selected fixture.
- Home and away canonical team UUIDs must match the selected fixture sides in the same order.
- History chronology, score-derived outcomes, venue aggregates and fixture/result provenance are revalidated.
- Incomplete history and empty venue samples remain explicit.
- Raw evidence is preserved; no model score, probability or prediction is generated.
- Missing values are not imputed and other component weights are not redistributed.

The consumer is now wired into the app's v2 compatibility adapter. When the engine includes the optional `home_away_evidence` object in the v2 response, the app validates it against the pinned feature schema and exact selected fixture/team identities, then exposes the evidence as a separate read-only field. Missing evidence remains null. This does not wire a score into the Streamlit model or enable prediction execution; production evidence still depends on reviewed canonical identity registries and complete retained history.
