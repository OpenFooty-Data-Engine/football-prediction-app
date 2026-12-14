import hashlib
import json
import unittest
from pathlib import Path


def git_blob_sha(payload: bytes) -> str:
    return hashlib.sha1(f"blob {len(payload)}\0".encode("utf-8") + payload).hexdigest()

ROOT = Path(__file__).resolve().parents[1]
ENGINE_ROOT = Path(__file__).resolve().parents[2] / "OpenFooty-Data-Engine"
SNAPSHOT = ROOT / "config/engine_readiness_snapshot_2026-12-01.json"
CATALOGUE = ROOT / "config/engine_competition_season_scope_catalogue_2026-12-01.json"
EXPECTED_ENGINE_COMMIT = "1a1a11452e9ae9e319b1cb19e7aa65ad2ad0a00e"


def _pinned_source(snapshot: dict, key: str) -> tuple[dict, dict]:
    source = snapshot["source_files"][key]
    path = ENGINE_ROOT / source["path"]
    if not path.is_file():
        raise unittest.SkipTest(f"Engine source is not available: {path}")
    assert git_blob_sha(path.read_bytes()) == source["git_blob_sha"]
    return json.loads(path.read_text(encoding="utf-8")), source


def test_engine_snapshot_pins_current_engine_commit_and_sources():
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert snapshot["source_commit_sha"] == EXPECTED_ENGINE_COMMIT
    expected = {
        "readiness_report", "identity_registry", "identity_decisions",
        "membership_decisions", "identity_review_queue", "layer6_manifest",
        "layer6_lineage_asof_register", "layer6_official_rules_adjudication",
        "layer7_lineage", "layer7_semantic_registry",
        "layer7_raw_item_scope_summary", "layer7_official_source_lineage",
        "layer6_rfef_circular84_rule_extract", "layer6_competition_rules_evaluator",
        "layer8_timeline", "layer8_player_impact_contract",
        "identity_progress_report", "layer6_rfef_primera_rule_extract",
        "layer6_datasportsapi_position_semantics", "layer6_premier_league_rule_audit",
        "layer7_metric_comparison_gate", "layer7_metric_comparison_gate_docs",
        "laliga_identity_review", "serie_a_identity_review", "serie_a_profile_evidence",
        "competition_season_scope_catalogue", "foundation_integrity_baseline",
    }
    assert set(snapshot["source_files"]) == expected
    for source in snapshot["source_files"].values():
        assert len(source["git_blob_sha"]) == 40
        assert source["path"]


def test_vendored_engine_catalogue_matches_exact_engine_blob_pin():
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    expected = snapshot["source_files"]["competition_season_scope_catalogue"]["git_blob_sha"]
    assert git_blob_sha(CATALOGUE.read_bytes()) == expected
    assert snapshot["source_files"]["layer7_semantic_registry"]["git_blob_sha"] == "77fade6630bb91dc3077d4ebc02d7ff5e093f048"
    assert snapshot["source_files"]["layer7_official_source_lineage"]["git_blob_sha"] == "a42f5c00f5bd020576b6b86d54537c6ec530f7fa"


def test_layer7_source_lineage_is_visible_and_never_approves_independence():
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    lineage, source = _pinned_source(snapshot, "layer7_official_source_lineage")
    assert source["path"].endswith("layer7_official_source_lineage_2026-11-30.json")
    assert lineage["aggregate"]["competitions_reviewed"] == 9
    assert lineage["datasportsapi_upstream"]["upstream_collector_identity"].startswith("UNKNOWN")
    assert lineage["aggregate"]["independence_verified"] == 0
    assert lineage["aggregate"]["metrics_approved"] == 0
    assert "INDEPENDENCE_UNRESOLVED" in lineage["decision"]
    assert lineage["controls"]["feature_activation"] is False
    assert lineage["controls"]["prediction"] is False


def test_layer6_rfef_rules_are_visible_but_not_prediction_eligible():
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    rfef, source = _pinned_source(snapshot, "layer6_rfef_circular84_rule_extract")
    assert source["path"].endswith("layer6_rfef_circular84_rule_extract_2026-11-30.json")
    assert snapshot["source_files"]["layer6_competition_rules_evaluator"]["path"] == "src/openfooty/layer6_competition_rules.py"
    assert rfef["competition"] == "Segunda División"
    assert rfef["season"] == "2026/27"
    assert set(rfef["articles"]) == {"14", "16", "17", "18", "31"}
    assert rfef["controls"]["canonical_rule_eligibility"] is False
    assert rfef["evidence_limits"]["provider_rule_equivalence_approved"] is False
    assert rfef["evidence_limits"]["official_publisher_asof_verified"] is False
    assert rfef["controls"]["prediction"] is False
    assert snapshot["source_files"]["layer6_rfef_circular84_rule_extract"]["git_blob_sha"] == "c9503660bcd0b2ed899d5e96e6310600deeb4b29"
    assert snapshot["source_files"]["layer6_competition_rules_evaluator"]["git_blob_sha"] == "0e99bcd7e88956f263e3b1ab74a9c00d6b413268"


def test_engine_catalogue_stays_not_prediction_ready():
    catalogue = json.loads(CATALOGUE.read_text(encoding="utf-8"))
    assert catalogue["summary"]["competition_seasons_prediction_ready"] == 0
    assert all(row["readiness"]["prediction_ready"] is False for row in catalogue["competitions"])


def test_current_identity_progress_and_fail_closed_metric_gate_are_pinned():
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    identity = snapshot["readiness"]["team_identity_evidence"]
    gate = snapshot["readiness"]["layer7_evidence"]["comparison_gate"]
    assert identity["evidence_reviewed_teams"] == 138
    assert identity["source_seeded_unreviewed_teams"] == 18
    assert identity["provider_api_links_approved"] == 0
    assert snapshot["source_files"]["identity_progress_report"]["path"] == "diagnostics/identity_review_progress_2026-12-01.json"
    assert gate["status"] == "IMPLEMENTED_FAIL_CLOSED_DIAGNOSTIC_ONLY"
    assert gate["semantic_equivalence_approved"] == 0
    assert gate["model_eligible"] is False
    assert snapshot["readiness"]["decision"].startswith("NOT_PREDICTION_READY")
    baseline = snapshot["readiness"]["foundation_integrity_baseline"]
    assert baseline["audit_date"] == "2026-12-02"
    assert baseline["summary"]["cross_source_fixture_candidates"] == 380
    assert baseline["summary"]["cross_source_fixture_candidates_with_canonical_id"] == 0
    assert snapshot["source_files"]["foundation_integrity_baseline"]["path"] == "diagnostics/prediction_foundation_integrity_baseline_2026-12-02.json"
