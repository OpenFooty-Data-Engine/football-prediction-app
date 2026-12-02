"""Publish exact validated agent changes as a PR; project mode is never auto-merged."""
import base64,json,os,re,sys,urllib.error,urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from access_policy import MAX_FILE_CHARS,MAX_TOTAL_CHARS,REPO_NAMES,parse_targets
API="https://api.github.com"
def request(token,method,url,body=None):
    data=None if body is None else json.dumps(body).encode()
    req=urllib.request.Request(url,data=data,method=method,headers={"Authorization":f"Bearer {token}","Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28","Content-Type":"application/json","User-Agent":"OpenFooty-Cloud-Agent"})
    try:
        with urllib.request.urlopen(req,timeout=45) as response:
            raw=response.read(); return json.loads(raw.decode()) if raw else {}
    except urllib.error.HTTPError as exc:
        if exc.code==404: return None
        raise RuntimeError(f"GitHub API operation failed with HTTP {exc.code}") from None
    except (urllib.error.URLError,TimeoutError,json.JSONDecodeError) as exc:
        raise RuntimeError(f"GitHub API operation failed ({type(exc).__name__})") from None
def main():
    token=os.environ.get("GH_AGENT_TOKEN","").strip(); repo_key=os.environ.get("TARGET_REPOSITORY","")
    mode=os.environ.get("ACCESS_MODE","test_only")
    expected=REPO_NAMES.get(repo_key); full_repo=("OpenFooty-Data-Engine/"+expected) if expected else ""
    targets=parse_targets(os.environ.get("AGENT_TARGET_FILES",""),mode)
    patch=json.loads(Path("agent-patch.json").read_text(encoding="utf-8")); changes=patch.get("changes")
    if not token or not full_repo or patch.get("target_repository")!=expected or patch.get("access_mode")!=mode:
        raise SystemExit("Publishing configuration or patch metadata invalid")
    if not isinstance(changes,list) or len(changes)!=len(targets): raise SystemExit("Patch target list mismatch")
    seen=set(); total=0
    for item in changes:
        if not isinstance(item,dict) or set(item)!={"repo","path","content"} or item["repo"]!=expected or item["path"] not in targets or item["path"] in seen or not isinstance(item["content"],str) or len(item["content"])>MAX_FILE_CHARS:
            raise SystemExit("Unapproved or oversized patch entry")
        seen.add(item["path"]); total+=len(item["content"])
    if seen!=set(targets) or total>MAX_TOTAL_CHARS: raise SystemExit("Patch target/size mismatch")
    run_id=os.environ.get("GITHUB_RUN_ID","")
    if not run_id.isdigit(): raise SystemExit("Invalid workflow run ID")
    base=request(token,"GET",f"{API}/repos/{full_repo}/git/ref/heads/main")
    if not base or not base.get("object",{}).get("sha"): raise SystemExit("Could not resolve main")
    branch=f"agent/cloud-{run_id}"
    request(token,"POST",f"{API}/repos/{full_repo}/git/refs",{"ref":f"refs/heads/{branch}","sha":base["object"]["sha"]})
    for item in changes:
        path=item["path"]; current=request(token,"GET",f"{API}/repos/{full_repo}/contents/{path}?ref=main")
        body={"message":f"Cloud agent ({mode}): update {path}","content":base64.b64encode(item["content"].encode()).decode(),"branch":branch}
        if current and current.get("sha"): body["sha"]=current["sha"]
        request(token,"PUT",f"{API}/repos/{full_repo}/contents/{path}",body)
    summary_title=re.sub(r"\s+"," ",patch.get("summary","engineering change")).strip()
    title=("Cloud agent proposal: "+summary_title[:55] if mode=="test_only"
           else "Cloud agent [project]: "+summary_title[:50])
    merge_note=("- Automatic merge is eligible only under the unchanged test-only gate." if mode=="test_only"
                else "- Project-mode PR: human review and explicit merge required; automatic merge is disabled.")
    body=("## Cloud-agent proposal\n\n"+patch.get("summary","Engineering change.")[:2000]+"\n\n### Access and safety\n"
        +f"- Access mode: {mode}.\n- Only explicitly named target files were eligible.\n"
        +"- Model process received no GitHub token; no arbitrary shell or workflow-edit access.\n"
        +"- No collection, fixture discovery, prediction, training, or live database mutation was run.\n"
        +merge_note+"\n\n### Changed files\n"+"\n".join(f"- {p}" for p in targets)
        +"\n\n### Validation\nThe fixed offline test profile passed before publication.\n"
        +f"\nWorkflow run: {run_id}\n")
    pr=request(token,"POST",f"{API}/repos/{full_repo}/pulls",{"title":title,"head":branch,"base":"main","body":body,"draft":False,"maintainer_can_modify":False})
    if not pr or not pr.get("html_url") or not pr.get("number"): raise SystemExit("GitHub did not confirm PR creation")
    with open(os.environ["GITHUB_OUTPUT"],"a",encoding="utf-8") as stream: stream.write(f"pr_number={pr['number']}\n")
    print("Pull request created:",pr["html_url"])
if __name__=="__main__":
    try: main()
    except (OSError,ValueError,RuntimeError) as exc:
        print(f"Publication failed safely: {exc}",file=sys.stderr); raise SystemExit(1)
