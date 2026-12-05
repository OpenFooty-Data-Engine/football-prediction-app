"""Read-only freshness monitor for archived football data-pipeline reports."""
from __future__ import annotations
import argparse, json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPORT_POLICIES = (
    {"name":"upcoming_fixture_collection","path":"reports/free_fixture_provider_refresh/latest.json","timestamp_fields":("run_at","generated_at_utc"),"max_age_hours":36},
    {"name":"independent_provider_collection","path":"reports/independent_provider_refresh/latest.json","timestamp_fields":("generated_at_utc","run_at"),"max_age_hours":48},
    {"name":"learning_readiness_evidence","path":"reports/learning_readiness/latest.json","timestamp_fields":("generated_at_utc","run_at"),"max_age_hours":48},
)

def _parse_timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip(): return None
    try: parsed = datetime.fromisoformat(value.strip().replace("Z","+00:00"))
    except ValueError: return None
    if parsed.tzinfo is None: return None
    return parsed.astimezone(timezone.utc)

def assess_report_freshness(report: Mapping[str,Any] | None, *, now: datetime, timestamp_fields: tuple[str,...], max_age_hours: float) -> dict[str,Any]:
    value = field = None
    if isinstance(report, Mapping):
        for candidate in timestamp_fields:
            if report.get(candidate) is not None:
                value, field = report[candidate], candidate
                break
    timestamp = _parse_timestamp(value)
    if timestamp is None:
        return {"status":"unknown","timestamp_field":field,"timestamp_utc":None,"age_hours":None,"max_age_hours":max_age_hours,"reason":"Report timestamp is missing, invalid, or lacks a timezone."}
    age = (now.astimezone(timezone.utc)-timestamp).total_seconds()/3600
    if age < 0: status, reason = "invalid", "Report timestamp is in the future."
    elif age > max_age_hours: status, reason = "stale", "Report is older than its configured monitoring window."
    else: status, reason = "fresh", "Report is within its configured monitoring window."
    return {"status":status,"timestamp_field":field,"timestamp_utc":timestamp.isoformat().replace("+00:00","Z"),"age_hours":round(age,2),"max_age_hours":max_age_hours,"reason":reason}

def build_freshness_report(repository_root: Path, *, now: datetime | None = None, policies: tuple[Mapping[str,Any],...] = REPORT_POLICIES) -> dict[str,Any]:
    assessed_at = now or datetime.now(timezone.utc)
    rows=[]
    for policy in policies:
        path=repository_root/str(policy["path"]); parsed=None; error=None
        if path.is_file():
            try:
                loaded=json.loads(path.read_text(encoding="utf-8"))
                if isinstance(loaded,Mapping): parsed=loaded
                else: error="Report JSON root is not an object."
            except (OSError,json.JSONDecodeError) as exc: error=f"Report could not be read: {type(exc).__name__}."
        else: error="Latest report file is missing."
        result=assess_report_freshness(parsed,now=assessed_at,timestamp_fields=tuple(policy["timestamp_fields"]),max_age_hours=float(policy["max_age_hours"]))
        if error: result.update(status="unknown",reason=error)
        rows.append({"name":policy["name"],"path":str(policy["path"]),**result})
    statuses={row["status"] for row in rows}
    overall="stale" if statuses & {"stale","invalid"} else ("unknown" if "unknown" in statuses else "fresh")
    return {"report_name":"data_pipeline_freshness","generated_at_utc":assessed_at.astimezone(timezone.utc).isoformat().replace("+00:00","Z"),"overall_status":overall,"sources_checked":len(rows),"fresh_sources":sum(r["status"]=="fresh" for r in rows),"stale_sources":sum(r["status"]=="stale" for r in rows),"unknown_sources":sum(r["status"]=="unknown" for r in rows),"invalid_sources":sum(r["status"]=="invalid" for r in rows),"safety":{"provider_requests_made":0,"database_writes":0,"football_data_mutations":0,"prediction_writes":0,"missing_data_imputed":False},"sources":rows}

def render_markdown(report: Mapping[str,Any]) -> str:
    lines=["# Data-pipeline freshness","",f"- Overall: **{report['overall_status'].upper()}**",f"- Assessed at: `{report['generated_at_utc']}`",f"- Sources: {report['fresh_sources']} fresh, {report['stale_sources']} stale, {report['unknown_sources']} unknown, {report['invalid_sources']} invalid","","| Source | Status | Age (hours) | Limit (hours) | Reason |","|---|---:|---:|---:|---|"]
    for row in report["sources"]:
        age="—" if row["age_hours"] is None else str(row["age_hours"])
        lines.append(f"| {row['name']} | {row['status']} | {age} | {row['max_age_hours']} | {row['reason']} |")
    lines.extend(("","This is a read-only report-timestamp check; it does not establish provider transport health or the validity of underlying observations.",""))
    return "\n".join(lines)

def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path.cwd())
    parser.add_argument("--json",type=Path,default=Path("reports/data_pipeline_freshness/latest.json"))
    parser.add_argument("--markdown",type=Path,default=Path("reports/data_pipeline_freshness/latest.md"))
    args=parser.parse_args(); root=args.root.resolve()
    report=build_freshness_report(root)
    jp=root/args.json; mp=root/args.markdown
    jp.parent.mkdir(parents=True,exist_ok=True); mp.parent.mkdir(parents=True,exist_ok=True)
    jp.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    mp.write_text(render_markdown(report),encoding="utf-8")
    print(render_markdown(report))
    return 0 if report["overall_status"]=="fresh" else 1

if __name__=="__main__": raise SystemExit(main())
