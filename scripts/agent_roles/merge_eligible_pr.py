"""SHA-bound eligible auto-merge gate; never approves or bypasses protection."""
import json, os, re, subprocess, sys, urllib.error, urllib.parse, urllib.request, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT)) if str(ROOT) not in sys.path else None
from scripts.cloud_agent.role_contract import Role, Action, HandoffManifest, permits

API="https://api.github.com"
REPO="OpenFooty-Data-Engine/football-prediction-app"
BOT="github-actions[bot]"
FINAL=re.compile(r"<!-- openfooty-evidence-final:([0-9a-f]{40}) -->")
PACKET=re.compile(r"<!-- openfooty-evidence:([0-9a-f]{40}) -->")
class GateError(RuntimeError): pass

def need(ok,msg):
    if not ok: raise GateError(msg)

def request(method,path,body=None):
    token=os.environ.get("GITHUB_TOKEN","").strip()
    need(bool(token),"GITHUB_TOKEN unavailable")
    data=None if body is None else json.dumps(body).encode()
    req=urllib.request.Request(API+path,data=data,method=method,headers={
        "Authorization":"Bearer "+token,"Accept":"application/vnd.github+json",
        "X-GitHub-Api-Version":"2022-11-28","Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(req,timeout=25) as r:
            raw=r.read(); return json.loads(raw.decode()) if raw else {}
    except urllib.error.HTTPError as e: raise GateError("GitHub API HTTP "+str(e.code)+" for "+path) from None
    except (urllib.error.URLError,TimeoutError,json.JSONDecodeError) as e: raise GateError("GitHub API error: "+type(e).__name__) from None

def pages(path):
    out=[]
    for page in range(1,11):
        d=request("GET",path+("&" if "?" in path else "?")+"per_page=100&page="+str(page))
        need(isinstance(d,list),"Malformed GitHub list")
        out.extend(d)
        if len(d)<100: return out
    raise GateError("Pagination limit exceeded")

def parse_packet(body,number,sha):
    marks=PACKET.findall(body or "")
    need(marks==[sha],"Evidence packet marker missing, duplicated, or stale")
    need("Status: READY FOR HUMAN REVIEW ONLY — not approval or merge authorization" in body,"Evidence packet not READY")
    need("PR: #"+str(number) in body and "Exact head SHA: "+sha in body,"Evidence packet identity mismatch")
    need("Auditor workflow: success" in body and "Check status: passed" in body,"Evidence packet reports failed or incomplete checks")
    m=re.search(r"(?ms)^Changed files\s*\n(.*?)(?=^Check runs\s*$)",body)
    need(m is not None,"Changed-file evidence missing")
    files=tuple(re.findall(r"(?m)^- (.+?)\s*$",m.group(1)))
    need(bool(files) and len(files)==len(set(files)),"Changed-file evidence empty or duplicated")
    return files

def check_state(checks):
    required=[]
    for c in checks:
        name=str(c.get("name") or "unnamed check")
        if name.startswith("Agent Role -") or name in {"Read-only PR audit","Prepare owner decision packet"}: continue
        if name=="Proof" and c.get("status")=="completed" and c.get("conclusion")=="skipped": continue
        required.append(c)
    if not required: return "unknown"
    if any(c.get("status")!="completed" for c in required): return "pending"
    if any(c.get("conclusion")!="success" for c in required): return "failed"
    return "passed"

def main():
    repo=os.environ.get("GITHUB_REPOSITORY","")
    need(repo==REPO,"Unexpected repository")
    need(os.environ.get("COMMENT_AUTHOR")==BOT,"Untrusted trigger author")
    number=int(os.environ.get("PR_NUMBER","0")); need(number>0,"Invalid PR number")
    body=os.environ.get("COMMENT_BODY","")
    markers=FINAL.findall(body); need(len(markers)==1,"Trigger must contain one final SHA marker")
    sha=markers[0]; comment_id=os.environ.get("COMMENT_ID","")
    assoc=request("GET",f"/repos/{repo}/commits/{sha}/pulls?per_page=100")
    need(isinstance(assoc,list),"Malformed commit-to-PR association")
    matches=[p for p in assoc if p.get("number")==number and p.get("state")=="open"
             and (p.get("head") or {}).get("sha")==sha
             and ((p.get("base") or {}).get("repo") or {}).get("full_name")==repo]
    need(len(matches)==1,"Expected exactly one open PR for this exact SHA")
    pr=request("GET",f"/repos/{repo}/pulls/{number}")
    need(pr.get("state")=="open" and not pr.get("draft"),"PR is not open/ready")
    need(((pr.get("base") or {}).get("repo") or {}).get("full_name")==repo,"Wrong base repository")
    need(((pr.get("head") or {}).get("repo") or {}).get("full_name")==repo,"Cross-repository PR denied")
    need((pr.get("head") or {}).get("sha")==sha,"PR head changed; stale evidence")
    files=pages(f"/repos/{repo}/pulls/{number}/files")
    paths=tuple(x.get("filename","") for x in files)
    need(bool(paths) and all(paths),"Live changed-file list missing")
    manifest=HandoffManifest.create(repo,number,sha,paths)
    comments=pages(f"/repos/{repo}/issues/{number}/comments")
    final=[c for c in comments if FINAL.findall(c.get("body") or "")==[sha]]
    need(len(final)==1 and str(final[0].get("id"))==comment_id,"Final Evidence Review comment missing/ambiguous")
    need((final[0].get("user") or {}).get("login")==BOT,"Final evidence comment author mismatch")
    packets=[c for c in comments if PACKET.findall(c.get("body") or "")==[sha]]
    need(len(packets)==1 and (packets[0].get("user") or {}).get("login")==BOT,"READY packet missing/ambiguous/untrusted")
    need(parse_packet(packets[0].get("body") or "",number,sha)==manifest.changed_files,"Packet files differ from live PR files")
    need(manifest.matches_snapshot((pr.get("head") or {}).get("sha"),paths),"Handoff manifest snapshot mismatch")
    path=f"/repos/{repo}/actions/workflows/agent-independent-auditor.yml/runs"
    runs=request("GET",path+"?"+urllib.parse.urlencode({"head_sha":sha,"event":"pull_request","per_page":100}))
    wr=runs.get("workflow_runs") if isinstance(runs,dict) else None
    need(isinstance(wr,list),"Auditor workflow response malformed")
    good=[r for r in wr if r.get("event")=="pull_request" and r.get("head_sha")==sha
          and r.get("status")=="completed" and r.get("conclusion")=="success"
          and (r.get("head_repository") or {}).get("full_name")==repo]
    need(len(good)==1,"Expected exactly one successful same-SHA Auditor pull_request run")
    check=request("GET",f"/repos/{repo}/commits/{sha}/check-runs?per_page=100")
    checks=check.get("check_runs") if isinstance(check,dict) else None
    need(isinstance(checks,list) and check.get("total_count",len(checks))<=100,"Incomplete check-run evidence")
    need(check_state(checks)=="passed","Required checks pending, failed, skipped, or missing")
    need(permits(Role.ENGINEERING,Action.MERGE_ELIGIBLE_PR),"Trusted role contract denied action")
    env=os.environ.copy(); env["GH_TOKEN"]=env["GITHUB_TOKEN"]
    result=subprocess.run(["gh","pr","merge",str(number),"--repo",repo,"--auto","--squash","--match-head-commit",sha],
                          env=env,capture_output=True,text=True,timeout=45)
    need(result.returncode==0,"Auto-merge request failed: "+(result.stderr or result.stdout).strip())
    refreshed=request("GET",f"/repos/{repo}/pulls/{number}")
    need(refreshed.get("merged") is True or refreshed.get("auto_merge") is not None,
         "GitHub did not confirm auto-merge request")
    print("GitHub confirmed protected auto-merge request for PR #"+str(number)+" at "+sha)

class GateTests(unittest.TestCase):
    SHA="a"*40
    BODY=("<!-- openfooty-evidence:"+SHA+" -->\nStatus: READY FOR HUMAN REVIEW ONLY — not approval or merge authorization\n"
          "PR: #752\nExact head SHA: "+SHA+"\nAuditor workflow: success\nCheck status: passed\n"
          "Changed files\n- a.py\n- b.yml\nCheck runs\n- Python: success\n")
    def test_valid_packet(self): self.assertEqual(parse_packet(self.BODY,752,self.SHA),("a.py","b.yml"))
    def test_stale_or_missing_packet_rejected(self):
        with self.assertRaises(GateError): parse_packet(self.BODY.replace(self.SHA,"b"*40),752,self.SHA)
        with self.assertRaises(GateError): parse_packet(self.BODY.replace("READY FOR HUMAN REVIEW ONLY","NOT READY"),752,self.SHA)
    def test_identity_and_files_rejected(self):
        with self.assertRaises(GateError): parse_packet(self.BODY,753,self.SHA)
        self.assertNotEqual(parse_packet(self.BODY,752,self.SHA),("other.py",))
    def test_checks_fail_closed(self):
        self.assertEqual(check_state([{"name":"test","status":"completed","conclusion":"success"}]),"passed")
        self.assertEqual(check_state([{"name":"test","status":"queued"}]),"pending")
        self.assertEqual(check_state([{"name":"test","status":"completed","conclusion":"failure"}]),"failed")
        self.assertEqual(check_state([{"name":"Proof","status":"completed","conclusion":"skipped"}]),"unknown")
        self.assertEqual(check_state([{"name":"test","status":"completed","conclusion":"success"},{"name":"Proof","status":"completed","conclusion":"skipped"}]),"passed")
    def test_only_trusted_contract_authorizes(self):
        self.assertTrue(permits(Role.ENGINEERING,Action.MERGE_ELIGIBLE_PR))
        self.assertFalse(permits(Role.AUDITOR,Action.MERGE_ELIGIBLE_PR))
        self.assertFalse(permits(Role.EVIDENCE_REVIEW,Action.MERGE_ELIGIBLE_PR))
        self.assertFalse(permits(Role.ENGINEERING,Action.APPROVE_PR))

if __name__=="__main__":
    if "--self-test" in sys.argv: unittest.main(argv=[sys.argv[0]])
    else:
        try: main()
        except (GateError,ValueError,OSError,subprocess.SubprocessError) as e:
            print("Auto-merge denied: "+str(e),file=sys.stderr); raise SystemExit(1)
