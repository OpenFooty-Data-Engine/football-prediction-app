"""Owner-commanded, SHA-bound merge gate for agent PRs containing workflow changes."""
from __future__ import annotations
import json,os,re,sys,time,urllib.error,urllib.request
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from access_policy import safe_target,requires_owner_signoff
API="https://api.github.com"
OWNER="jacksonader003-ship-it"
CONTROL_REPO="OpenFooty-Data-Engine/football-prediction-app"
TARGET_REPOS={"app":CONTROL_REPO,"engine":"OpenFooty-Data-Engine/OpenFooty-Data-Engine"}
BOOTSTRAP_PATHS={".github/workflows/agent-independent-auditor.yml",".github/workflows/agent-evidence-review.yml","scripts/cloud_agent/access_policy.py","scripts/cloud_agent/patch_agent.py","scripts/cloud_agent/signoff_merge.py","scripts/agent_roles/pr_review.py","test_cloud_agent_access_policy.py","test_cloud_agent_patch_agent.py","test_cloud_agent_signoff_gate.py","test_agent_role_pr_review.py"}
OWNER_SIGNOFF_MARKER="Owner sign-off eligibility: exact-SHA owner command."
BOOTSTRAP_PR_NUMBER=739
def request(token,method,url,body=None):
    data=None if body is None else json.dumps(body).encode()
    req=urllib.request.Request(url,data=data,method=method,headers={"Authorization":f"Bearer {token}","Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28","Content-Type":"application/json","User-Agent":"OpenFooty-Owner-Signoff"})
    try:
        with urllib.request.urlopen(req,timeout=45) as response:
            raw=response.read(); return json.loads(raw.decode()) if raw else {}
    except urllib.error.HTTPError as exc: raise RuntimeError(f"GitHub API operation failed with HTTP {exc.code}") from None
    except (urllib.error.URLError,TimeoutError,json.JSONDecodeError) as exc: raise RuntimeError(f"GitHub API operation failed ({type(exc).__name__})") from None
def is_owner_comment(event):
    """Authorize the account that authored the sign-off comment."""
    return event.get("comment", {}).get("user", {}).get("login") == OWNER

def parse_command(body,current_pr):
    value=body.strip()
    m=re.fullmatch(r"/cloud-agent signoff merge ([0-9a-f]{40})",value)
    if m: return "app",int(current_pr),m.group(1)
    m=re.fullmatch(r"/cloud-agent signoff merge (app|engine) ([1-9][0-9]*) ([0-9a-f]{40})",value)
    if m: return m.group(1),int(m.group(2)),m.group(3)
    raise ValueError("Expected exact SHA-bound sign-off command")
def get_runs(token,repo,sha,number):
    data=request(token,"GET",f"{API}/repos/{repo}/actions/runs?head_sha={sha}&per_page=100")
    if data.get("total_count",0)>100: raise RuntimeError("Too many workflow runs; refusing incomplete validation")
    runs=[r for r in data.get("workflow_runs",[]) if r.get("event")=="pull_request" and any(p.get("number")==number for p in r.get("pull_requests",[]))]
    if not runs: raise RuntimeError("No PR workflow runs found for the exact head SHA")
    for run in runs:
        if run.get("status")=="completed" and run.get("conclusion")!="success": raise RuntimeError("A PR workflow failed or was cancelled")
    return all(r.get("status")=="completed" and r.get("conclusion")=="success" for r in runs)
def is_manual_agent_pr(pr):
    return str(pr.get('head', {}).get('ref', '')).startswith(('agent/','monitor/')) and OWNER_SIGNOFF_MARKER in pr.get('body', '')

def is_bootstrap_pr(pr, paths):
    return (pr.get('number') == BOOTSTRAP_PR_NUMBER
        and pr.get('head', {}).get('ref') == 'agent/role-control-plane-bootstrap'
        and pr.get('title') == 'feat: activate isolated auditor and evidence workflows'
        and 'One-time signoff gate bootstrap.' in pr.get('body', '')
        and set(paths) == BOOTSTRAP_PATHS)
