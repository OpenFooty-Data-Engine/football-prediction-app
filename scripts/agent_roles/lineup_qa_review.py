"""Read-only, exact-SHA Lineup QA Helper. Never edits, approves or merges."""
import base64, json, os, re, sys, time, urllib.error, urllib.request
from pathlib import Path

API="https://api.github.com"
REPO="OpenFooty-Data-Engine/football-prediction-app"
MODELS=("@cf/zai-org/glm-4.7-flash","@cf/google/gemma-4-26b-a4b-it")
GATES=("stage1_early_forecast","stage1_immutability","stage2_confirmed_xi",
"fixture_team_player_identity","source_provenance_freshness","missingness_weight_integrity",
"leakage_and_evaluation","offline_test_evidence","scope_and_security")
MARKER="<!-- lineup-qa-report:"
IGNORE={".github/workflows/agent-lineup-qa.yml","scripts/agent_roles/lineup_qa_review.py",
"tests/test_lineup_qa_review.py","LINEUP_QA_REVIEW_CHECKLIST.md","docs/LINEUP_QA_AGENT_SETUP.md"}

class ReviewError(RuntimeError): pass
class QuotaError(ReviewError): pass
class TemporaryError(ReviewError): pass

def api(method,path,body=None):
    token=os.environ.get("GITHUB_TOKEN","").strip()
    if not token: raise ReviewError("GitHub report token is unavailable")
    data=None if body is None else json.dumps(body).encode()
    req=urllib.request.Request(API+path,data=data,method=method,headers={
        "Authorization":"Bearer "+token,"Accept":"application/vnd.github+json",
        "X-GitHub-Api-Version":"2022-11-28","Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(req,timeout=30) as r:
            raw=r.read(); return json.loads(raw.decode()) if raw else {}
    except urllib.error.HTTPError as e:
        raise ReviewError("GitHub API HTTP "+str(e.code)+" for "+path) from None
    except (urllib.error.URLError,TimeoutError,json.JSONDecodeError) as e:
        raise ReviewError("GitHub API error: "+type(e).__name__) from None

def pages(path):
    out=[]
    for page in range(1,11):
        data=api("GET",path+("&" if "?" in path else "?")+f"per_page=100&page={page}")
        if not isinstance(data,list): raise ReviewError("Malformed GitHub list")
        out.extend(data)
        if len(data)<100: return out
    raise ReviewError("GitHub pagination limit exceeded")

def resolve_pr(sha):
    if not re.fullmatch(r"[0-9a-f]{40}",sha): raise ReviewError("Invalid tested SHA")
    prs=api("GET",f"/repos/{REPO}/commits/{sha}/pulls?per_page=100")
    if not isinstance(prs,list): raise ReviewError("Malformed commit-to-PR association")
    same_repo=[p for p in prs
      if ((p.get("base") or {}).get("repo") or {}).get("full_name")==REPO
      and ((p.get("head") or {}).get("repo") or {}).get("full_name")==REPO]
    matches=[p for p in same_repo if (p.get("head") or {}).get("sha")==sha]
    if len(matches)>1: raise ReviewError("Ambiguous exact-SHA PR association")
    if not matches:
        closed=[p for p in same_repo if p.get("state")=="closed"]
        if len(closed)==1 and len(same_repo)==1: return None
        raise ReviewError("No exact-SHA PR association")
    return matches[0] if matches[0].get("state")=="open" else None

def content_at(path,sha):
    from urllib.parse import quote
    item=api("GET",f"/repos/{REPO}/contents/{quote(path)}?ref={sha}")
    if not isinstance(item,dict) or item.get("encoding")!="base64": raise ReviewError("Missing tested workflow: "+path)
    try: return base64.b64decode(item["content"]).decode()
    except Exception: raise ReviewError("Invalid UTF-8 workflow: "+path) from None

def commands_from_workflow(text):
    found=[]
    for m in re.finditer(r"(?m)^\s*run:\s*(.+)$",text):
        value=m.group(1).strip()
        if value not in {"|",">","|-",">-"}: found.append(value)
    for value in ("python -m compileall -q .","python -m pytest -q","python -m unittest discover -v","python deployment_smoke_check.py"):
        if value in text and value not in found: found.append(value)
    return found

def lineup_relevant(files):
    terms=("lineup","starting xi","confirmed xi","starting eleven","projected xi","stage 1","stage 2")
    return any(f.get("filename") not in IGNORE and any(t in (f.get("patch") or "").lower() for t in terms) for f in files)

def model_text(envelope):
    result=envelope.get("result") or envelope
    if not isinstance(result,dict): return ""
    choices=result.get("choices") or envelope.get("choices") or []
    candidates=[result.get("response"),result.get("output_text")]
    candidates += [(c.get("message") or {}).get("content") or c.get("text") for c in choices if isinstance(c,dict)]
    return next((v.strip() for v in candidates if isinstance(v,str) and v.strip()),"")

def request_model(account,token,model,payload):
    url=f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{model}"
    req=urllib.request.Request(url,data=json.dumps(payload).encode(),headers={
        "Authorization":"Bearer "+token,"Content-Type":"application/json"},method="POST")
    try:
        with urllib.request.urlopen(req,timeout=150) as r: result=json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try: result=json.loads(e.read().decode("utf-8","replace"))
        except json.JSONDecodeError: result={}
        errors=result.get("errors",[]) if isinstance(result,dict) else []
        codes={x.get("code") for x in errors if isinstance(x,dict)}
        messages=" ".join(x.get("message","") for x in errors if isinstance(x,dict)).lower()
        if 3036 in codes or "daily free allocation" in messages or ("used up" in messages and "neurons" in messages):
            raise QuotaError("CLOUDFLARE_ACCOUNT_QUOTA_EXHAUSTED")
        if e.code in {408,429,500,502,503,504} or 3040 in codes or "temporarily at capacity" in messages:
            raise TemporaryError("Cloudflare temporary inference failure")
        raise ReviewError("Cloudflare inference HTTP "+str(e.code)) from None
    except (urllib.error.URLError,TimeoutError,json.JSONDecodeError) as e:
        raise TemporaryError("Cloudflare inference error: "+type(e).__name__) from None
    if not isinstance(result,dict) or result.get("success") is not True:
        errors=result.get("errors",[]) if isinstance(result,dict) else []
        codes={x.get("code") for x in errors if isinstance(x,dict)}
        messages=" ".join(x.get("message","") for x in errors if isinstance(x,dict)).lower()
        if 3036 in codes or "daily free allocation" in messages: raise QuotaError("CLOUDFLARE_ACCOUNT_QUOTA_EXHAUSTED")
        raise TemporaryError("Cloudflare returned unsuccessful inference")
    return result


def publish(number,sha,body):
    comments=pages(f"/repos/{REPO}/issues/{number}/comments")
    marker=MARKER+sha+" -->"
    found=[item for item in comments if marker in (item.get("body") or "")]
    if len(found)>1:
        raise ReviewError("Duplicate exact-SHA QA reports")
    if found:
        api("PATCH",f"/repos/{REPO}/issues/comments/{found[0]['id']}",{"body":body})
    else:
        api("POST",f"/repos/{REPO}/issues/{number}/comments",{"body":body})
