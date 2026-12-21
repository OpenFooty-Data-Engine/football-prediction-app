# Model Decision Register V1

Status: **DECIDED** on 2026-12-14 by the agent under delegated owner authority.
These are recorded as `DECIDED`, not `PROPOSED`. Changing any value later is a
new model version, not an edit. Nothing enters code by default: every number
below has a provenance and a file it freezes into.

Reference: Combined §1.3, Overcoming Blockers §1.6–1.10 and §2.3–2.5 and §3.3,
Minimum Requirements §4 and §8, other-things §8D.

| ID | Decision | Chosen value | Freezes into | Why this protects precision |
|---|---|---|---|---|
| D1 | Tactical route | Rank-based rules (Overcoming Blockers §1.6) are V1's tactical score. Hand scoring, if ever used, is a separate version `V1-H` with its own mapping. | engine `src/openfooty/tactical_rule_score.py`; v3 `assessment_basis: "rule_scored"` | Rules are computable for historical matches without knowing the result. Hand-scored history is hindsight-contaminated and would bias the mapping toward overconfidence. |
| D2 | Shot data source | One provider for both fitting and live scoring. Adopt it only after `provider_gap` shows mean absolute shots-on-target difference ≤ 0.5 per team per match; otherwise single-source and record why. | engine `match_statistics.csv` provider config; `provider_gap` report | Mixing providers silently changes a feature definition, which corrupts both the fit and the live input in different directions. |
| D3 | Missing availability | Fresh news (≤72 h, timestamped by publication) → computed availability. No news for one side → league average, flag `IMPUTED`. No news for either side → term 0, flag `UNKNOWN_BOTH`. Never redistribute the 5%. | app `player_availability.py`; `engine.component_difference(availability_known=...)` | Keeps the news you actually have instead of discarding it, while flagging every substitution. |
| D4 | Availability denominator | Sum of squad minutes over the window (`Σ importance`), not a full-strength XI. | app `player_availability.py` | The XI denominator needs a judgement about who would start if fit; that is unverifiable and cannot be reconstructed historically. Minutes are observed. |
| D5 | Player importance | Share of minutes over the last 10 matches; V2 adds goalkeeper ×1.5 and up to three key players ×1.25. EA FC ratings deferred. | app `player_availability.py` | Measured input. A licensed rating would add a dated, unverifiable dependency. |
| D6 | `p_miss` values | 1.0 suspended/ruled out; 0.5 doubtful; 0.25 probable; 0.25 starter on bench; 0 in XI; 1.0 starter out of squad; 0 + flag for unverified rumour. Freeze only after estimating each from historical injury lists; if estimation is unavailable, ship them labelled `unfitted_default` and treat any later value as a new version. | app `player_availability.py` (`P_MISS` table) | The status-to-absence rate is the actual parameter; guessing it is the main avoidable source of availability error. |
| D7 | Stage cutoffs | Early = T-7, Updated = T-2, Final = T-0 after the official team sheet. Mapping horizons 7 / 2 / 0. | app `config/prediction_policy.v1.json`; `probability_mapping_ordered.py` stage horizons | One definition across model, mapping and app. T-2 sits inside the "1–3 days" window and matches the fitted horizon. |
| D8 | Mappings | Three frozen mappings, one per stage, each with its own hash and configuration hash. A stage without a frozen mapping yields `SCORES_ONLY`. | app `data/probability-mapping-h7.json`, `-h2.json`, `-h0.json` | A T-7 forecast must not use a mapping fitted with information only available at T-0. |
| D9 | Mapping form | Ordered logistic on the composite difference: fit β, c1, c2 by maximum likelihood; `P(away)=s(c1-βd)`, `P(draw)=s(c2-βd)-s(c1-βd)`, `P(home)=1-s(c2-βd)`. | app `probability_mapping_ordered.py` | Three parameters for a monotone ordered response is the least flexible model that can still be calibrated; it resists overfitting a short sample. |
| D10 | Mapping fit data | Rows rebuilt from pre-cutoff information only, scored by the same function live uses, minimum 380 rows (one full season), fit on earlier seasons and tested once on a later season. | app `scripts/build_component_difference_dataset.py` | Prevents the two classic inflators: leakage and a mapping fitted on data it is later judged against. |
| D11 | Venue | Calculation window: last 10 league matches at the relevant venue, score = 100 × points won / points available. Readiness thresholds unchanged: full ≥5, limited 1–4, blocked 0. | engine `src/openfooty/temporal_features.py`; app `config/prediction_policy.v1.json` | Adopts the specification's calculation without altering thresholds the owner already approved. |
| D12 | Opponent rating | Points per game over the opponent's previous 38 league matches as of that match date; SoS = 100 × mean PPG / 3. An opponent needs ≥10 earlier matches to be rated; below that it is `unrated` with reason, never proxied. | engine `src/openfooty/strength_of_schedule.py` (`ppg38_x100`); `contracts/prediction-data-response.v3.schema.json` | 38 matches is a far less noisy strength estimate than 10, and it is reconstructable as-of. |
| D13 | Readiness thresholds | 6 matches minimum / 10 full; 1 venue match / 5 full; 6 rated opponents / 10 full; 3 matches for provisional tactics. | app `config/prediction_policy.v1.json` | Already approved and implemented; unchanged. |
| D14 | Kalman | Separate challenger `V3-K`, benchmark only. Promotion requires the V2 rule. | engine `src/openfooty/dynamic_team_strength.py` (`V3-K` namespace) | It has already measured behind the static model; it informs, it does not replace. |
| D15 | V2 promotion | ≥100 evaluated paired matches (prefer 380); Brier difference 95% interval wholly below zero; log loss not worse; no major competition materially worse against a threshold set in advance. | app promotion report / governance doc | Stops a promotion decision from being read off a noisy short run. |
| D16 | Completion promotion | Per-field: venue and schedule automated after their gates; identity needs explicit approval; standings need as-of lineage; statistics need metric definition and fixture verification; availability needs status and freshness; tactical assessments need formula validation; conflicting kickoff holds. No candidate may carry an evidence timestamp after the forecast cutoff. | engine `src/openfooty/completion_promotion.py` | An AI-proposed value must pass the same gate a provider observation does, and must not back-date. |
| D17 | Confidence and evidence | Bands Low <45%, Medium 45–60%, High ≥60%, always shown beside the evidence level (FULL / LIMITED). | app `openfooty_neon_picker_ui.py`; stage record `confidence_band` | A confidence label without an evidence label reads as certainty the data does not support. |
| D18 | Core-component policy | Any missing core component → no official probabilities (`SCORES_ONLY` or `BLOCKED`). Never re-weight, never substitute zero or neutral. The availability component is the one documented exception: it follows D3's explicit three branches, and every imputation is flagged. | app `engine.py` (`component_difference`); `prediction_stage_readiness.py` | The single rule that keeps a probability from existing when its inputs do not. |

