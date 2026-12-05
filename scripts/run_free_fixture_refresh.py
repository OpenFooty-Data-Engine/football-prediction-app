"""Run and archive the scheduled free-fixture observation refresh."""
from __future__ import annotations
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from free_fixture_provider_refresh import refresh_free_fixture_sources

def main() -> int:
    now = datetime.now(timezone.utc)
    output_dir = Path("reports/free_fixture_provider_refresh")
    archive_dir = output_dir / "archive"
    output_dir.mkdir(parents=True, exist_ok=True)
    archive_dir.mkdir(parents=True, exist_ok=True)
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    try:
        report = refresh_free_fixture_sources(
            __import__("os").environ.get("PROVIDER_DATABASE_URL", "").strip(),
            bzzoiro_token=__import__("os").environ.get("BZZOIRO_API_TOKEN") or None,
            highlightly_token=__import__("os").environ.get("HIGHLIGHTLY_API_KEY") or __import__("os").environ.get("API_FOOTBALL_KEY") or None,
            highlightly_terms_acknowledged=__import__("os").environ.get("FREE_FIXTURE_TERMS_ACK_HIGHLIGHTLY", "").strip().lower() in {"1","true","yes","on"},
            highlightly_non_betting_confirmed=__import__("os").environ.get("HIGHLIGHTLY_NON_BETTING_USE_CONFIRMED", "").strip().lower() in {"1","true","yes","on"},
            api_ninjas_token=__import__("os").environ.get("API_NINJAS_API_KEY") or __import__("os").environ.get("API_NINJAS_KEY") or None,
        )
        report["run_status"] = "completed"
        exit_code = 0
    except Exception as exc:
        report = {
            "run_at": now.isoformat(),
            "run_status": "failed",
            "error_type": type(exc).__name__,
            "error": str(exc)[:500],
            "providers": {},
            "canonical_fixture_writes": 0,
            "prediction_ledger_writes": 0,
        }
        exit_code = 1
    report["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
    latest = output_dir / "latest.json"
    archived = archive_dir / f"{stamp}.json"
    payload = json.dumps(report, indent=2, sort_keys=True, default=str) + "\n"
    latest.write_text(payload, encoding="utf-8")
    archived.write_text(payload, encoding="utf-8")
    summary = Path(__import__("os").environ.get("GITHUB_STEP_SUMMARY", "/dev/null"))
    with summary.open("a", encoding="utf-8") as handle:
        handle.write("# Free-fixture provider refresh\n\n")
        handle.write(f"- Status: **{report['run_status']}**\n")
        handle.write(f"- Generated: `{report['generated_at_utc']}`\n")
        handle.write("- Canonical fixture writes: 0\n- Prediction-ledger writes: 0\n")
        if exit_code:
            handle.write(f"- Error: `{report['error_type']}: {report['error']}`\n")
        else:
            for name, result in report.get("providers", {}).items():
                handle.write(f"- {name}: {result.get('observation_count', 0)} observations; "
                             f"{result.get('eligible_for_review_count', 0)} eligible for review\n")
    print(payload)
    return exit_code

if __name__ == "__main__":
    raise SystemExit(main())
