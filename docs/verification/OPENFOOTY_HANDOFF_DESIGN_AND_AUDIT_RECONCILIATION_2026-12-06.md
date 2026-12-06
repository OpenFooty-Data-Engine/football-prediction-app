# OpenFooty Handoff Design and Audit Reconciliation (Design #855 & Audit #857)

## Current Verified State Summary

The application currently utilizes the `app.py` v2 picker flow, terminates with `st.stop`, and features an empty App identity bridge (`openfooty_app_team_identity_bridge.v1.json` is present but functionally empty for canonical mapping). The GOAL API evidence (Everton/Fulham) exists as one-source native fixture evidence but lacks approved team links and probed history. OpenFootball provides Millwall/Sheffield one-source existence, but lacks timezone and `source_record_id`. The Engine model evidence producer emits null scores, and `scoring_enabled=false`, causing the application gate to block prediction/ledger handoff.

## Key Findings & Gaps Identified

1. **Canonical Fixture UUID:** Missing. Current systems rely on provider-specific IDs (`provider_fixture_id` in `openscores_observation_store.py:111-115`) or unapproved candidate links (e.g., 329 unapproved candidates in `config/engine_readiness_snapshot_2026-12-01.json:669`). A canonical, immutable UUID is required for ledger linkage.
2. **Canonical Competition/Season:** Inconsistent. Engine scope relies on catalogue paths (`diagnostics/competition_season_scope_catalogue_2026-12-01.json:718`) but lacks approved canonical joins for competition/season identity across providers.
3. **Provider Namespace/Native Fixture ID:** Partially addressed but unverified. OpenFootball provides native IDs, but lack of timezone/`source_record_id` prevents full verification. The system must map provider-native IDs to a canonical namespace.
4. **Team Identity:** Unresolved. The identity bridge is empty (`openfooty_picker_ui.py:327-331`), and engine readiness requires resolving canonical team identities (`config/engine_readiness_snapshot_2026-12-01.json:666`).
5. **Score Evidence & Result Verification:** Insufficient. Verification requires `exact_provider_fixture_team_competition_season_and_90_minute_score` (`test_prediction_evaluation.py:316-317`), but the ledger lacks alignment with provider-specific verifiers (`docs/verification/APP_FORECAST_LEDGER_GOVERNANCE_AUDIT.md:118`).
6. **Handoff State:** Blocked. The application gate prevents prediction/ledger writes because readiness is not met (`app.py:4559`).

## Reconciliation & Next Steps (Docs Only)

*   **Design Goal:** Establish a robust, read-only consumer contract from OpenFooty to the App, ensuring all canonical identifiers are present *before* prediction readiness is assessed (per `docs/NON_COLLECTION_ENGINEERING_PRIORITIES_2026-11-29.md:A2`).
*   **Audit Finding:** Current state confirms zero approved links and blocked readiness due to missing canonical mapping and score verification alignment.
*   **Constraint Adherence:** No code changes, predictions, or data writes are proposed. The `st.stop` and failure-closed gates must be preserved.

**Schema Gaps Requiring Resolution:** Canonical Fixture UUID, Canonical Competition/Season, Provider Namespace/Native Fixture ID, Team Identity, Score Evidence Verification Schema, and Result Verification Alignment.