def main():
    token=os.environ.get("GH_AGENT_TOKEN","").strip()
    if not token: raise SystemExit("Owner sign-off token is unavailable")
    event=json.loads(Path(os.environ["EVENT_PATH"]).read_text(encoding="utf-8"))
    if event.get("repository",{}).get("full_name")!=CONTROL_REPO or not is_owner_comment(event):
        raise SystemExit("Only the repository owner may issue sign-off from the public control repository")
    issue=event.get("issue",{})
    if not issue.get("pull_request"): raise SystemExit("Sign-off command must be posted on a pull-request conversation")
    key,number,sha=parse_command(event.get("comment",{}).get("body",""),issue.get("number"))
    repo=TARGET_REPOS[key]
    pr_url=f"{API}/repos/{repo}/pulls/{number}"
    pr=request(token,"GET",pr_url)
    run_match=re.search(r'Workflow run: ([0-9]+)',pr.get('body',''))
    run_id=run_match.group(1) if run_match else ''
    generated=(bool(run_id) and pr.get('head',{}).get('ref')==f'agent/cloud-{run_id}'
        and pr.get('title','').startswith('Cloud agent [project]:')
        and 'Access mode: project.' in pr.get('body',''))
    manual=is_manual_agent_pr(pr)
    if (pr.get('state')!='open' or pr.get('draft') is True or pr.get('base',{}).get('ref')!='main'
        or pr.get('base',{}).get('repo',{}).get('full_name')!=repo
        or pr.get('head',{}).get('sha')!=sha
        or pr.get('head',{}).get('repo',{}).get('full_name')!=repo
        or pr.get('user',{}).get('login')!=OWNER or not (generated or manual)):
        raise RuntimeError('Target PR identity, owner authorization eligibility, or exact SHA did not match')
    files=request(token,'GET',f'{API}/repos/{repo}/pulls/{number}/files?per_page=100')
    if not files or len(files)>15: raise RuntimeError('Changed-file list is empty or exceeds the project limit')
    paths=[f.get('filename','') for f in files]
    if len(set(paths))!=len(paths) or not requires_owner_signoff(paths):
        raise RuntimeError('Target PR does not contain an eligible workflow change')
    bootstrap=is_bootstrap_pr(pr,paths)
    if bootstrap:
        if any(f.get('status') not in {'added','modified'} for f in files):
            raise RuntimeError('Bootstrap PR contains a deleted or renamed file')
    elif any(f.get('status') not in {'added','modified'} or not safe_target('project',f.get('filename','')) for f in files):
        raise RuntimeError('Target PR contains a protected, deleted, renamed, or out-of-scope file')
    if not get_runs(token,repo,sha,number): raise RuntimeError("All PR workflows must finish successfully before sign-off")
    latest=request(token,"GET",pr_url)
    if latest.get("head",{}).get("sha")!=sha or latest.get("state")!="open":
        raise RuntimeError("PR changed during owner sign-off validation")
    if not get_runs(token,repo,sha,number): raise RuntimeError("PR workflow state changed before merge")
    merged=request(token,"PUT",f"{API}/repos/{repo}/pulls/{number}/merge",{"sha":sha,"merge_method":"squash"})
    if merged.get("merged") is not True: raise RuntimeError("GitHub did not confirm the owner-authorized merge")
    request(token,"POST",f"{API}/repos/{repo}/issues/{number}/comments",{"body":f"Owner sign-off accepted for exact head SHA {sha}. GitHub confirmed merge commit {merged.get('sha')}."})
    print(f"Owner-authorized merge completed: {repo} PR #{number}, head {sha}, merge {merged.get('sha')}.")
if __name__=="__main__":
    try: main()
    except (OSError,ValueError,RuntimeError,KeyError) as exc:
        print(f"Owner sign-off rejected safely: {exc}",file=sys.stderr); raise SystemExit(1)
