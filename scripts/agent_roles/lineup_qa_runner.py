"""Read-only, lineup-specific QA review runner."""
import json, os, re, sys
from pathlib import Path
from scripts.agent_roles import lineup_qa_review as core

def infer(payload):
    accounts=[]
    for suffix in ("","2"):
        account=os.environ.get("CLOUDFLARE_ACCOUNT_ID"+suffix,"").strip()
        token=os.environ.get("CLOUDFLARE_API_TOKEN"+suffix,"").strip()
        if account and token and all(account!=x[0] for x in accounts): accounts.append((account,token))
    if not accounts: raise core.ReviewError("No Cloudflare Workers AI account/token pair configured")
    for index,(account,token) in enumerate(accounts):
        try:
            for model in core.MODELS:
                for attempt in range(2):
                    try:
                        envelope=core.request_model(account,token,model,payload)
                        raw=core.model_text(envelope).strip()
                        if not raw or len(raw)>30000: raise core.ReviewError("Empty/oversized model response")
                        value=json.loads(raw)
                        if isinstance(value,dict): return value
                        raise core.ReviewError("Model response is not a JSON object")
                    except core.TemporaryError:
                        if attempt==0:
                            import time
                            time.sleep(8)
                    except (json.JSONDecodeError,core.ReviewError):
                        break
            raise core.ReviewError("Both bounded models failed on this account")
        except core.QuotaError:
            if index==0 and len(accounts)>1:
                print("Primary daily quota exhausted; switching to secondary account.",file=sys.stderr)
                continue
            raise
    raise core.QuotaError("Both Cloudflare accounts exhausted free inference quota")


def validate(value,paths):
    if value.get("decision") not in {"PASS","PASS WITH FINDINGS","FAIL","BLOCKED"}:
        raise core.ReviewError("Unsupported QA decision")
    if not isinstance(value.get("summary"),str) or not value["summary"].strip():
        raise core.ReviewError("Missing QA summary")
    gates=value.get("gates")
    if not isinstance(gates,dict) or set(gates)!=set(core.GATES) or any(v not in {"PASS","FAIL","BLOCKED"} for v in gates.values()):
        raise core.ReviewError("Missing or invalid mandatory QA gate")
    findings=value.get("findings"); unavailable=value.get("unavailable_evidence")
    if not isinstance(findings,list) or not isinstance(unavailable,list):
        raise core.ReviewError("Malformed findings or unavailable-evidence list")
    for item in findings:
        if not isinstance(item,dict) or item.get("severity") not in {"BLOCKER","MAJOR","MINOR","INFO"}:
            raise core.ReviewError("Invalid finding severity")
        if item.get("path") not in paths and item.get("path") not in {".github/workflows/tests.yml","LINEUP_QA_REVIEW_CHECKLIST.md"}:
            raise core.ReviewError("Finding cites an unsupplied path")
        if not all(isinstance(item.get(k),str) for k in ("evidence","reason","required_correction")):
            raise core.ReviewError("Incomplete finding")
    if not isinstance(value.get("scope_security_confirmed"),bool):
        raise core.ReviewError("Missing explicit scope/security decision")
    return value


def enforce(report,test_result,commands):
    if test_result!="success":
        report["decision"]="FAIL"
        report["findings"].append({"severity":"MAJOR","path":".github/workflows/tests.yml",
          "evidence":"Exact-SHA Python tests concluded "+test_result,
          "reason":"Required offline validation did not pass.",
          "required_correction":"Resolve failed/cancelled checks and rerun exact-SHA tests."})
    if not commands:
        report["decision"]="BLOCKED"; report["gates"]["offline_test_evidence"]="BLOCKED"
        report["unavailable_evidence"].append("Exact test commands were not recoverable from the tested workflow.")
    if not report["scope_security_confirmed"]:
        report["decision"]="BLOCKED"; report["gates"]["scope_and_security"]="BLOCKED"
    severities={f["severity"] for f in report["findings"]}
    if any(v=="FAIL" for v in report["gates"].values()) or severities & {"BLOCKER","MAJOR"}:
        report["decision"]="FAIL"
    elif any(v=="BLOCKED" for v in report["gates"].values()) or report["unavailable_evidence"]:
        report["decision"]="BLOCKED"
    elif report["findings"] and report["decision"]=="PASS":
        report["decision"]="PASS WITH FINDINGS"
    elif report["decision"]=="PASS" and any(v!="PASS" for v in report["gates"].values()):
        report["decision"]="BLOCKED"
    return report
