# Project-owner approval policy v1

**Effective:** 2 December 2026  
**Decision authority:** one authenticated project owner  
**Authenticated GitHub login:** `jacksonader003-ship-it`  
**Authorization source:** explicit project-owner authorization in the ChatGPT project conversation on 2 December 2026.

## Decision

For Phase A and Phase C work in the coordinated OpenFooty Data Engine and football-prediction-app repositories, one authenticated project-owner approval replaces every requirement for two distinct human reviewers or a distinct human proposer and approver.

The owner identity is recorded as `github:jacksonader003-ship-it`. The repository validator must accept exactly this one reviewer identity for a human-approved decision and reject missing, additional, duplicate, or different reviewer identities.

## What this changes

- App engine competition/season crosswalk approvals.
- App engine-to-app team identity bridge approvals.
- App cross-source fixture identity approvals.
- Engine 11footy source-team link approval gate.
- Engine cross-source fixture identity approvals.
- Engine append-only identity decision ledger: the project owner may propose and review their own proposal, with separate append-only proposal and decision events.

## What this does not change

- Every approval still requires exact scope, retained evidence references, rationale, UTC decision timestamp, source record hashes where required, and the existing identity/fixture constraints.
- No name-only or fuzzy matching, guessed timezone, fabricated evidence, automatic promotion, or silent conflict resolution.
- Candidate, disputed, blocked, stale, ambiguous and conflicting records remain ineligible.
- Team identity decisions must precede fixture identity decisions.
- No database migration, production write, fixture collection, provider request, prediction, ledger write, or model change is authorized by this policy.
- Legacy app behavior remains unchanged until Phase C parity evidence is complete and a separate cutover is authorized.

## Authentication and audit trail

The reviewer identifier is not proof by itself. Human decisions must be made through the authenticated project-owner GitHub account and preserved in repository commits/PR history. Record the GitHub PR/commit URL in evidence references when the decision is committed. Do not record the assistant as a human reviewer. The assistant may prepare technical assessments and validation reports but cannot issue the owner's approval.

## Change control

This policy supersedes earlier project documents that required two distinct human reviewers for the Phase A/Phase C identity decisions listed above. Future changes to the approval authority require explicit project-owner authorization and a new versioned policy record.
