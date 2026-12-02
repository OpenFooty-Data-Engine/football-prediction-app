"""Apply only exact targets approved by the selected access policy."""
import json,os,sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from access_policy import MAX_FILE_CHARS,MAX_TOTAL_CHARS,REPO_NAMES,parse_targets
def main():
    workspace=Path(os.environ["GITHUB_WORKSPACE"]).resolve()
    repo_key=os.environ["TARGET_REPOSITORY"]; mode=os.environ.get("ACCESS_MODE","test_only")
    repo_dir=REPO_NAMES.get(repo_key)
    if not repo_dir: raise SystemExit("Unknown target repository")
    targets=parse_targets(os.environ["AGENT_TARGET_FILES"],mode)
    payload=json.loads(Path("agent-patch.json").read_text(encoding="utf-8"))
    if payload.get("schema_version")!=1 or payload.get("target_repository")!=repo_dir or payload.get("access_mode")!=mode: raise SystemExit("Patch metadata mismatch")
    changes=payload.get("changes")
    if not isinstance(changes,list) or len(changes)!=len(targets): raise SystemExit("Patch target count mismatch")
    seen=set(); total=0; root=(workspace/repo_dir).resolve()
    for item in changes:
        if not isinstance(item,dict) or set(item)!={"repo","path","content"}: raise SystemExit("Malformed patch")
        path,content=item["path"],item["content"]
        if item["repo"]!=repo_dir or path not in targets or path in seen: raise SystemExit("Unapproved patch path")
        if not isinstance(content,str) or len(content)>MAX_FILE_CHARS: raise SystemExit("Invalid/oversized content")
        seen.add(path); total+=len(content); dest=(root/path).resolve()
        if root not in dest.parents: raise SystemExit("Path escaped target repository")
        dest.parent.mkdir(parents=True,exist_ok=True); dest.write_text(content,encoding="utf-8")
    if seen!=set(targets) or total>MAX_TOTAL_CHARS: raise SystemExit("Patch set/size mismatch")
    print(f"Applied {len(changes)} isolated {mode} patch(es).")
if __name__=="__main__": main()
