# Scheduled Layer 11 fixture promotion

The six-hour fixture workflow can automatically promote cross-provider fixtures
after the owner has explicitly approved provider entity crosswalks and each
provider's technical promotion gates pass. Provider-level auto-promotion remains
opt-in. API Ninjas use is authorized by the project owner for all intended
project uses; it does not require a separate terms or non-commercial-use
acknowledgement in this application.

## Default behavior

Every switch is disabled when missing. The scheduled runner therefore reports
providers as skipped and performs **zero canonical writes and zero Neon staging
writes** until the owner configures the GitHub Actions repository secrets.

## Required GitHub Actions secrets

Set these only after reviewing the provider's terms and confirming the intended
use is permitted:

- `FREE_FIXTURE_AUTO_PROMOTION_ENABLED=true` — global master switch.
- `FREE_FIXTURE_AUTO_PROMOTE_OPENLIGADB=true` and
  `FREE_FIXTURE_TERMS_ACK_OPENLIGADB=true`.
- `FREE_FIXTURE_AUTO_PROMOTE_HIGHLIGHTLY=true` and
  `FREE_FIXTURE_TERMS_ACK_HIGHLIGHTLY=true`.
- `FREE_FIXTURE_AUTO_PROMOTE_LIVESCORE=true` and
  `FREE_FIXTURE_TERMS_ACK_LIVESCORE=true`.
- `FREE_FIXTURE_AUTO_PROMOTE_OPENFOOTBALL=true` and
  `FREE_FIXTURE_TERMS_ACK_OPENFOOTBALL=true`.
- `FREE_FIXTURE_AUTO_PROMOTE_BZZOIRO=true` and
  `FREE_FIXTURE_TERMS_ACK_BZZOIRO=true`.
- `FREE_FIXTURE_AUTO_PROMOTE_API_NINJAS=true` — the independent API Ninjas
  auto-promotion switch. No API Ninjas terms/non-commercial acknowledgement
  variables are required under the project owner's authorization.
- Open Matchday additionally requires
  `FREE_FIXTURE_NONCOMMERCIAL_ACK_OPEN_MATCHDAY=true`; it remains disabled
  unless its non-commercial licence is explicitly accepted.

The provider-specific switches are independent. Do not enable a provider just
because its observations appear in a coverage report.

## Promotion gates

Season crosswalk keys are scoped by provider competition (`competition_id::season_id`)
because several providers reuse a season ID such as `2026` across leagues. The runner does not create or approve crosswalks. It consumes only links
already explicitly saved in CockroachDB (using the latest three observation snapshots) and reuses the existing checks for
provider freshness, scheduled status, timezone-aware kickoff, seven-day
window, exact league/season/home-team/away-team identity, canonical conflicts,
and the applicable provider-specific acknowledgement gates. API Ninjas skips
the former terms/non-commercial acknowledgement gate by owner authorization;
all fixture identity, freshness, schedule and conflict checks still apply.

Fixtures passing those checks are written to the canonical CockroachDB
repository and then additively staged in the Neon upcoming-fixture catalogue.
A Neon staging failure is reported separately; a later run can retry staging
idempotently. The prediction ledger is never modified by this workflow.

OpenScores remains excluded from future-fixture discovery. Prediction weights,
TVD and model inference are unchanged.


## Provider terms gates

- Highlightly fixture collection, crosswalk review, promotion and result verification are disabled unless both `FREE_FIXTURE_TERMS_ACK_HIGHLIGHTLY` and `HIGHLIGHTLY_NON_BETTING_USE_CONFIRMED` are explicitly set. The second setting must only be enabled when the app will not use its data to support betting or wagering.
- API Ninjas collection, crosswalk review, promotion and result verification are enabled under the project owner's authorization. The API key and independent provider/global auto-promotion switches remain separate technical controls; identity, freshness, timezone, lifecycle and conflict checks are unchanged.
- Open Matchday crosswalk review, promotion and result verification require both `FREE_FIXTURE_TERMS_ACK_OPEN_MATCHDAY` and `FREE_FIXTURE_NONCOMMERCIAL_ACK_OPEN_MATCHDAY`; its collection remains disabled pending the licence review.
- Coverage reports exclude providers whose applicable acknowledgement gates are absent. API Ninjas is included under the project owner's authorization; its observations still count only when they pass the same technical freshness, schedule, identity and data-quality filters.
