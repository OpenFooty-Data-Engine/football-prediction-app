import hashlib
import json
from pathlib import Path


def git_blob_sha(payload: bytes) -> str:
    return hashlib.sha1(f"blob {len(payload)}\\0".encode("utf-8") + payload).hexdigest()

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "config/engine_readiness_snapshot_2026-11-30.json"
CATALOGUE = ROOT / "config/engine_competition_season_scope_catalogue_2026-11-30.json"
EXPECTED_ENGINE_COMMIT = "2ce53816b18d8e4cd9a25fbbadab1753668a642d"


def test_engine_snapshot_pins_current_engine_commit_and_sources():
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert snapshot["source_commit_sha"] == EXPECTED_ENGINE_COMMIT
    expected = {
        "readiness_report", "identity_registry", "identity_decisions",
        "membership_decisions", "identity_review_queue", "layer6_manifest",
        "layer6_lineage_asof_register", "layer6_official_rules_adjudication",
        "layer7_lineage", "layer7_semantic_registry",
        "layer7_raw_item_scope_summary", "layer7_official_source_lineage",
        "layer8_timeline", "layer8_player_impact_contract",
        "competition_season_scope_catalogue",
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
    evidence = snapshot["readiness"]["layer7_evidence"]["official_source_lineage"]
    source = snapshot["source_files"]["layer7_official_source_lineage"]
    assert evidence["source"] == source["path"]
    assert evidence["competitions_reviewed"] == 9
    assert evidence["datasportsapi_upstream_identity"] == "UNKNOWN"
    assert evidence["independence_verified"] == 0
    assert "ALL_17_METRIC_FAMILIES_REMAIN_INELIGIBLE" in evidence["metric_eligibility_effect"]


def test_engine_catalogue_stays_not_prediction_ready():
    catalogue = json.loads(CATALOGUE.read_text(encoding="utf-8"))
    assert catalogue["summary"]["competition_seasons_prediction_ready"] == 0
    assert all(row["readiness"]["prediction_ready"] is False for row in catalogue["competitions"])
