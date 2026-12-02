# P12.1 — app canonical scope evidence export

The app now has a read-only export utility for the exact rows in `football_leagues`, `football_seasons`, `provider_entity_links` and `provider_entity_link_approval_audit`.

The first SQL statement is `SET TRANSACTION READ ONLY`. The module performs no schema creation, DDL/DML, provider request, mapping mutation or approval. It preserves exact stored IDs, including provider-shaped values such as `sportmonks:<id>`.

The current legacy approval audit stores approval reason and timestamp but no reviewer identity. An audit row therefore cannot prove the project's single project-owner review requirement. The export marks these rows `AUDIT_PRESENT_REVIEWER_IDENTITY_NOT_RECORDED` and always sets `owner_review_verified=false`. Multiple audit rows are not assumed to represent different reviewers.

Run with a CockroachDB connection:
```bash
python app_canonical_scope_export.py --output reports/openfooty_crosswalk/app_canonical_scope_evidence_export.json
```

The utility and offline tests are implemented. The actual database export and crosswalk remain pending until a valid `PROVIDER_DATABASE_URL` connection is available. No crosswalk is inferred from names, season labels, dates or neighbouring seasons; the current crosswalk remains blocked.
