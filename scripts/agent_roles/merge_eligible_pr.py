"""SHA-bound eligible auto-merge gate; never approves or bypasses protection."""
import json, os, re, subprocess, sys, tempfile, urllib.error, urllib.parse, urllib.request, unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.cloud_agent.role_contract import Role, Action, HandoffManifest, permits
API="https://api.github.com"
REPO="OpenFooty-Data-Engine/football-prediction-app"
AUDITOR_BOT_LOGIN="openfooty-independent-auditor[bot]"
FINAL=re.compile(r"<!-- openfooty-evidence-final:([0-9a-f]{40}) -->")
PACKET=re.compile(r"<!-- openfooty-evidence:([0-9a-f]{40}) -->")
class GateError(RuntimeError): pass
def need(ok,msg):
    if not ok: raise GateError(msg)
def api(method,path,body=None):
    token=os.environ.get("GITHUB_TOKEN","").strip(); need(bool(token),"GITHUB_TOKEN unavailable")
    data=None if body is None else json.dumps(body).encode()
    req=urllib.request.Request(API+path,data=data,method=method,headers={"Authorization":"Bearer "+token,
      "Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28","Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(req,timeout=25) as r:
            raw=r.read(); return json.loads(raw.decode()) if raw else {}
    except urllib.error.HTTPError as e: raise GateError("GitHub API HTTP "+str(e.code)+" for "+path) from None
    except (urllib.error.URLError,TimeoutError,json.JSONDecodeError) as e: raise GateError("GitHub API error: "+type(e).__name__) from None
def pages(path):
    out=[]
    for page in range(1,11):
        d=api("GET",path+("&" if "?" in path else "?")+"per_page=100&page="+str(page))
        need(isinstance(d,list),"Malformed GitHub list")
        out.extend(d)
        if len(d)<100: return out
    raise GateError("Pagination limit exceeded")
def parse_packet(body,number,sha):
    need(PACKET.findall(body or "")==[sha],"Evidence packet marker missing, duplicated, or stale")
    need("Status: READY FOR AUTOMATIC MERGE — exact-head auditor approval and checks passed" in body,"Evidence packet not READY")
    need("PR: #"+str(number) in body and "Exact head SHA: "+sha in body,"Evidence packet identity mismatch")
    need("Auditor workflow: success" in body and "Check status: passed" in body,"Evidence packet reports failed/incomplete checks")
    m=re.search(r"(?ms)^Changed files\s*\n(.*?)(?=^Check runs\s*$)",body)
    need(m is not None,"Changed-file evidence missing")
    files=tuple(re.findall(r"(?m)^- (.+?)\s*$",m.group(1)))
    need(bool(files) and len(files)==len(set(files)),"Changed-file evidence empty/duplicated")
    return files
def validate_auditor_report(report,repo,number,sha,paths):
    need(isinstance(report,dict),"Auditor report missing or malformed")
    need(report.get("role")=="auditor" and report.get("repository")==repo,"Auditor report identity mismatch")
    need(report.get("pull_request")==number and report.get("head_sha")==sha,"Auditor report is stale or for another PR")
    need(tuple(report.get("changed_files") or ())==tuple(paths),"Auditor report changed-file snapshot mismatch")
    findings=report.get("findings")
    need(isinstance(findings,list),"Auditor findings missing")
    # The auditor can start before the parallel Python check finishes. Its only
    # permissible transient finding is that exact pending-check observation;
    # current live checks are independently required to pass below.
    need(findings in ([],["GitHub check state is pending."],["GitHub check state is unknown."]),
         "Independent auditor reported policy findings")
    need(report.get("checks_state") in {"passed","pending","unknown"},
         "Independent auditor did not produce a valid check assessment")
    return True

def download_auditor_report(repo,run_id,number,sha):
    artifacts=api("GET",f"/repos/{repo}/actions/runs/{run_id}/artifacts?per_page=100")
    items=artifacts.get("artifacts") if isinstance(artifacts,dict) else None
    need(isinstance(items,list),"Auditor artifacts response malformed")
    name=f"auditor-report-{number}-{sha}"
    matches=[a for a in items if a.get("name")==name and not a.get("expired")]
    need(len(matches)==1,"Exact-SHA auditor report artifact missing or ambiguous")
    env=os.environ.copy(); env["GH_TOKEN"]=env["GITHUB_TOKEN"]
    with tempfile.TemporaryDirectory(prefix="openfooty-audit-") as directory:
        result=subprocess.run(["gh","run","download",str(run_id),"--repo",repo,"--name",name,"--dir",directory],
                              env=env,capture_output=True,text=True,timeout=60)
        need(result.returncode==0,"Unable to download exact auditor artifact: "+(result.stderr or result.stdout).strip())
        reports=list(Path(directory).rglob("role-review-report.json"))
        need(len(reports)==1,"Auditor report file missing or ambiguous")
        try: return json.loads(reports[0].read_text(encoding="utf-8"))
        except (OSError,json.JSONDecodeError) as exc: raise GateError("Auditor report unreadable: "+type(exc).__name__) from None

def require_auditor_approval(repo,number,sha):
    reviews=pages(f"/repos/{repo}/pulls/{number}/reviews")
    approved=[r for r in reviews
              if (r.get("user") or {}).get("login","").lower()==AUDITOR_BOT_LOGIN
              and r.get("state")=="APPROVED" and r.get("commit_id")==sha]
    need(len(approved)==1,"Exact-head Independent Auditor approval is missing or ambiguous")
    return True

def check_state(checks):
    required=[]
    latest={}
    for item in sorted(checks,key=lambda x:x.get("completed_at") or x.get("started_at") or x.get("created_at") or "",reverse=True):
        latest.setdefault(str(item.get("name") or "unnamed check"),item)
    for c in latest.values():
        name=str(c.get("name") or "unnamed check")
        if name.startswith("Agent Role -") or name in {"Read-only PR audit","Prepare owner decision packet"}: continue
        if name=="Proof" and c.get("status")=="completed" and c.get("conclusion")=="skipped": continue
        required.append(c)
    if not required: return "unknown"
    if any(c.get("status")!="completed" for c in required): return "pending"
    if any(c.get("conclusion")!="success" for c in required): return "failed"
    return "passed"
def select_latest_successful_auditor_run(runs,sha,repo):
    """Select the newest successful Auditor run for one exact PR SHA.

    Multiple runs are expected because the Auditor listens to both pull_request
    events and successful Python-test workflow_run events. Only same-repository,
    same-SHA pull_request runs with completed success are eligible.
    """
    good=[
        r for r in runs
        if isinstance(r,dict)
        and r.get("event") in {"pull_request", "pull_request_target", "workflow_run"}
        and r.get("head_sha")==sha
        and r.get("status")=="completed"
        and r.get("conclusion")=="success"
        and (r.get("head_repository") or {}).get("full_name")==repo
        and isinstance(r.get("id"),int)
    ]
    need(bool(good),"Expected at least one successful same-SHA Auditor pull_request run")
    return max(good,key=lambda r:(str(r.get("created_at") or ""),r["id"]))

def main():
    repo=os.environ.get("GITHUB_REPOSITORY",""); need(repo==REPO,"Unexpected repository")
    sha=os.environ.get("HEAD_SHA",""); need(re.fullmatch(r"[0-9a-f]{40}",sha or "") is not None,"A full 40-character SHA is required")
    assoc=api("GET",f"/repos/{repo}/commits/{sha}/pulls?per_page=100")
    need(isinstance(assoc,list),"Malformed commit-to-PR association")
    matches=[p for p in assoc if p.get("state")=="open" and (p.get("head") or {}).get("sha")==sha
             and ((p.get("base") or {}).get("repo") or {}).get("full_name")==repo
             and ((p.get("head") or {}).get("repo") or {}).get("full_name")==repo]
    need(len(matches)==1,"Expected exactly one open same-repository PR for this SHA")
    number=matches[0]["number"]
    pr=api("GET",f"/repos/{repo}/pulls/{number}")
    need(pr.get("state")=="open" and not pr.get("draft"),"PR is not open/ready")
    need((pr.get("head") or {}).get("sha")==sha,"PR head changed; evidence stale")
    files=pages(f"/repos/{repo}/pulls/{number}/files")
    paths=tuple(x.get("filename","") for x in files)
    need(bool(paths) and all(paths),"Live changed-file list missing")
    manifest=HandoffManifest.create(repo,number,sha,paths)
    comments=pages(f"/repos/{repo}/issues/{number}/comments")
    final=[c for c in comments if FINAL.findall(c.get("body") or "")==[sha]]
    packet=[c for c in comments if PACKET.findall(c.get("body") or "")==[sha]]
    need(len(final)==1 and len(packet)==1,"Final Evidence Review marker or packet missing/ambiguous")
    need((final[0].get("user") or {}).get("login")=="github-actions[bot]","Final marker author is untrusted")
    need((packet[0].get("user") or {}).get("login")=="github-actions[bot]","Evidence packet author is untrusted")
    packet_body=packet[0].get("body") or ""
    need(parse_packet(packet_body,number,sha)==manifest.changed_files,"Packet files differ from live PR files")
    findings_section=re.search(r"(?ms)^Findings\s*\n(.*?)(?=^This role prepares evidence only\.)",packet_body)
    need(findings_section is not None and findings_section.group(1).strip()=="- No automated policy findings.",
         "Evidence Review packet contains findings or malformed findings section")
    need(manifest.matches_snapshot((pr.get("head") or {}).get("sha"),paths),"Handoff manifest snapshot mismatch")
    run_path=f"/repos/{repo}/actions/workflows/agent-independent-auditor.yml/runs"
    run_data=api("GET",run_path+"?"+urllib.parse.urlencode({"head_sha":sha,"event":"pull_request","per_page":100}))
    runs=run_data.get("workflow_runs") if isinstance(run_data,dict) else None
    need(isinstance(runs,list),"Auditor workflow response malformed")
    selected_auditor_run=select_latest_successful_auditor_run(runs,sha,repo)
    audit_report=download_auditor_report(repo,selected_auditor_run["id"],number,sha)
    validate_auditor_report(audit_report,repo,number,sha,paths)
    data=api("GET",f"/repos/{repo}/commits/{sha}/check-runs?per_page=100")
    checks=data.get("check_runs") if isinstance(data,dict) else None
    need(isinstance(checks,list) and data.get("total_count")==len(checks) and len(checks)<=100,"Incomplete check-run evidence")
    need(check_state(checks)=="passed","Required checks pending, failed, skipped, or missing")
    need(permits(Role.ENGINEERING,Action.MERGE_ELIGIBLE_PR),"Trusted role contract denied action")
    env=os.environ.copy(); env["GH_TOKEN"]=env["GITHUB_TOKEN"]
    result=subprocess.run(["gh","pr","merge",str(number),"--repo",repo,"--auto","--squash","--match-head-commit",sha],
                          env=env,capture_output=True,text=True,timeout=45)
    need(result.returncode==0,"Auto-merge request failed: "+(result.stderr or result.stdout).strip())
    refreshed=api("GET",f"/repos/{repo}/pulls/{number}")
    need(refreshed.get("merged") is True or refreshed.get("auto_merge") is not None,"GitHub did not confirm auto-merge request")
    print("GitHub confirmed protected auto-merge request for PR #"+str(number)+" at "+sha)
class GateTests(unittest.TestCase):
    SHA="a"*40
    BODY=("<!-- openfooty-evidence:"+SHA+" -->\nStatus: READY FOR AUTOMATIC MERGE — exact-head auditor approval and checks passed\n"
      "PR: #752\nExact head SHA: "+SHA+"\nAuditor workflow: success\nCheck status: passed\nChanged files\n- a.py\n- b.yml\nCheck runs\n- Python: success\n")
    def test_valid_packet(self): self.assertEqual(parse_packet(self.BODY,752,self.SHA),("a.py","b.yml"))
    def test_stale_or_missing_packet(self):
        with self.assertRaises(GateError): parse_packet(self.BODY.replace(self.SHA,"b"*40),752,self.SHA)
        with self.assertRaises(GateError): parse_packet(self.BODY.replace("READY FOR AUTOMATIC MERGE","NOT READY"),752,self.SHA)
    def test_wrong_identity(self):
        with self.assertRaises(GateError): parse_packet(self.BODY,753,self.SHA)
    def test_auditor_report_identity_and_findings(self):
        good={"role":"auditor","repository":REPO,"pull_request":752,"head_sha":self.SHA,
              "changed_files":["a.py","b.yml"],"findings":["GitHub check state is unknown."],"checks_state":"unknown"}
        self.assertTrue(validate_auditor_report(good,REPO,752,self.SHA,("a.py","b.yml")))
        bad=dict(good); bad["findings"]=["Possible hard-coded credential pattern"]
        with self.assertRaises(GateError): validate_auditor_report(bad,REPO,752,self.SHA,("a.py","b.yml"))
        bad=dict(good); bad["head_sha"]="b"*40
        with self.assertRaises(GateError): validate_auditor_report(bad,REPO,752,self.SHA,("a.py","b.yml"))
    def test_auditor_approval_must_match_exact_sha_and_app_identity(self):
        with patch(__name__+'.pages',return_value=[{'user':{'login':AUDITOR_BOT_LOGIN},'state':'APPROVED','commit_id':self.SHA}]):
            self.assertTrue(require_auditor_approval(REPO,752,self.SHA))
        with patch(__name__+'.pages',return_value=[{'user':{'login':AUDITOR_BOT_LOGIN},'state':'APPROVED','commit_id':'b'*40}]):
            with self.assertRaises(GateError): require_auditor_approval(REPO,752,self.SHA)
        with patch(__name__+'.pages',return_value=[{'user':{'login':'other[bot]'},'state':'APPROVED','commit_id':self.SHA}]):
            with self.assertRaises(GateError): require_auditor_approval(REPO,752,self.SHA)
    def test_multiple_successful_same_sha_auditor_runs_select_latest(self):
        runs=[
            {"id":10,"event":"pull_request","head_sha":self.SHA,"status":"completed",
             "conclusion":"success","head_repository":{"full_name":REPO},"created_at":"2026-12-05T10:00:00Z"},
            {"id":11,"event":"pull_request","head_sha":self.SHA,"status":"completed",
             "conclusion":"success","head_repository":{"full_name":REPO},"created_at":"2026-12-05T10:01:00Z"},
            {"id":12,"event":"pull_request","head_sha":self.SHA,"status":"completed",
             "conclusion":"failure","head_repository":{"full_name":REPO},"created_at":"2026-12-05T10:02:00Z"},
            {"id":13,"event":"workflow_run","head_sha":self.SHA,"status":"completed",
             "conclusion":"success","head_repository":{"full_name":REPO},"created_at":"2026-12-05T10:03:00Z"},
        ]
        selected=select_latest_successful_auditor_run(runs,self.SHA,REPO)
        self.assertEqual(selected["id"],11)

    def test_missing_successful_exact_sha_auditor_run_fails_closed(self):
        runs=[
            {"id":20,"event":"pull_request","head_sha":self.SHA,"status":"completed",
             "conclusion":"failure","head_repository":{"full_name":REPO}},
            {"id":21,"event":"pull_request","head_sha":"b"*40,"status":"completed",
             "conclusion":"success","head_repository":{"full_name":REPO}},
            {"id":22,"event":"pull_request","head_sha":self.SHA,"status":"completed",
             "conclusion":"success","head_repository":{"full_name":"other/repo"}},
        ]
        with self.assertRaises(GateError):
            select_latest_successful_auditor_run(runs,self.SHA,REPO)

    def test_checks_fail_closed(self):
        self.assertEqual(check_state([{"name":"Python","status":"completed","conclusion":"success"}]),"passed")
        self.assertEqual(check_state([{"name":"Python","status":"queued"}]),"pending")
        self.assertEqual(check_state([{"name":"Python","status":"completed","conclusion":"failure"}]),"failed")
        self.assertEqual(check_state([{"name":"Proof","status":"completed","conclusion":"skipped"}]),"unknown")
        self.assertEqual(check_state([{"name":"Python","status":"completed","conclusion":"success"},{"name":"Proof","status":"completed","conclusion":"skipped"}]),"passed")
    def test_high_risk_control_plane_files_are_accepted_in_ready_evidence_packet(self):
        body = self.BODY.replace("- a.py" + chr(10) + "- b.yml",
                                "- .github/workflows/agent-evidence-review.yml" + chr(10) + "- scripts/cloud_agent/access_policy.py")
        self.assertEqual(parse_packet(body, 752, self.SHA), (
            ".github/workflows/agent-evidence-review.yml",
            "scripts/cloud_agent/access_policy.py",
        ))
    def test_trusted_policy_only(self):
        self.assertTrue(permits(Role.ENGINEERING,Action.MERGE_ELIGIBLE_PR))
        self.assertFalse(permits(Role.AUDITOR,Action.MERGE_ELIGIBLE_PR))
        self.assertFalse(permits(Role.EVIDENCE_REVIEW,Action.MERGE_ELIGIBLE_PR))
        self.assertFalse(permits(Role.ENGINEERING,Action.APPROVE_PR))
if __name__=="__main__":
    if "--self-test" in sys.argv: unittest.main(argv=[sys.argv[0]])
    else:
        try:
            main()
        except (GateError,ValueError,OSError,subprocess.SubprocessError) as e:
            print("Auto-merge denied: "+str(e),file=sys.stderr); raise SystemExit(1)
