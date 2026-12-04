# Engine ↔ App shared contract schema parity

**Date:** 2 December 2026  
**Producer:** `OpenFooty-Data-Engine`  
**Consumer:** `football-prediction-app`  
**Scope:** every schema file present under `contracts/` in both repositories at the reviewed Engine `main` revision

## Result

All 12 schema files shared by the two repositories now have identical Git blob SHA-1 values between Engine `main` and the App Phase C branch. The App parity regression test pins all 12 values and fails if any shared schema drifts.

| Shared schema | Engine/App Git blob |
|---|---|
| `cross-source-fixture-identity.v1.schema.json` | `b64108aefe7492f6889e6d1eb8505cd45776fb6c` |
| `fixture-catalogue-response.v1.schema.json` | `d6e3b46666fcaf8c3e792964ac6799ee7b1f0e7a` |
| `fixture-selection-catalogue.v2.schema.json` | `51a9d770bdaf3d990ced9b60dd67c0fa9e47292a` |
| `home-away-performance-evidence.v1.schema.json` | `20685c8e40f21a99653e6344c405b1b5248069d7` |
| `home-away-performance-evidence.v2.schema.json` | `048bb43780bb8fb96ffad7dbb5ca41140a49959e` |
| `official-standings-comparison.v1.schema.json` | `34b33040c0a2b3fdf742a39004283926d9bcb6c2` |
| `prediction-data-response.v1.schema.json` | `a3b6be818190d240705ba7550d4c25d3c0d2f237` |
| `prediction-data-response.v2.schema.json` | `e09fbc55759134a24ba91c3d7bdbd7607f881289` |
| `prediction-feature-bundle.v1.schema.json` | `1beb7b9673ddbb070fcb024ab477ce51a6edb3c6` |
| `standings-reconstruction.v1.schema.json` | `18d80616c6c80bf71974ae857b86e411005e8174` |
| `strength-of-schedule-feature.v1.schema.json` | `4d1e19a45b2a1cccb491642c10b7fa1715562e92` |
| `table-ranking.v1.schema.json` | `4901b4662f646c572579357948c9e30d9a64b6c3` |

## Drift found and corrected

The previous inventory checked five shared schemas. A complete recursive-tree comparison found one additional mismatch: Engine's `fixture-catalogue-response.v1.schema.json` includes the `diagnostics.source_snapshot` object, while the App copy did not.

The App's semantic catalogue validator already requires and validates this snapshot provenance object. The stale App JSON Schema therefore rejected a valid Engine v1 catalogue response because `diagnostics` disallowed the producer's additional field. The App schema has now been copied byte-for-byte from Engine main, and the regression test now pins every shared schema rather than only the earlier five.

## Scope boundaries

The Engine-only identity, schedule, readiness and review-queue schemas remain producer-owned. The App-only team bridge and model-evidence snapshot schemas remain consumer-owned. They are not copied across repositories and are not included in the 12-schema shared set.

This is contract synchronization only. It does not approve fixture, team, competition or season identities; it does not promote schedules; and it does not enable predictions, training, ledger writes or production cutover.
