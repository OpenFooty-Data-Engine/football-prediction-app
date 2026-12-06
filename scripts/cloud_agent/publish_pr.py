"""Publish exact validated agent changes as a pull request, safely and idempotently."""
import base64,json,os,re,sys,urllib.error,urllib.parse,urllib.request
from pathlib import Path
APP_ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(APP_ROOT))
sys.path.insert(0,str(Path(__file__).resolve().parent))
from scripts.task_dedup.publisher_registry import (DeduplicationStatus, PublisherRegistryError, resolve_task_pr, set_task_key_marker)
from scripts.task_dedup.task_identity import build_task_identity
from access_policy import MAX_FILE_CHARS,MAX_TARGETS,MAX_TOTAL_CHARS,REPO_NAMES,parse_targets,requires_owner_signoff
API="https://api.github.com"

def request(token,method,url,body=None):
    data=None if body is None else json.dumps(body).encode()
    req=urllib.request.Request(url,data=data,method=method,headers={"Authorization":f"Bearer {token}","Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28","Content-Type":"application/json","User-Agent":"OpenFooty-Cloud-Agent"})
    try:
        with urllib.request.urlopen(req,timeout=45) as response:
            raw=response.read()
            return json.loads(raw.decode()) if raw else {}
    except urllib.error.HTTPError as exc:
        raw=exc.read()
        try:
            detail=json.loads(raw.decode()).get("message","")
        except (ValueError,UnicodeDecodeError):
            detail=""
        if exc.code==404:
            return None
        suffix=f": {detail[:300]}" if detail else ""
        raise RuntimeError(f"GitHub API operation failed with HTTP {exc.code}{suffix}") from None
    except (urllib.error.URLError,TimeoutError,json.JSONDecodeError) as exc:
        raise RuntimeError(f"GitHub API operation failed ({type(exc).__name__})") from None

def read_content(token,repo,path,ref):
    query=urllib.parse.urlencode({"ref":ref})
    item=request(token,"GET",f"{API}/repos/{repo}/contents/{urllib.parse.quote(path,safe='/')}?{query}")
    if item is None:
        return None,None
    if item.get("type")!="file" or item.get("encoding")!="base64" or not isinstance(item.get("content"),str):
        raise RuntimeError(f"GitHub did not return a regular base64 file for {path}")
    try:
        return base64.b64decode(item["content"],validate=False),item.get("sha")
    except (ValueError,TypeError):
        raise RuntimeError(f"Could not decode current contents for {path}") from None

MAX_OPEN_PR_SCAN_PAGES=20

def fetch_all_open_prs(token,repo,base):
    """Return a complete bounded scan of open PRs targeting base."""
    collected=[]
    for page in range(1,MAX_OPEN_PR_SCAN_PAGES+1):
        url=(f"{API}/repos/{repo}/pulls?state=open&base="
             f"{urllib.parse.quote(base,safe='')}&sort=created&direction=asc&per_page=100&page={page}")
        result=request(token,"GET",url)
        if not isinstance(result,list):
            raise RuntimeError("GitHub returned an invalid open-PR page; refusing task lookup")
        collected.extend(result)
        if len(result)<100:
            return collected
    raise RuntimeError(f"Open-PR scan exceeded {MAX_OPEN_PR_SCAN_PAGES} pages; refusing incomplete lookup")

def update_pr_body(token,repo,number,old_body,new_body):
    if old_body==new_body:
        return
    result=request(token,"PATCH",f"{API}/repos/{repo}/pulls/{number}",{"body":new_body})
    if not isinstance(result,dict) or result.get("number")!=number or result.get("body")!=new_body:
        raise RuntimeError("GitHub did not confirm preservation of the existing PR body")

def task_branch_name(task_key):
    if not re.fullmatch(r"[0-9a-f]{64}",task_key):
        raise ValueError("Invalid canonical task key")
    return "agent/task-"+task_key[:24]

def build_publisher_task_identity(repo,base,mode,task,targets):
    if mode not in {"test_only","project"}:
        raise ValueError("Invalid publisher access mode")
    if not isinstance(task,str) or not task.strip():
        raise ValueError("Original owner task must be non-blank")
    return build_task_identity(repo,base,f"[access_mode={mode}]::{task}",targets)

def write_output(number):
    output=os.environ.get("GITHUB_OUTPUT","")
    if not output:
        raise SystemExit("GitHub output file is unavailable")
    with open(output,"a",encoding="utf-8") as stream:
        stream.write(f"pr_number={number}\n")

