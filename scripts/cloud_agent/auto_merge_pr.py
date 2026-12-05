"""Merge only exact cloud-agent PRs after validation and required owner sign-off."""
from __future__ import annotations
import json,os,re,sys,time,urllib.error,urllib.request
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from access_policy import parse_targets,safe_target,requires_owner_signoff
API="https://api.github.com"; OWNER="jacksonader003-ship-it"
REPOS={"app":"OpenFooty-Data-Engine/football-prediction-app","engine":"OpenFooty-Data-Engine/OpenFooty-Data-Engine"}
MAX_WAIT_SECONDS=1200; POLL_SECONDS=15
def request(token,method,url,body=None):
    data=None if body is None else json.dumps(body).encode()
    req=urllib.request.Request(url,data=data,method=method,headers={"Authorization":f"Bearer {token}","Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28","Content-Type":"application/json","User-Agent":"OpenFooty-Bounded-Agent"})
    try:
        with urllib.request.urlopen(req,timeout=45) as response:
            raw=response.read(); return json.loads(raw.decode()) if raw else {}
    except urllib.error.HTTPError as exc: raise RuntimeError(f"GitHub API operation failed with HTTP {exc.code}") from None
    except (urllib.error.URLError,TimeoutError,json.JSONDecodeError) as exc: raise RuntimeError(f"GitHub API operation failed ({type(exc).__name__})") from None
def safe_path(path,mode="test_only"): return safe_target(mode,path)
def get_runs(token,repo,sha,number):
    data=request(token,"GET",f"{API}/repos/{repo}/actions/runs?head_sha={sha}&per_page=100")
    if data.get("total_count",0)>100: raise RuntimeError("More than 100 workflow runs exist; refusing incomplete validation")
    return [r for r in data.get("workflow_runs",[]) if r.get("event")=="pull_request" and any(p.get("number")==number for p in r.get("pull_requests",[]))]
def runs_pass(runs):
    """Return False while checks are absent or pending; reject any completed failure."""
    if not runs:
        return False
    for run in runs:
        if run.get("status") == "completed" and run.get("conclusion") != "success":
            raise RuntimeError("A PR workflow failed or was cancelled; PR left open")
    return all(
        run.get("status") == "completed" and run.get("conclusion") == "success"
        for run in runs
    )


def wait_for_runs(
    token, repo, sha, number, *, get_runs_fn=None, monotonic_fn=None,
    sleep_fn=None, max_wait_seconds=MAX_WAIT_SECONDS, poll_seconds=POLL_SECONDS,
):
    """Wait boundedly for PR checks to appear and pass; never merge on timeout."""
    get_current_runs = get_runs_fn or (
        lambda: get_runs(token, repo, sha, number)
    )
    monotonic = monotonic_fn or time.monotonic
    sleep = sleep_fn or time.sleep
    deadline = monotonic() + max_wait_seconds
    saw_runs = False

    while True:
        runs = get_current_runs()
        if not isinstance(runs, list):
            raise RuntimeError(
                "No pull-request workflow runs appeared: GitHub returned a malformed run list"
            )
        saw_runs = saw_runs or bool(runs)
        if runs_pass(runs):
            return runs

        remaining = deadline - monotonic()
        if remaining <= 0:
            reason = (
                "no pull-request workflow runs appeared"
                if not saw_runs
                else "pull-request workflows did not complete successfully"
            )
            print(
                f"PENDING: {reason} within the {max_wait_seconds}s wait window; "
                "PR remains open and no merge was attempted.",
                flush=True,
            )
            return None

        print(
            f"Waiting for PR workflows ({len(runs)} discovered; "
            f"{int(remaining)}s remaining).",
            flush=True,
        )
        sleep(min(poll_seconds, remaining))
