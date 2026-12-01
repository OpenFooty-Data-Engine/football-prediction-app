# OpenFooty model evidence adapter and snapshot

## Purpose

The app maps validated OpenFooty v1/v2 responses into the existing model-profile
shape and creates a deterministic, read-only evidence snapshot before the
standard prediction gate. This is a data-shape/evidence adapter, not a feature
scorer or prediction adapter.

## Mapping

- Fixture identity, competition/season IDs, UTC kickoff, lifecycle and fixture
  provenance are copied into `fixture_context`.
- Team IDs/names, recent-match order, UTC kickoff, venue, opponent identity,
  goals for/against, opponent strength, statistics and source provenance are
  retained in each model-shaped profile.
- V1 and v2 model history views add the existing model schema aliases
  `fixture_id` and `kickoff_at`; the original source history arrays remain
  unchanged and preserve source order.
- Availability evidence is preserved separately as `availability_evidence`.
- V2 home/away evidence is retained from the validated v2 compatibility bridge.
- Optional versioned strength-of-schedule, standings-reconstruction,
  official-standings-comparison and table-ranking contracts are validated with
  the existing read-only consumers when supplied. Missing contracts are
  explicitly marked `NOT_SUPPLIED`; invalid contracts remain blocked.

## Companion feature-contract bundle

The selected-fixture workflow now returns a separate
`openfooty-prediction-feature-bundle-v1` artifact alongside the existing v1/v2
responses. The client validates its schema, request correlation, fixture
identity and SHA-256 before exposing any contract payloads.

The bundle carries fixture-scoped entries for strength-of-schedule,
standings-reconstruction, official-standings-comparison and table-ranking. It
also embeds the exact versioned cross-source fixture identity registry snapshot
used by the engine builder; the registry is covered by the bundle SHA-256.
Each entry records its schema validation status, fixture binding, payload hash
and eligibility. The app revalidates the bundle, the embedded cross-source registry and each
payload before including them in the evidence snapshot. The snapshot consumer
uses the registry from the validated bundle rather than accepting a different
external mapping. The currently committed registry is empty, so no cross-source
SoS link is approved and the SoS path remains blocked.

- `NOT_SUPPLIED`, `INVALID`, `MISMATCHED` and `NOT_PRE_KICKOFF` remain blockers.
- Competition/season-scoped standings, official-comparison and table-ranking
  payloads are marked `SCOPE_UNVERIFIED` until their display labels can be
  independently mapped to canonical competition/season registry rows.
- The workflow packages only existing fixture-scoped contract files under
  `data/prediction_feature_contracts/<fixture_id>/`; it makes no provider calls.
- The current directory contains the input-format README but no contract
  payloads, so the four optional entries remain `NOT_SUPPLIED` and the app
  stays fail-closed.

## Evidence snapshot

`openfooty_evidence_snapshot.py` creates
`openfooty-model-evidence-snapshot-v1` containing:

- the existing `prediction-features-v2` evidence snapshot;
- complete model-shaped profiles, including source statistics, availability
  observations, source history order and provenance arrays;
- fixture/readiness diagnostics and home/away evidence;
- explicit statistics coverage, availability missingness and optional-contract
  status;
- a deterministic SHA-256 fingerprint for the complete snapshot.

The app creates and archives this evidence snapshot in the OpenFooty selected
fixture path before the prediction gate. It is a diagnostic/evidence report,
not a prediction-ledger record.

## Safety properties

- The response is validated with the existing v1/v2 contract validator and
  exact expected request ID before mapping.
- The selected canonical fixture ID must exactly match the response fixture ID.
- Non-`DATA_AVAILABLE` responses produce no model profiles or feature snapshot.
- Null opponent strength, empty/missing statistics, unknown availability,
  missing optional contracts and absent model scores remain explicitly missing.
- Recent-match source chronology and provenance arrays are preserved; the model
  view adds aliases only and does not mutate the source payload.
- Every model score field remains null in the evidence snapshot.
- Prediction execution, prediction writes and ledger writes are explicitly
  false. Missing data is not imputed and weights are not redistributed.
- The existing OpenFooty prediction gate remains mandatory and blocks the
  selected-fixture action when approved component scores are absent.
- No provider fallback, direct source call, database write or model invocation
  is introduced by the evidence snapshot path.

## Activation status

The v1/v2 model evidence adapter is now wired into the OpenFooty selected-fixture
path for deterministic snapshot creation and reporting. It does **not** enable
the OpenFooty response in the standard prediction action. All approved component
scores must still be supplied, and every standard component plus all four
tactical subcomponents must pass strict readiness for both teams before any
prediction can execute.

No model weights, feature formulas, TVD, ten-match history requirement or
latest-five 60% / previous-five 40% policy are changed. No partial standard
prediction is permitted.
