"""Tests for append-only actual-result association and evaluation snapshots."""
from __future__ import annotations

import unittest

from prediction_result_association import (
    DUPLICATE_ASSOCIATION,
    KICKOFF_MISMATCH,
    NO_RESULT,
    MALFORMED_PROBABILITIES,
    SCORES_ONLY_STAGE,
    ResultAssociation,
    ResultAssociationError,
    apply_result_correction,
    build_associations,
    elect_latest_result,
    evaluation_snapshot,
    probability_evaluable,
    result_record_digest,
    scoring_exclusion_reason,
    stable_fixture_key,
    verify_snapshot,
)

KICKOFF = "2026-12-05T20:00:00Z"


_DEFAULT_PROBABILITIES = {"home": 0.5, "draw": 0.3, "away": 0.2}


def _stage(fixture_id="fx-1", stage="final", probabilities=_DEFAULT_PROBABILITIES):
    record = {
        "fixture_id": fixture_id,
        "stage": stage,
        "kickoff_at_utc": KICKOFF,
    }
    if probabilities is not _DEFAULT_PROBABILITIES:
        record["probabilities"] = probabilities
    else:
        record["probabilities"] = dict(_DEFAULT_PROBABILITIES)
    return record


def _result(
    fixture_id="fx-1",
    *,
    home=2,
    away=0,
    recorded="2026-12-06T09:00:00Z",
    evidence="result:fx-1",
    source="https://example.com/r",
):
    return {
        "fixture_id": fixture_id,
        "home_score": home,
        "away_score": away,
        "result_basis": "official",
        "recorded_at": recorded,
        "evidence_id": evidence,
        "source_url": source,
        "observed_at": "2026-12-06T09:30:00Z",
    }


class StableIdentityTests(unittest.TestCase):
    def test_same_fixture_and_kickoff_share_an_identity(self):
        self.assertEqual(
            stable_fixture_key("fx-1", KICKOFF),
            stable_fixture_key("fx-1", KICKOFF),
        )

    def test_different_kickoff_is_a_different_fixture(self):
        self.assertNotEqual(
            stable_fixture_key("fx-1", KICKOFF),
            stable_fixture_key("fx-1", "2026-12-06T20:00:00Z"),
        )

    def test_missing_fixture_is_rejected(self):
        with self.assertRaises(ResultAssociationError):
            stable_fixture_key("", KICKOFF)

    def test_result_digest_is_deterministic(self):
        self.assertEqual(result_record_digest(_result()), result_record_digest(_result()))


class ResultElectionTests(unittest.TestCase):
    def test_latest_recorded_result_wins(self):
        older = _result(recorded="2026-12-06T09:00:00Z", home=2, away=0)
        newer = _result(recorded="2026-12-07T09:00:00Z", home=3, away=1)
        self.assertEqual(elect_latest_result([older, newer]), newer)

    def test_ambiguous_same_time_conflicting_scores_is_rejected(self):
        a = _result(recorded="2026-12-06T09:00:00Z", home=2, away=0)
        b = _result(recorded="2026-12-06T09:00:00Z", home=1, away=1)
        self.assertIsNone(elect_latest_result([a, b]))

    def test_non_integer_scores_are_rejected(self):
        broken = _result(home="two", away=0)
        self.assertIsNone(elect_latest_result([broken]))

    def test_missing_recorded_at_is_rejected(self):
        broken = _result(recorded="")
        self.assertIsNone(elect_latest_result([broken]))


class AssociationBuildTests(unittest.TestCase):
    def test_happy_path_elects_current_result_with_provenance(self):
        stages = [_stage()]
        associations, _ = build_associations(
            stages,
            {"fx-1": {"fixture_id": "fx-1", "kickoff_utc": KICKOFF}},
            {"fx-1": [_result()]},
        )
        self.assertEqual(len(associations), 1)
        association = associations[0]
        self.assertEqual(association.actual_outcome, "home")
        self.assertEqual((association.home_goals, association.away_goals), (2, 0))
        self.assertEqual(association.result_source_id, "result:fx-1")
        self.assertEqual(association.result_version, 1)
        self.assertEqual(association.fixture_key, f"fx-1:{KICKOFF}")

    def test_kickoff_mismatch_excludes_the_stage(self):
        stages = [_stage()]
        _, exclusions = build_associations(
            stages,
            {"fx-1": {"fixture_id": "fx-1", "kickoff_utc": "2026-12-06T20:00:00Z"}},
            {"fx-1": [_result()]},
        )
        self.assertEqual(exclusions["fx-1"], [KICKOFF_MISMATCH])

    def test_missing_result_excludes_the_stage(self):
        stages = [_stage()]
        associations, exclusions = build_associations(
            stages,
            {"fx-1": {"fixture_id": "fx-1", "kickoff_utc": KICKOFF}},
            {},
        )
        self.assertEqual(associations, [])
        self.assertEqual(exclusions["fx-1"], [NO_RESULT])

    def test_duplicate_election_with_conflicting_outcome_is_rejected(self):
        # Two stages claiming the same (fixture, stage, version) resolving to
        # different results would give one evaluation slot two conflicting
        # outcomes; that must raise rather than silently pick one.
        from unittest import mock

        with mock.patch(
            "prediction_result_association.elect_latest_result",
            side_effect=[_result(home=2, away=0), _result(home=1, away=1)],
        ):
            with self.assertRaisesRegex(ResultAssociationError, DUPLICATE_ASSOCIATION):
                build_associations(
                    [_stage(stage="final"), _stage(stage="final")],
                    {"fx-1": {"fixture_id": "fx-1", "kickoff_utc": KICKOFF}},
                    {"fx-1": [_result(home=2, away=0)]},
                )

    def test_duplicate_election_with_the_same_result_is_deduplicated(self):
        stages = [_stage(stage="final"), _stage(stage="final")]
        associations, _ = build_associations(
            stages,
            {"fx-1": {"fixture_id": "fx-1", "kickoff_utc": KICKOFF}},
            {"fx-1": [_result()]},
        )
        self.assertEqual(len(associations), 1)


