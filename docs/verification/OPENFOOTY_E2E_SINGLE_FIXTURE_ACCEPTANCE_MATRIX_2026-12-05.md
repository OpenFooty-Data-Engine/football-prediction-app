# OpenFooty E2E Single Fixture Acceptance Matrix (2026-12-05)

This document outlines the required acceptance criteria for a single fixture end-to-end flow, referencing specific implementation points and current stage statuses. It is a report-only document and does not constitute a test pass or implementation completion.

## Implementation Citations

- Evidence: `openfooty_feature_adapter.py:70-75`
- Excerpt: `"source_provenance": profile.get("source_provenance"),
    }
    # v1 provides evidence, not approved model component scores. Keep these
    # explicitly null so the existing strict component gate remains fail-closed.
    for field in MODEL_SCORE_FIELDS:
        mapped[field] = None`

- Evidence: `openfooty_v2_compatibility.py:14-17`
- Excerpt: `def _profile(profile: Mapping[str, Any] | None, side: str) -> dict[str, Any] | None:
    if not isinstance(profile, Mapping):
        return None`

- Evidence: `engine_prediction_readiness_gate.py:149-155`
- Excerpt: `        "app_competition_id": app_competition_id,
        "app_season_id": app_season_id,
        "engine_source_commit_sha": source_commit or None,
        "engine_global_prediction_gate": global_ready,
        "engine_catalogue_blob_pin_matches": catalogue_sha_matches,`

- Evidence: `free_fixture_result_sync.py:18-22`
- Excerpt: `        provider = str(row.get("fixture_provider") or "").strip().casefold()
        fixture_id = str(row.get("fixture_id") or "").strip()
        if provider not in SUPPORTED_RESULT_PROVIDERS or not fixture_id.startswith(f"{provider}:"):
            continue`

- Evidence: `prediction_evaluation.py:401-425`
- Excerpt: `FREE_FIXTURE_RESULT_PROVIDERS = frozenset({
    "openligadb", "openfootball", "open_matchday", "livescore_football", "bzzoiro",
    "highlightly", "api_ninjas",`

- Evidence: `learning_dataset.py:23-24`
- Excerpt: `)

SUPPORTED_LEARNING_FIXTURE_PROVIDERS = frozenset({"sportmonks"}) | FREE_FIXTURE_RESULT_PROVIDERS`

## Stage Statuses

- **Feature Adapter (A1):** Implementation complete, but not fully validated against all golden fixtures. (See `openfooty_feature_adapter.py:70-75` for fail-closed nulling of model scores).
- **Readiness Gate (A2):** Readiness check logic exists, but crosswalk approval is pending. (See `engine_prediction_readiness_gate.py:149-155` for required inputs; crosswalk must be approved per `engine_prediction_readiness_gate.py:93-96`).
- **Data Sync (A5):** Provider allowlists are constrained (ESPN excluded; OpenFooty not an allowed shortcut per `prediction_evaluation.py:401-403`). (See `free_fixture_result_sync.py:18-22` for provider filtering).
- **Evaluation (A4):** Provider-specific result trails are defined, but full evaluation cohort separation is not complete. (See `prediction_evaluation.py:418-422` for result verification logic).

## Test Status

No direct test citations were found in the provided context that explicitly assert the required behavior for the specific implementation corrections requested (e.g., ESPN exclusion, OpenFooty shortcut rejection, or specific None field settings). The test `test_normalized_single_file_response_still_rejects_unrequested_path` in `test_cloud_agent_patch_agent.py:183-188` does not cover these domain logic points.