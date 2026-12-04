"""Read-only agent entry point for scheduled/manual evidence assessments."""
from __future__ import annotations
import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from scripts.prediction_readiness_agent.checkpoints import CheckpointManager
from scripts.prediction_readiness_agent.evidence import collect_evidence, load_json
from scripts.prediction_readiness_agent.readiness import assess
from scripts.prediction_readiness_agent.reporting import build_report

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=".")
    parser.add_argument("--fixture-evidence", default="")
    parser.add_argument("--output", default="reports/prediction_readiness_agent/latest.json")
    parser.add_argument("--checkpoint", default="reports/prediction_readiness_agent/checkpoint.json")
    parser.add_argument("--max-age-hours", type=int, default=72)
    parser.add_argument("--active-prs", default="")
    parser.add_argument("--active-runs", default="")
    args = parser.parse_args()
    root = Path(args.root).resolve()
    now = datetime.now(timezone.utc)
    fixture = None
    if args.fixture_evidence:
        fixture, error = load_json(root, args.fixture_evidence)
        if error:
            fixture = None
    active_prs = []
    if args.active_prs:
        try:
            candidate = json.loads((root / args.active_prs).read_text(encoding="utf-8"))
            active_prs = candidate if isinstance(candidate, list) else []
        except (OSError, json.JSONDecodeError):
            active_prs = []
    active_runs = []
    if args.active_runs:
        try:
            candidate = json.loads((root / args.active_runs).read_text(encoding="utf-8"))
            active_runs = candidate if isinstance(candidate, list) else []
        except (OSError, json.JSONDecodeError):
            active_runs = []
    evidence = collect_evidence(root, now, args.max_age_hours, active_prs, active_runs)
    decision = assess(evidence["payloads"], evidence["reports"], evidence["workstreams"], fixture)
    run_id = os.getenv("GITHUB_RUN_ID", "local")
    commit = os.getenv("GITHUB_SHA", "unknown")
    report = build_report(run_id, commit, decision, evidence)
    output = root / args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    checkpoint = CheckpointManager(root / args.checkpoint)
    previous = checkpoint.load()
    old_tasks = previous.get("tasks", {}) if isinstance(previous.get("tasks"), dict) else {}
    tasks = {}
    for name, status in evidence["workstreams"].items():
        old = old_tasks.get(name, {}) if isinstance(old_tasks.get(name, {}), dict) else {}
        tasks[name] = {
            "task_id": status.get("task_id") or name,
            "owner": status.get("owner") or name,
            "scope": name,
            "status": status.get("status", "missing"),
            "checkpoint": "evidence_assessed",
            "last_successful_step": "evidence_report_loaded" if status.get("status") == "current" else old.get("last_successful_step"),
            "retry_count": int(old.get("retry_count", 0)),
            "blocker": status.get("reason") or ("active ownership conflict" if status.get("status") == "conflict" else None),
            "evidence_path": status.get("path"),
            "updated_at_utc": report["generated_at_utc"],
        }
    checkpoint.save({
        "schema_version": 2,
        "last_run_id": run_id,
        "last_commit": commit,
        "last_status": decision["status"],
        "last_successful_step": "evidence_assessment_and_report",
        "retry_count": int(previous.get("retry_count", 0)),
        "failure_history": previous.get("failure_history", []),
        "tasks": tasks,
        "updated_at_utc": report["generated_at_utc"],
    })
    print(json.dumps({"status": decision["status"], "blockers": decision["blockers"], "report": str(output)}, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