## Precedence between D3 and D18

D18 governs the six core components. The availability component is governed by
D3, which is the only place a substitution is permitted: a league average for a
side with no fresh news (`IMPUTED`) or a zero term when neither side has news
(`UNKNOWN_BOTH`), always flagged. Outside those two flags, a missing core
component yields `SCORES_ONLY` or `BLOCKED`; nothing is silently imputed.

## Document conflicts resolved

| Conflict | Resolved by |
|---|---|
| Missing availability: drop the term vs. league average for the side with no news | D3 |
| Availability denominator: full-strength XI vs. sum of squad minutes | D4 |
| Stage cutoffs: 6–8 / 1–3 / after sheets vs. horizons 7 / 2 / 0 | D7 |
| Venue window: last 10 at the venue, full at 10 vs. frozen full at 5 | D11 |
| Opponent rating: points per game over 38 vs. 10-match points rate | D12 |
| Tactical route: hand-scored sub-scores vs. rank-based rules | D1 |
| Mapping form: multinomial logistic + quadratic vs. ordered logistic | D9 |

## Note on precision

No configuration guarantees precision. These choices remove the inputs that make
precision impossible: hindsight-scored tactics, mixed metric definitions,
invented availability, and a mapping judged on its own training data. The gates
in the plan (leakage swap test, once-only held-back season, monotonicity, stage
isolation) are what convert them into measurable precision.
