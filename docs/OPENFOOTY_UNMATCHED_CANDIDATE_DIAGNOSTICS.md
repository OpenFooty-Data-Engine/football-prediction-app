# Unmatched-candidate diagnostic consumer

The app-side validator accepts only the separate
`openfooty-unmatched-candidate-report-v1` diagnostic contract. It verifies
request ID, exact calendar window and competition/season scope, retained source
artifact provenance, report SHA-256, blocker codes, reconciled disposition
counts, stable pagination and completeness.

Candidate records intentionally contain source-native IDs and display-only
names but no canonical IDs, `selection_ready`, fixture picker fields or
prediction fields. The validator returns diagnostics only and explicitly reports
zero picker rows, prediction inputs and ledger writes. It does not convert,
merge, or append candidates to `openfooty-fixture-selection-catalogue-v2`.

The engine review packet remains a separate producer-side evidence record.
Cross-repository tests pin the boundary: review packets and unmatched reports
cannot be used as app v2 selection catalogues.
