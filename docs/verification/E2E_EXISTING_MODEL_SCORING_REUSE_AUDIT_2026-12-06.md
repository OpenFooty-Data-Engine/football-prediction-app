# E2E Model Scoring Algorithm Audit Report (2026-12-06)

## 1. Algorithm Identification and Weights

- **Scoring Algorithm:** `engine.py::predict_match` utilizes a Poisson distribution model based on calculated Expected Goals (XG), derived from weighted historical performance metrics.
- **Component Weights (Evidence-Based):** Recent Form (20%), Goals Scored (10%), Goals Conceded (10%), Home/Away (10%), SoS (15%), Availability (5%), Tactical (30%). (Source: `docs/SELF_LEARNING_DATA_AUDIT.md:96-97`, `engine.py:WEIGHTS`)
- **Tactical Subweights (Evidence-Based):** Playing Style (6%), Defensive Structure (7%), Attacking Approach (7%), Tactical Compatibility (10%). (Source: `engine.py:TACTICAL_WEIGHTS`)
- **Recency Policy:** Latest five matches (60%) / Preceding five matches (40%). (Source: `docs/SELF_LEARNING_DATA_AUDIT.md:97`, `engine.py:_weighted_recent`)

## 2. Input Schema and Validation

- **Required Fields:** Team profile must contain `matches` (list of at least 5 dicts), `home_rating`/`away_rating`, and specific tactical/availability fields. (Source: `engine.py:_validate_team`) 
- **Validation:** Strict validation rejects non-finite numbers, boolean inputs for numeric fields, and insufficient match history (min 5). (Source: `engine.py:_validated_number`, `engine.py:_validate_team`)
- **Input Mapping:** OpenFooty feature-record fields map to team profile keys (e.g., `goals_for`, `opponent_strength`, `player_availability`).

## 3. Compatibility and Status

- **OpenFooty Feature Mapping:** Direct mapping exists for core stats (GF/GA, Opponent Strength, Availability, Ratings). Tactical inputs require specific structured data (e.g., `playing_style`).
- **Incompatible Inputs:** Any input lacking the required structure (e.g., non-numeric goals, missing match history) triggers a `ValueError` and blocks prediction via `build_prediction_component_readiness` (Source: `engine.py::build_prediction_component_readiness`).
- **Current Status:** Prediction is **BLOCKED** due to strict readiness checks (e.g., missing canonical IDs, unverified timestamps). (Source: `openfooty_picker_ui.py:452-455`, `config/engine_readiness_snapshot_2026-11-30.json:533`)

## 4. Reuse Plan (Smallest Staged Plan)

**Positive Test:** Verify existing weight structure and recency policy are correctly implemented. (Source: `test_engine.py:16`)
**Negative Test:** Verify prediction blocks when a required component is missing (e.g., insufficient match history). (Source: `engine.py:_validate_team`)

**Reuse Strategy:** Reuse the core scoring logic (`predict_match`, `_rating`, `_poisson`) *only* after readiness gates are satisfied by OpenFooty data contracts. Do not modify weights or readiness logic.