def main():
    token=os.environ.get("GH_AGENT_TOKEN","").strip()
    key=os.environ.get("TARGET_REPOSITORY","")
    mode=os.environ.get("ACCESS_MODE","test_only")
    expected=REPO_NAMES.get(key)
    full="OpenFooty-Data-Engine/"+expected if expected else ""
    targets=parse_targets(os.environ.get("AGENT_TARGET_FILES",""),mode)
    patch=json.loads(Path("agent-patch.json").read_text(encoding="utf-8"))
    changes=patch.get("changes")
    if not token or not full or patch.get("target_repository")!=expected or patch.get("access_mode")!=mode:
        raise SystemExit("Invalid publisher configuration or patch metadata")
    if not isinstance(changes,list) or len(changes)!=len(targets):
        raise SystemExit("Patch target count mismatch")
    seen=set()
    total=0
    for item in changes:
        if (not isinstance(item,dict) or set(item)!={"repo","path","content"}
            or item["repo"]!=expected or item["path"] not in targets or item["path"] in seen
            or not isinstance(item["content"],str) or len(item["content"])>MAX_FILE_CHARS):
            raise SystemExit("Unapproved or oversized patch entry")
        seen.add(item["path"])
        total+=len(item["content"])
    if seen!=set(targets) or total>MAX_TOTAL_CHARS:
        raise SystemExit("Patch set/size mismatch")

    run_id=os.environ.get("GITHUB_RUN_ID","")
    if not run_id.isdigit():
        raise SystemExit("Invalid workflow run ID")

    task=os.environ.get("AGENT_TASK","")
    if not task.strip():
        raise SystemExit("Original owner task is missing; refusing task-level PR deduplication")
    identity=build_publisher_task_identity(full,"main",mode,task,targets)
    from scripts.task_dedup.task_identity import compute_task_sha256
    task_key=compute_task_sha256(identity)

    # Compare proposed bytes with main before creating any Git ref. Identical
    # proposals are a safe no-op, not an empty-PR/API-422 failure.
    changed=[]
    for item in changes:
        current,_=read_content(token,full,item["path"],"main")
        proposed=item["content"].encode("utf-8")
        if current!=proposed:
            changed.append(item)
    if not changed:
        write_output(0)
        print("No effective changes: every proposed file is identical to main. No branch or PR was created.")
        return

    base=request(token,"GET",f"{API}/repos/{full}/git/ref/heads/main")
    base_sha=base.get("object",{}).get("sha","") if base else ""
    if not re.fullmatch(r"[0-9a-f]{40}",base_sha):
        raise SystemExit("Could not resolve main")
    # Resolve task-level reuse from a complete repository/base-scoped scan
    # BEFORE creating or updating any Git ref. Any ambiguous evidence aborts.
    open_prs=fetch_all_open_prs(token,full,"main")
    try:
        decision=resolve_task_pr(identity,open_prs,scan_complete=True,
                                 expected_repo=full,expected_base="main")
    except PublisherRegistryError as exc:
        raise RuntimeError(f"Task-level PR lookup failed closed: {exc}") from None

    matching_pr=decision.matched_pr if decision.status==DeduplicationStatus.MATCH else None
    if matching_pr:
        head=matching_pr.get("head")
        if not isinstance(head,dict) or not isinstance(head.get("ref"),str) or not head["ref"]:
            raise RuntimeError("Matching PR has no valid head branch; refusing reuse")
        head_repo=head.get("repo")
        if not isinstance(head_repo,dict) or not isinstance(head_repo.get("full_name"),str) or head_repo["full_name"].casefold()!=full.casefold():
            raise RuntimeError("Matching PR head belongs to another repository; refusing reuse")
        branch=head["ref"]
        if branch!=task_branch_name(task_key):
            raise RuntimeError("Matching task marker is attached to an unexpected branch; refusing reuse")
        pr_number=matching_pr["number"]
        original_pr_body=matching_pr.get("body") or ""
    else:
        # A deterministic task-key branch is the concurrency backstop: two
        # separate workflow runs cannot create separate branches for one task.
        branch=task_branch_name(task_key)
        same_branch=[p for p in open_prs if isinstance(p,dict) and isinstance(p.get("head"),dict)
                     and p["head"].get("ref")==branch]
        if same_branch:
            raise RuntimeError("An open PR already uses this task branch but has no matching task marker")
        pr_number=None
        original_pr_body=""

    # Only reuse a matching PR branch or this run's new branch. Validate its
    # complete diff against current main before writing any proposed content.
    existing_ref=request(token,"GET",f"{API}/repos/{full}/git/ref/heads/{branch}")
    if existing_ref is None:
        if matching_pr:
            raise RuntimeError("Matching open PR branch is missing; refusing to recreate it")
        request(token,"POST",f"{API}/repos/{full}/git/refs",{"ref":f"refs/heads/{branch}","sha":base_sha})
    else:
        comparison=request(token,"GET",f"{API}/repos/{full}/compare/{base_sha}...{branch}")
        if not comparison or comparison.get("status") not in {"ahead","identical"}:
            raise RuntimeError("Existing task branch is not safely based on current main; refusing to overwrite it")
        existing_files=comparison.get("files",[])
        if not isinstance(existing_files,list) or len(existing_files)>MAX_TARGETS or any(
            not isinstance(item,dict) or item.get("filename") not in targets for item in existing_files
        ):
            raise RuntimeError("Existing task branch contains changes outside the approved target set")

    branch_updated=False
    for item in changed:
        path=item["path"]
        branch_bytes,branch_sha=read_content(token,full,path,branch)
        proposed=item["content"].encode("utf-8")
        if branch_bytes==proposed:
            continue
        body={"message":f"Cloud agent ({mode}): update {path}","content":base64.b64encode(proposed).decode(),"branch":branch}
        if branch_sha:
            body["sha"]=branch_sha
        request(token,"PUT",f"{API}/repos/{full}/contents/{urllib.parse.quote(path,safe='/')}",body)
        verified_bytes,_=read_content(token,full,path,branch)
        if verified_bytes!=proposed:
            raise RuntimeError(f"GitHub did not confirm the proposed bytes on task branch for {path}")
        branch_updated=True

    summary=re.sub(r"\\s+"," ",patch.get("summary","engineering change")).strip()
    title=("Cloud agent proposal: "+summary[:55] if mode=="test_only" else "Cloud agent [project]: "+summary[:50])
    if requires_owner_signoff(targets):
        merge_note="- Workflow/security-control changes require your explicit SHA-bound sign-off before merge."
    elif mode=="test_only":
        merge_note="- Automatic merge is eligible only under the test-only validation gate."
    else:
        merge_note="- Validated project PRs may auto-merge after all required PR workflows pass."
    body=("## Cloud-agent proposal\n\n"+patch.get("summary","Engineering change.")[:2000]+"\n\n### Access and safety\n"
      +f"- Access mode: {mode}.\n- Only explicitly named target files were eligible.\n"
      +"- Model process received no GitHub token; no arbitrary shell is available.\n"
      +"- Agent control-plane workflows and security scripts remain protected.\n"
      +"- No collection, fixture discovery, prediction, training, or live database mutation was run.\n"
      +merge_note+"\n\n### Changed files\n"+"\n".join("- "+p for p in targets)
      +"\n\n### Validation\nThe fixed offline test profile passed before publication.\n"
      +f"\nWorkflow run: {run_id}\n")

    body=set_task_key_marker(body,task_key)
    if matching_pr:
        preserved_body=set_task_key_marker(original_pr_body,task_key)
        update_pr_body(token,full,pr_number,original_pr_body,preserved_body)
        pr=request(token,"GET",f"{API}/repos/{full}/pulls/{pr_number}")
        if not isinstance(pr,dict) or pr.get("number")!=pr_number:
            raise RuntimeError("Could not refresh matching PR metadata after task-branch update")
        if pr.get("body")!=preserved_body:
            raise RuntimeError("Existing PR body did not retain the canonical task marker")
    else:
        pr=request(token,"POST",f"{API}/repos/{full}/pulls",{"title":title,"head":branch,"base":"main","body":body,"draft":False,"maintainer_can_modify":False})
    if not pr or not pr.get("html_url") or not pr.get("number"):
        raise SystemExit("GitHub did not confirm PR creation")
    write_output(pr["number"])

    if requires_owner_signoff(targets) and (not matching_pr or branch_updated):
        sha=pr.get("head",{}).get("sha","")
        if not re.fullmatch(r"[0-9a-f]{40}",sha):
            raise SystemExit("PR head SHA unavailable for owner sign-off request")
        command=("/cloud-agent signoff merge "+sha if key=="app" else "/cloud-agent signoff merge engine "+str(pr["number"])+" "+sha)
        location=("Post this exact command on this PR after reviewing its diff and confirming all checks."
                  if key=="app" else "Post this exact command on any PR conversation in the public football-prediction-app repository after reviewing this engine PR and confirming all checks.")
        comment="Owner sign-off required before merge. "+location+"\n\n    "+command+"\n\nThis approval is bound to head SHA "+sha+"; any new commit invalidates it."
        request(token,"POST",API+"/repos/"+full+"/issues/"+str(pr["number"])+"/comments",{"body":comment})
    print("Pull request created or safely reused:",pr["html_url"])

if __name__=="__main__":
    try:
        main()
    except (OSError,ValueError,RuntimeError) as exc:
        print(f"Publication failed safely: {exc}",file=sys.stderr)
        raise SystemExit(1)
