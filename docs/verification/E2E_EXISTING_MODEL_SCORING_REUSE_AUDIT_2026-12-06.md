# E2E Existing Model Scoring Reuse Audit (2026-12-06)

## Scope and result

Read-only source audit of the existing App scoring implementation against the active OpenFooty v2 path. The existing engine contains reusable calculations, but it is not a drop-in OpenFooty scoring adapter. No scoring code, weights, feature snapshots, predictions or training behavior were changed.

## Fixed weights and recency

engine.py defines:
- recent_form: 20%
- goals_scored: 10%
- goals_conceded: 10%
- home_away: 10%
- strength_of_schedule: 15%
- player_availability: 5%
- tactical: 30%

TACTICAL_WEIGHTS splits the 30% tactical family into playing_style 6%, defensive_structure 7%, attacking_approach 7% and tactical_compatibility 10%. These sum to 100% overall and are consistent with the agreed fixed weights.

engine.py::_weighted_recent uses weight 1.5 for each of the first five observations and 1.0 for each of the next five. With a full ten-match window, that is a 60% / 40% split. Inputs are sliced to ten and expected newest-first.

## Existing algorithms and actual inputs

- _form_score derives points (3/1/0) from goals_for and goals_against, then applies _weighted_recent.
- _goals_score derives weighted goals-for or goals-against averages and scales them to 0-100.
- _schedule_score applies _weighted_optional to opponent_strength values. Missing opponent-strength observations are excluded from that calculation; this is not a substitute for a complete approved strength-of-schedule evidence record.
- _team_components assembles recent_form, goals_scored, goals_conceded, home_away, strength_of_schedule and player_availability. The home_away component is read from a numeric home_rating or away_rating field; it is not calculated directly from raw venue history in this function.
- _tactical_rating reads four numeric 0-100 values: playing_style, defensive_structure, attacking_approach and tactical_compatibility. build_prediction_component_readiness requires all four tactical subcomponents before eligibility.
- _rating combines component scores using the fixed weights. It divides by known weight, but predict_match first requires readiness to be eligible; missing required components must therefore block rather than reach scoring. Do not use this as permission to redistribute missing weights.
- predict_match calls build_prediction_component_readiness, computes home/away ratings and expected goals, then uses the Poisson probability calculation to produce 1X2 outputs.

## Important validation mismatch

engine.py::_validate_team currently rejects fewer than five completed matches and describes ten as recommended. That is weaker than the agreed project rule of ten completed matches per team. The existing engine must not be called for production predictions until the active OpenFooty handoff enforces ten unique, verified, strictly pre-kickoff matches per side and the latest-five/previous-five 60/40 split. Add tests proving 5–9 matches block and exactly 10 valid matches can pass only when all other component requirements are met.

## Tactical Vulnerability Detector boundary

tvd.py::run_tvd is a separate diagnostic matchup analysis. It expects attacking weapons and defending vulnerabilities as 0–100 metrics with evidence/confidence, and calculates directional compatibility across seven manual matchup rules or five automatic statistical rules. It returns a diagnostic tactical_compatibility score when enough pairings exist.

TVD does not directly generate the four model component scores playing_style, defensive_structure, attacking_approach and tactical_compatibility. It may be a candidate evidence source for tactical compatibility only after metric provenance, coverage, confidence and semantic mapping are reviewed. Do not substitute TVD's diagnostic score for all four tactical subcomponents or treat it as an approved production model score.

## OpenFooty adapter compatibility

The active App entry point uses openfooty_picker_ui and stops; the legacy engine prediction call is not reached.

openfooty_feature_adapter.py and openfooty_v2_compatibility.py preserve raw recent-match observations and map fields such as fixture ID, kickoff, venue, goals_for, goals_against, opponent_strength and statistics. Their MODEL_SCORE_FIELDS include home_rating, away_rating, player_availability, playing_style, defensive_structure, attacking_approach and tactical_compatibility, but these are deliberately left null rather than synthesized from raw observations.

Consequently:
- Recent form, goals scored and goals conceded have plausible direct inputs from verified match results, provided the full ten-match history and chronology pass.
- Strength of schedule has a candidate input in opponent_strength, but must be complete and calculated as of each historical match kickoff.
- Home/away requires a validated numeric venue-performance score, not merely the presence of home/away labels.
- Player availability requires a validated player-impact score. Missing lineups must not be silently imputed; a safe prediction-without-lineups policy needs an explicit evidence-based fallback or owner-approved missing-component behavior that preserves fixed weights.
- Tactical subcomponents require separate validated scores and evidence; TVD alone does not fill them.

The Engine's model-component evidence producer currently reports feature completeness but deliberately emits null scores and scoring_enabled=false with blockers including weighted_scoring_not_implemented and prediction_and_training_use_disabled. The App client validates and returns the separate evidence artifact, but the active v2 prediction gate still blocks because approved component scores are not supplied and the Engine response is not prediction-action-ready.

## Smallest staged reuse plan

1. Preserve the active OpenFooty v2 read-only boundary while establishing one-source fixture existence, provider-native identity, timezone-aware kickoff, approved canonical identity and freshness.
2. Verify the Engine-to-App identity bridge for the selected fixture's two teams; the current App bridge mappings array is empty.
3. Enforce the ten-match requirement and current-plus-immediately-previous-season boundary before invoking any legacy scoring calculation.
4. Validate direct calculations for form/goals/SoS with deterministic tests, including missing opponent strength and chronological weighting.
5. Define and validate the home/away numeric score, player-impact score and all four tactical subcomponent scores. Keep missing evidence explicit; do not impute or redistribute weights.
6. Review TVD as an optional evidence input only, with tests for missing pairings, low confidence and source provenance.
7. Only after owner-approved algorithms and positive/negative tests, adapt the existing calculations into the Engine's model-component evidence producer. Emit non-null scores only when every required component is approved with units, algorithm version and evidence references.
8. Update the App gate to consume that exact fixture-bound approved evidence artifact, then separately build the model invocation and durable prediction-ledger path. Add final-result verification and learning eligibility only after a stored prediction exists.

## Current conclusion

Existing App code offers candidate calculations for form, goals, strength of schedule, weighted ratings and Poisson 1X2 probabilities. It does not yet supply all ten approved component scores from OpenFooty evidence. The five-match low-level validator is below the ten-match project requirement, and TVD is not equivalent to the tactical model family. Reuse is possible only after the listed validation and evidence gates; no algorithm or weight is approved by this audit.
