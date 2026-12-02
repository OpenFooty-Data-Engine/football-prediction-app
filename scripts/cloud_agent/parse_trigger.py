"""Validate manual inputs or owner-only cloud-agent PR-comment commands."""
from __future__ import annotations
import json,os,re,sys
from pathlib import Path
from access_policy import parse_targets
OWNER="jacksonader003-ship-it"
TASK=("Strengthen deterministic offline regression coverage for the selected coordination invariant. "
      "Preserve all existing assertions and fail-closed behavior.")
def parse_owner_command(body):
    value=body.strip()
    m=re.fullmatch(r"/cloud-agent run (app|engine) ([A-Za-z0-9_./,-]+)",value)
    if m: return "test_only",m.group(1),m.group(2),TASK
    m=re.fullmatch(r"/cloud-agent project (app|engine) ([A-Za-z0-9_./,-]+) :: (.{1,1800})",value,re.DOTALL)
    if m: return "project",m.group(1),m.group(2),m.group(3)
    raise ValueError("Invalid cloud-agent command syntax")
def emit(values):
    with Path(os.environ["GITHUB_OUTPUT"]).open("a",encoding="utf-8") as f:
        for k,v in values.items():
            if "\n" in v or "\r" in v: raise ValueError("Multiline workflow outputs are not permitted")
            f.write(f"{k}={v}\n")
def main():
    if os.environ.get("EVENT_NAME")=="workflow_dispatch":
        event=json.loads(Path(os.environ["EVENT_PATH"]).read_text(encoding="utf-8"))
        if event.get("sender",{}).get("login")!=OWNER: raise ValueError("Only repository owner may dispatch the cloud agent")
        if event.get("repository",{}).get("full_name")!="OpenFooty-Data-Engine/football-prediction-app": raise ValueError("Unexpected dispatch repository")
        mode=os.environ.get("DISPATCH_MODE","test_only").strip()
        task=os.environ.get("DISPATCH_TASK","").strip()
        repo=os.environ.get("DISPATCH_REPOSITORY","").strip()
        raw=os.environ.get("DISPATCH_FILES","")
    else:
        event=json.loads(Path(os.environ["EVENT_PATH"]).read_text(encoding="utf-8"))
        if event.get("repository",{}).get("full_name")!="OpenFooty-Data-Engine/football-prediction-app": raise ValueError("Unexpected repository")
        if event.get("sender",{}).get("login")!=OWNER: raise ValueError("Only repository owner may trigger agent")
        if not event.get("issue",{}).get("pull_request"): raise ValueError("Command must be posted on a PR")
        mode,repo,raw,task=parse_owner_command(event.get("comment",{}).get("body",""))
    if mode not in {"test_only","project"} or not task or len(task)>1800 or repo not in {"app","engine"}: raise ValueError("Invalid task/mode/repository")
    targets=parse_targets(raw,mode)
    emit({"task":task,"target_repository":repo,"target_files":",".join(targets),"access_mode":mode})
    print(f"Validated owner-authorized {mode} request for {repo}: {len(targets)} file(s).")
if __name__=="__main__":
    try: main()
    except (OSError,ValueError,KeyError,json.JSONDecodeError) as exc:
        print(f"Request rejected safely: {exc}",file=sys.stderr); raise SystemExit(2)