class CorrectionTests(unittest.TestCase):
    def test_correction_appends_a_higher_version_without_rewriting(self):
        first = ResultAssociation.from_result(
            fixture_id="fx-1",
            stage="final",
            kickoff_at_utc=KICKOFF,
            result=_result(),
        )
        corrected = apply_result_correction(
            [first],
            fixture_id="fx-1",
            stage="final",
            kickoff_at_utc=KICKOFF,
            result=_result(home=0, away=1),
        )
        self.assertEqual(len(corrected), 2)
        self.assertEqual(corrected[0].result_version, 1)
        self.assertEqual(corrected[0].actual_outcome, "home")
        self.assertEqual(corrected[1].result_version, 2)
        self.assertEqual(corrected[1].actual_outcome, "away")

    def test_reapplying_the_same_result_is_idempotent(self):
        first = ResultAssociation.from_result(
            fixture_id="fx-1",
            stage="final",
            kickoff_at_utc=KICKOFF,
            result=_result(),
        )
        again = apply_result_correction(
            [first],
            fixture_id="fx-1",
            stage="final",
            kickoff_at_utc=KICKOFF,
            result=_result(),
        )
        self.assertEqual(len(again), 1)
        self.assertEqual(again[0].result_version, 1)


class ProbabilityEligibilityTests(unittest.TestCase):
    def test_scores_only_stage_is_not_probability_evaluable(self):
        for probabilities in (None, {}):
            stage = _stage(probabilities=probabilities)
            self.assertEqual(scoring_exclusion_reason(stage), SCORES_ONLY_STAGE)
            self.assertFalse(probability_evaluable(stage))

    def test_malformed_probability_triple_is_not_evaluable(self):
        for probabilities in ({"home": 0.5}, {"home": 0.9, "draw": 0.9, "away": 0.1}):
            stage = _stage(probabilities=probabilities)
            self.assertEqual(
                scoring_exclusion_reason(stage), MALFORMED_PROBABILITIES
            )
            self.assertFalse(probability_evaluable(stage))

    def test_full_probability_triple_is_evaluable(self):
        stage = _stage()
        self.assertIsNone(scoring_exclusion_reason(stage))
        self.assertTrue(probability_evaluable(stage))


class SnapshotTests(unittest.TestCase):
    def test_snapshot_is_immutable_and_verifiable(self):
        rows = [{"fixture_id": "fx-1", "brier_score": 0.12}]
        snapshot = evaluation_snapshot(
            rows,
            scorer_version="openfooty-scoring-v1",
            model_version="openfooty-weighted-model-scoring-v1",
            window_start_utc="2026-03-25T00:00:00Z",
            window_end_utc="2026-12-31T00:00:00Z",
        )
        self.assertTrue(verify_snapshot(snapshot))

    def test_mutating_a_snapshot_is_detectable(self):
        snapshot = evaluation_snapshot(
            [{"fixture_id": "fx-1", "brier_score": 0.12}],
            scorer_version="openfooty-scoring-v1",
            model_version="v1",
            window_start_utc="2026-03-25T00:00:00Z",
            window_end_utc="2026-12-31T00:00:00Z",
        )
        snapshot["fixture_rows"][0]["brier_score"] = 0.0
        self.assertFalse(verify_snapshot(snapshot))

    def test_snapshots_are_deterministic_digests(self):
        first = evaluation_snapshot(
            [{"fixture_id": "fx-1", "brier_score": 0.12}],
            scorer_version="score-v1",
            model_version="v1",
            window_start_utc="w0",
            window_end_utc="w1",
        )
        second = evaluation_snapshot(
            [{"fixture_id": "fx-1", "brier_score": 0.12}],
            scorer_version="score-v1",
            model_version="v1",
            window_start_utc="w0",
            window_end_utc="w1",
        )
        # The digest covers only the payload fields, so two identical snapshots
        # hash identically even when created at different wall-clock times.
        self.assertEqual(first["snapshot_sha256"], second["snapshot_sha256"])


if __name__ == "__main__":
    unittest.main()