def validate_changed_files(files, targets, mode="test_only"):
    """Require a non-empty subset of approved paths; read-only context targets need not change."""
    if not isinstance(files, list) or not files:
        raise RuntimeError("PR has no changed files")
    approved = set(targets)
    names = [item.get("filename") if isinstance(item, dict) else None for item in files]
    if any(not isinstance(name, str) or not name for name in names):
        raise RuntimeError("PR contains a malformed changed-file entry")
    if len(names) != len(set(names)) or not set(names).issubset(approved):
        raise RuntimeError("PR contains duplicate or out-of-scope files")
    if any(
        item.get("status") not in {"added", "modified"}
        or not safe_path(item.get("filename", ""), mode)
        for item in files
    ):
        raise RuntimeError("PR contains deleted, renamed, protected or out-of-scope files")
    return set(names)

def main():
    token=os.environ.get("GH_AGENT_TOKEN","").strip(); key=os.environ.get("TARGET_REPOSITORY","").strip()
    repo=REPOS.get(key); run_id=os.environ.get("GITHUB_RUN_ID",""); number=os.environ.get("PR_NUMBER","")
    mode=os.environ.get("ACCESS_MODE","test_only").strip(); raw=os.environ.get("AGENT_TARGET_FILES","")
    if number=="0":
        print("No-op proposal: publisher found no effective file changes; merge stage skipped.")
        return
    if not token or not repo or not run_id.isdigit() or not number.isdigit(): raise SystemExit("Missing or invalid merge authorization metadata")
    if mode not in {"test_only","project"}: raise SystemExit("Unknown access mode")
    targets=parse_targets(raw,mode); url=f"{API}/repos/{repo}/pulls/{number}"; pr=request(token,"GET",url)
    if (pr.get("state")!="open" or pr.get("draft") is True or pr.get("base",{}).get("ref")!="main"
        or pr.get("base",{}).get("repo",{}).get("full_name")!=repo
        or pr.get("head",{}).get("ref")!=f"agent/cloud-{run_id}"
        or pr.get("head",{}).get("repo",{}).get("full_name")!=repo
        or pr.get("user",{}).get("login")!=OWNER or f"Workflow run: {run_id}" not in pr.get("body","")
        or not (pr.get("title","").startswith("Cloud agent proposal:") if mode=="test_only" else pr.get("title","").startswith("Cloud agent [project]:"))
        or f"Access mode: {mode}." not in pr.get("body","")):
        raise RuntimeError("PR identity or provenance mismatch")
    sha=pr.get("head",{}).get("sha","")
    if not re.fullmatch(r"[0-9a-f]{40}",sha): raise RuntimeError("Invalid PR head SHA")
    files=request(token,"GET",f"{API}/repos/{repo}/pulls/{number}/files?per_page=100")
    validate_changed_files(files, targets, mode)
    validated_runs = wait_for_runs(token, repo, sha, int(number))
    if validated_runs is None:
        print(
            f"::notice title=Cloud agent merge status::PENDING for PR #{number}; "
            "checks were not ready before the bounded wait expired."
        )
        return
    latest=request(token,"GET",url)
    files2=request(token,"GET",f"{API}/repos/{repo}/pulls/{number}/files?per_page=100")
    if latest.get("head",{}).get("sha")!=sha or latest.get("state")!="open": raise RuntimeError("PR changed during validation")
    validate_changed_files(files2, targets, mode)
    if not runs_pass(get_runs(token,repo,sha,int(number))): raise RuntimeError("PR workflow state changed")
    if requires_owner_signoff(targets):
        print(f"OWNER SIGN-OFF REQUIRED. Review PR #{number} and post this exact command:")
        print(f"/cloud-agent signoff merge {sha}" if key == "app" else f"/cloud-agent signoff merge engine {number} {sha}")
        return
    result=request(token,"PUT",f"{API}/repos/{repo}/pulls/{number}/merge",{"sha":sha,"merge_method":"squash"})
    if result.get("merged") is not True: raise RuntimeError("GitHub did not confirm merge")
    print(f"Automatically merged validated {mode} PR #{number} at {result.get('sha')}.")
if __name__=="__main__":
    try: main()
    except (OSError,ValueError,RuntimeError,KeyError) as exc:
        print(f"Automatic merge stopped safely: {exc}",file=sys.stderr); raise SystemExit(1)
