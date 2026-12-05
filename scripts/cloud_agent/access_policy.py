"""Shared fail-closed path policy for the cloud coding agent."""
from __future__ import annotations
import re
MAX_TARGETS=15
MAX_FILE_CHARS=50000
MAX_TOTAL_CHARS=200000
REPO_NAMES={"app":"football-prediction-app","engine":"OpenFooty-Data-Engine"}
EXTENSIONS={".py",".md",".json",".toml",".yaml",".yml",".ini",".cfg",".txt",".sql"}
PROTECTED_WORKFLOWS={".github/workflows/cloud-ai-agent-pr-only.yml",".github/workflows/cloud-agent-owner-signoff.yml"}
def is_workflow_target(path):
    return path.startswith(".github/workflows/") and path.lower().endswith((".yml",".yaml"))
OWNER_SIGNOFF_PATHS={"scripts/cloud_agent/patch_agent.py","scripts/cloud_agent/access_policy.py","scripts/cloud_agent/role_contract.py","scripts/cloud_agent/auto_merge_pr.py","scripts/cloud_agent/poll_owner_commands.py","scripts/agent_roles/pr_review.py","scripts/agent_roles/merge_eligible_pr.py","scripts/retry_quota_detection.py","scripts/fetch_agent_retry_context.py","scripts/retry_run_logs.py"}
def requires_owner_signoff(paths):
    return any(
        is_workflow_target(path)
        or path in OWNER_SIGNOFF_PATHS
        or path.startswith("docs/verification/")
        for path in paths
    )
def safe_relative(path):
    if not isinstance(path,str) or not path or len(path)>240 or path.startswith(("/","\\")) or "\\" in path:
        return False
    parts=[p.lower() for p in path.split("/")]
    if any(p in {"",".",".."} for p in parts): return False
    if ".github" in parts:
        if len(parts)!=3 or parts[1]!="workflows" or not is_workflow_target(path): return False
        if path.lower() in PROTECTED_WORKFLOWS or parts[-1].startswith(("cloud-ai-agent-","cloud-agent-owner-signoff")): return False
    elif any(p in {".git",".circleci",".venv","venv","node_modules","migrations","migration","data","datasets","reports","diagnostics","artifacts","secrets","credentials"} for p in parts):
        return False
    if path.lower().startswith("scripts/cloud_agent/") and path.lower() not in {"scripts/cloud_agent/patch_agent.py","scripts/cloud_agent/role_contract.py","scripts/cloud_agent/auto_merge_pr.py"}: return False
    name=parts[-1]
    if any(x in name for x in (".env","secret","credential","token","private_key","id_rsa")): return False
    if name.startswith("requirements") and name.endswith(".txt"): return False
    if name in {"pyproject.toml","setup.py","setup.cfg","poetry.lock","uv.lock","pipfile","pipfile.lock","environment.yml","environment.yaml","package.json","package-lock.json","pnpm-lock.yaml","yarn.lock","cargo.toml","gemfile","gemfile.lock","go.mod","go.sum"}: return False
    if name.endswith((".pem",".key",".p12",".pfx",".sqlite",".db",".parquet",".csv")): return False
    suffix="."+name.rsplit(".",1)[-1] if "." in name else ""
    return suffix in EXTENSIONS
def safe_target(mode,path):
    if mode=="project": return safe_relative(path)
    if mode!="test_only": return False
    low=path.lower()
    denied=(".github/","scripts/cloud_agent/","tvd.py","engine.py","app.py","requirements","pyproject.toml","setup.py","lock","secret","credential","migration","database","provider","adapter","collector","collection","prediction","model","scoring","ledger","workflow","config/","data/","diagnostics/","reports/")
    return safe_relative(path) and not any(x in low for x in denied) and path.endswith(".py") and (path.startswith("tests/") or re.fullmatch(r"test_[A-Za-z0-9_]+\\.py",path) is not None)
def parse_targets(raw,mode):
    targets=[p.strip() for p in re.split(r"[,\\n]+",raw) if p.strip()]
    limit=5 if mode=="test_only" else MAX_TARGETS
    if not targets or len(targets)>limit: raise ValueError("Target count exceeds access-mode limit")
    if len(set(targets))!=len(targets) or not all(safe_target(mode,p) for p in targets):
        raise ValueError("One or more target paths are outside the selected access policy")
    return targets
