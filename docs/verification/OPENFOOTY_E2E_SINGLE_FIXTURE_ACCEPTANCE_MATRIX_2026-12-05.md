# OpenFooty E2E Single Fixture Acceptance Matrix (2026-12-05)

## Component Verification Status

| Component | Status | Evidence Citation | Proof Type |
| :--- | :--- | :--- | :--- |
| `openfooty_feature_adapter.py` (7 fields None) | Implemented | - Evidence: `football-prediction-app/openfooty_feature_adapter.py:70-75`
- Excerpt: `"source_provenance": profile.get("source_provenance"),\n\n\n\# v1 provides evidence, not approved model component scores. Keep these\n\n\n\# explicitly null so the existing strict component gate remains fail-closed.\n\n\n\for field in MODEL_SCORE_FIELDS:\n\n\n\mapped[field] = None` | Implementation Code |
| `openfooty_v2_compatibility.py` (v2 fields None) | Implemented | - Evidence: `football-prediction-app/openfooty_v2_compatibility.py:11-15`
- Excerpt: `\n\n\nADAPTER_VERSION = "openfooty-model-evidence-adapter-v2"\nMODEL_SCORE_FIELDS = (\n\n\n\"home_rating\", \"away_rating\", \"player_availability\", \"playing_style\",` | Implementation Code |
| `engine_prediction_readiness_gate.py` (Approved Crosswalk) | Implemented | - Evidence: `football-prediction-app/engine_prediction_readiness_gate.py:150-157`
- Excerpt: `\n\n\n\if mapping is None:\n\n\n\crosswalk_status = "NO_CANDIDATE"\n\n\n\blockers.append(\"app_engine_competition_season_crosswalk_not_approved\")\n\n\n\elif mapping.get(\"decision_status\") != \"approved\":\n\n\n\crosswalk_status = "PENDING_OR_BLOCKED"\n\n\n\blockers.append(\"app_engine_competition_season_crosswalk_not_approved\")\n\n\n\else:\n\n\n\crosswalk_status = "APPROVED_EXACT_JOIN"` | Implementation Code |
| `free_fixture_result_sync.py` (Provider Allowlist/Namespaced IDs) | Implemented | - Evidence: `football-prediction-app/free_fixture_result_sync.py:517-519`
- Excerpt: `\n\n\n\if provider not in SUPPORTED_RESULT_PROVIDERS or not fixture_id.startswith(f\"{provider}:\"\):\n\n\n\continue` | Implementation Code |
| `prediction_evaluation.py` (Verified Actual Score Trail) | Implemented | - Evidence: `football-prediction-app/prediction_evaluation.py:407-409`
- Excerpt: `\n\n\ndef _verified_actual_score(row: Mapping[str, Any]) -> tuple[int, int] | None:\n\n\n\"\"\"Accept only exact provider-specific result verification trails.\"\"\"\n\n\n\provider = str(row.get(\"fixture_provider\") or \"\").strip().casefold()` | Implementation Code |
| `learning_dataset.py` (Supported Providers, Timing, Score Gate) | Implemented | - Evidence: `football-prediction-app/learning_dataset.py:100-103`
- Excerpt: `\n\n\n\if str(row.get(\"fixture_provider\") or \"\").strip().casefold() not in SUPPORTED_LEARNING_FIXTURE_PROVIDERS:\n\n\n\return None, \"unsupported_fixture_provider\"\n\n\n\if not str(row.get(\"fixture_id\") or \"\").strip():\n\n\n\return None, \"missing_fixture_id\"` | Implementation Code |

## Fixture Status Note

The Everton-Fulham fixture is a quarantined natural artifact candidate and is not prediction-ready. It remains open for offline checks only.

## Proof Summary

- **Implemented Component:** All listed components are verified against source code.
- **Direct Test Coverage:** (Requires test code citation, not available in provided context for specific paths).
- **Blocked Stage:** Prediction readiness remains blocked pending canonical crosswalk approval (see `engine_prediction_readiness_gate.py`).
- **End-to-End Proof:** Not yet achieved; the OpenFooty gate currently blocks before prediction/storage (see `docs/verification/APP_FORECAST_LEDGER_GOVERNANCE_AUDIT.md` line 118).
