"""Validate manual inputs or owner-only cloud-agent PR-comment commands."""
from __future__ import annotations
import json,os,re,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from access_policy import parse_targets as parse_targets_for_mode, safe_target as safe_target_for_mode
OWNER="jacksonader003-ship-it"
TASK=("Strengthen deterministic offline regression coverage for the selected coordination invariant. "
      "Preserve all existing assertions and fail-closed behavior.")
RUNNER_LABELS={"github":"ubuntu-latest","blacksmith":"blacksmith-2vcpu-ubuntu-2604"}

def resolve_runner_label(runner, blacksmith_enabled):
    if runner not in RUNNER_LABELS:
        raise ValueError("Runner must be github or blacksmith")
    if runner=="blacksmith" and str(blacksmith_enabled).strip().lower()!="true":
        raise ValueError("Blacksmith runner is not enabled for this workflow. Verify Blacksmith is enabled for the "
                         "OpenFooty-Data-Engine organization and installed on this repository, then set "
                         "BLACKSMITH_RUNNER_ENABLED: 'true' in cloud-ai-agent-pr-only.yml (owner sign-off required).")
    return RUNNER_LABELS[runner]

def parse_request_command(body):
    value=body.strip()
    m=re.fullmatch(r"/cloud-agent run (app|engine)(?: --runner (github|blacksmith))? ([A-Za-z0-9_./,-]+)",value)
    if m: return "test_only",m.group(1),m.group(3),TASK,(m.group(2) or "github")
    m=re.fullmatch(r"/cloud-agent project (app|engine)(?: --runner (github|blacksmith))? ([A-Za-z0-9_./,-]+) :: (.{1,1800})",value,re.DOTALL)
    if m: return "project",m.group(1),m.group(3),m.group(4),(m.group(2) or "github")
    raise ValueError("Invalid cloud-agent command syntax")

# Backward-compatible helpers used by the original control-plane tests.
def parse_owner_command(body):
    mode,repo,raw,task,runner=parse_request_command(body)
    if mode!="test_only": raise ValueError("Project commands use parse_request_command")
    return repo,raw

def parse_targets(raw,mode="test_only"):
    return parse_targets_for_mode(raw,mode)

def safe_target(path):
    return safe_target_for_mode("test_only",path)

def is_owner_comment(event):
    """Authorize the GitHub account that authored the PR comment."""
    return event.get("comment", {}).get("user", {}).get("login") == OWNER

def is_owner_dispatch(event):
    """Manual workflow dispatch is authorized by its event sender."""
    return event.get("sender", {}).get("login") == OWNER

def emit(values):
    with Path(os.environ["GITHUB_OUTPUT"]).open("a",encoding="utf-8") as f:
        for k,v in values.items():
            if "\n" in str(v) or "\r" in str(v): raise ValueError("Multiline workflow outputs are not permitted")
            f.write(f"{k}={v}\n")

def main():
    if os.environ.get("EVENT_NAME")=="workflow_dispatch":
        event=json.loads(Path(os.environ["EVENT_PATH"]).read_text(encoding="utf-8"))
        if not is_owner_dispatch(event): raise ValueError("Only repository owner may dispatch the cloud agent")
        if event.get("repository",{}).get("full_name")!="OpenFooty-Data-Engine/football-prediction-app": raise ValueError("Unexpected dispatch repository")
        mode=os.environ.get("DISPATCH_MODE","test_only").strip()
        task=os.environ.get("DISPATCH_TASK","").strip()
        repo=os.environ.get("DISPATCH_REPOSITORY","").strip()
        raw=os.environ.get("DISPATCH_FILES","")
        runner=os.environ.get("DISPATCH_RUNNER","github").strip()
        claim={}
    else:
        event=json.loads(Path(os.environ["EVENT_PATH"]).read_text(encoding="utf-8"))
        if event.get("repository",{}).get("full_name")!="OpenFooty-Data-Engine/football-prediction-app": raise ValueError("Unexpected repository")
        if not is_owner_comment(event): raise ValueError("Only repository owner may trigger agent")
        if not event.get("issue",{}).get("pull_request"): raise ValueError("Command must be posted on a PR")
        mode,repo,raw,task,runner=parse_request_command(event.get("comment",{}).get("body",""))
        comment_id,pr_number=event["comment"].get("id"),event["issue"].get("number")
        if not isinstance(comment_id,int) or not isinstance(pr_number,int): raise ValueError("Command comment is missing its id or PR number")
        claim={"comment_id":str(comment_id),"pr_number":str(pr_number)}
    if mode not in {"test_only","project"} or not task or len(task)>1800 or repo not in {"app","engine"}: raise ValueError("Invalid task/mode/repository")
    runner_label=resolve_runner_label(runner,os.environ.get("BLACKSMITH_RUNNER_ENABLED",""))
    targets=parse_targets(raw,mode)
    emit({"task":task,"target_repository":repo,"target_files":",".join(targets),
          "access_mode":mode,"runner":runner,"runner_label":runner_label,"has_command":"true",**claim})
    print(f"Validated owner-authorized {mode} request for {repo}: {len(targets)} file(s), runner={runner}.")
if __name__=="__main__":
    try: main()
    except (OSError,ValueError,KeyError,json.JSONDecodeError) as exc:
        print(f"Request rejected safely: {exc}",file=sys.stderr); raise SystemExit(2)
