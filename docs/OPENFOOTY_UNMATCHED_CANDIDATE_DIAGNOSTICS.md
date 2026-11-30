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

## Request transport and Streamlit display

When the user refreshes the OpenFooty v2 fixture search, the app dispatches a
second engine workflow using the same `request_id`. It supplies the exact
UTC-date search window and the current all-scope request (empty source competition/season filters).
The engine workflow reads only the latest successful retained offline fixture
review packet; it does not run collectors or contact football providers.

The diagnostic response is uploaded as a separate
`openfooty-unmatched-candidates-<run-id>` artifact. The app checks the workflow
correlation ID, GitHub artifact ZIP digest, report payload SHA-256, exact date
window and scope, and retained source artifact identity before displaying it.
A failed or missing workflow is shown as unavailable, never as zero unmatched.

The Streamlit expander displays source-native IDs, display-only team labels,
dispositions, review status, blocker codes and evidence references. The team
search term filters display labels only. The diagnostics count is explicitly
limited to the retained offline review packet and must not be interpreted as
complete live-catalogue coverage.

Pagination uses the report's stable offset cursor and pins subsequent pages to
the same retained source artifact ID. If that artifact is no longer available
or changes, the next page fails closed rather than mixing snapshots. Diagnostic
rows never enter the v2 fixture picker, prediction inputs or ledger.
