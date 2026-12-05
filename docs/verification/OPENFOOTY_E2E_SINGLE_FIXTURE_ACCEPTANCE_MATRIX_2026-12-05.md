# OpenFooty E2E Single Fixture Acceptance Matrix (2026-12-05)

This matrix verifies the end-to-end flow for a single, quarantined Everton-Fulham candidate fixture, which is explicitly noted as NOT prediction-ready.

## Implementation Citations (Replaces Documentation References)

- **Adapter Field Mapping:** `openfooty_feature_adapter.py:11-15` (Defines adapter version and imports)
- **V2 Compatibility:** `openfooty_v2_compatibility.py:22-26` (Preserves source-native fields while mapping to app schema)
- **Result Sync:** `free_fixture_result_sync.py:575-579` (Uses namespaced IDs and provider allowlist logic)
- **Result Verification:** `prediction_evaluation.py:406-410` (Enforces exact provider-specific result verification trails)
- **Learning Gates:** `learning_dataset.py:50-54` (Enforces strict pre-kickoff snapshot and verified result gates)

## Fixture Status

- **Everton-Fulham Candidate:** Quarantined. Not prediction-ready due to unapproved canonical mapping and missing readiness signals.

## Acceptance Criteria

1. Feature adapter correctly maps seven required fields from OpenFooty evidence. (See `openfooty_feature_adapter.py`)
2. V2 compatibility layer correctly exposes necessary score fields without altering source semantics. (See `openfooty_v2_compatibility.py`)
3. Fixture synchronization correctly handles namespaced IDs and provider allowlists. (See `free_fixture_result_sync.py`)
4. Result verification strictly requires the exact trail: `prediction_evaluation.py:416-419`.
5. Learning dataset ingestion enforces strict pre-kickoff snapshot timing: `learning_dataset.py:53-54`.
