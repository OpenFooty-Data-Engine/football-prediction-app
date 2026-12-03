import json, os, re, sys, time, urllib.error, urllib.request
from pathlib import Path
API='https://api.github.com'
REPO='OpenFooty-Data-Engine/football-prediction-app'
OWNER='jacksonader003-ship-it'
PROTECTED={'.github/workflows/cloud-ai-agent-pr-only.yml','.github/workflows/cloud-agent-owner-signoff.yml','scripts/cloud_agent/access_policy.py','scripts/cloud_agent/signoff_merge.py'}
SENSITIVE={'data','datasets','migrations','migration','diagnostics','provider','providers','collection','collector','database','db','prediction','predictions','scoring','model','ledger'}
SECRETS=[re.compile(r'\bgh[pousr]_[A-Za-z0-9]{20,}\b'),re.compile(r'\bgithub_pat_[A-Za-z0-9_]{20,}\b'),re.compile(r'\bsk-[A-Za-z0-9]{20,}\b'),re.compile(r'\bBearer\s+[A-Za-z0-9._-]{24,}\b',re.I)]

def changed_path_findings(paths):
    out=[]
    for path in paths:
        parts=set(path.lower().split('/'))
        if path in PROTECTED or path.startswith('scripts/cloud_agent/'): out.append('Protected agent control-plane path changed: '+path)
        elif parts & SENSITIVE: out.append('Sensitive data/model/provider path requires specialist review: '+path)
    return out

def secret_findings(patches):
    return ['Possible hard-coded credential pattern in patch #'+str(i+1) for i,p in enumerate(patches) if any(x.search(p or '') for x in SECRETS)]

def check_state(checks):
    labels=[]; pending=[]; failed=[]
    for item in checks:
        name=str(item.get('name') or 'unnamed check')
        if name.startswith('Agent Role -') or name in {'Read-only PR audit','Prepare owner decision packet'}: continue
        status=item.get('status'); conclusion=item.get('conclusion')
        # Blacksmith's optional Proof integration is explicitly opt-in. Its
        # skipped state ("Not checked") is not a project gate or failed check.
        # Keep every other skipped/neutral check fail-closed.
        if name == 'Proof' and status == 'completed' and conclusion == 'skipped':
            continue
        labels.append(name+': '+str(conclusion or status or 'unknown'))
        if status!='completed': pending.append(name)
        elif conclusion!='success': failed.append(name)
    if failed: return 'failed',labels
    if pending: return 'pending',labels
    if not labels: return 'unknown',labels
    return 'passed',labels

def api(method,path,body=None):
    token=os.environ.get('GITHUB_TOKEN','').strip()
    if not token: raise RuntimeError('GITHUB_TOKEN unavailable')
    data=None if body is None else json.dumps(body).encode()
    req=urllib.request.Request(API+path,data=data,method=method,headers={'Authorization':'Bearer '+token,'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28','Content-Type':'application/json','User-Agent':'OpenFooty-Role-Review'})
    try:
        with urllib.request.urlopen(req,timeout=30) as response:
            raw=response.read(); return json.loads(raw.decode()) if raw else {}
    except urllib.error.HTTPError as exc: raise RuntimeError('GitHub API HTTP '+str(exc.code)+' for '+method+' '+path) from None
    except (urllib.error.URLError,TimeoutError,json.JSONDecodeError) as exc: raise RuntimeError('GitHub API error: '+type(exc).__name__) from None

def paged(path):
    result=[]
    for page in range(1,11):
        data=api('GET',path+('&' if '?' in path else '?')+'per_page=100&page='+str(page))
        if not isinstance(data,list): raise RuntimeError('Malformed GitHub list response')
        result.extend(data)
        if len(data)<100: return result
    raise RuntimeError('GitHub list exceeded safe pagination limit')

def resolve_pr_number(sha):
    """Resolve a PR from the exact commit when workflow_run omits pull_requests."""
    if not isinstance(sha,str) or not re.fullmatch(r'[0-9a-f]{40}',sha):
        raise RuntimeError('A full lowercase head SHA is required to resolve the PR')
    prs=api('GET','/repos/'+REPO+'/commits/'+sha+'/pulls?per_page=100')
    if not isinstance(prs,list):
        raise RuntimeError('GitHub returned a malformed commit-to-PR association')
    matches=[]
    for pr in prs:
        head=pr.get('head') or {}
        base=pr.get('base') or {}
        base_repo=(base.get('repo') or {}).get('full_name')
        number=pr.get('number')
        if head.get('sha')==sha and base_repo==REPO and isinstance(number,int) and number>0:
            matches.append(number)
    if len(matches)!=1:
        raise RuntimeError('Expected exactly one PR for the exact head SHA; found '+str(len(matches)))
    return matches[0]

def snapshot(number,sha):
    pr=api('GET','/repos/'+REPO+'/pulls/'+str(number))
    if pr.get('head',{}).get('sha')!=sha: raise RuntimeError('PR head SHA changed; refusing stale review')
    files=paged('/repos/'+REPO+'/pulls/'+str(number)+'/files')
    data=api('GET','/repos/'+REPO+'/commits/'+sha+'/check-runs?per_page=100'); checks=data.get('check_runs',[])
    if data.get('total_count',len(checks))>100: raise RuntimeError('Too many checks; refusing incomplete assessment')
    return pr,files,checks

def audit(number,sha):
    pr,files,checks=snapshot(number,sha); paths=[x.get('filename','') for x in files]
    findings=changed_path_findings(paths)+secret_findings([x.get('patch','') for x in files]); state,labels=check_state(checks)
    if state!='passed': findings.append('GitHub check state is '+state+'.')
    result='needs-attention' if findings else 'automated-review-clear; human review still required'
    report={'role':'auditor','repository':REPO,'pull_request':number,'head_sha':sha,'result':result,'checks_state':state,'changed_files':paths,'findings':findings,'checks':labels,'permissions':'read-only; report artifact only','approval_or_merge':False}
    Path('role-review-report.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    summary=os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        lines=['## Independent auditor report — PR #'+str(number),'Head SHA: '+sha,'Result: '+result,'','Findings']+['- '+x for x in findings or ['No automated policy findings.']]
        lines+=['','Check runs']+['- '+x for x in labels or ['No check runs found.']]
        Path(summary).write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(json.dumps(report,indent=2))

def resolve_audit_conclusion(number,sha,trigger_workflow,event_conclusion):
    if trigger_workflow == 'Agent Role - Independent Auditor': return event_conclusion
    # The evidence workflow is triggered by workflow_run, where Actions API
    # access can be restricted. The exact-SHA check-runs endpoint is already
    # available to the read-only auditor and identifies its check directly.
    data=api('GET','/repos/'+REPO+'/commits/'+sha+'/check-runs?per_page=100')
    checks=[x for x in data.get('check_runs',[]) if x.get('name')=='Read-only PR audit']
    if not checks: return 'missing'
    latest=max(checks,key=lambda x:(x.get('completed_at') or x.get('started_at') or '',x.get('id') or 0))
    return latest.get('conclusion') or latest.get('status') or 'unknown'

def evidence(number,sha,trigger_workflow,event_conclusion):
    audit_conclusion=resolve_audit_conclusion(number,sha,trigger_workflow,event_conclusion)
    deadline=time.monotonic()+480
    while True:
        pr,files,checks=snapshot(number,sha)
        state,labels=check_state(checks)
        if state not in {'pending','unknown'} or time.monotonic()>=deadline: break
        time.sleep(20)
    paths=[x.get('filename','') for x in files]
    findings=changed_path_findings(paths)+secret_findings([x.get('patch','') for x in files])
    if audit_conclusion!='success': status='NOT READY — auditor workflow did not succeed'
    elif findings or state!='passed': status='NOT READY — findings or incomplete/failed checks remain'
    else: status='READY FOR HUMAN REVIEW ONLY — not approval or merge authorization'
    marker='<!-- openfooty-evidence:'+sha+' -->'; comments=paged('/repos/'+REPO+'/issues/'+str(number)+'/comments')
    existing=next((x for x in comments if marker in (x.get('body') or '')),None)
    body=[marker,'## Evidence & owner-review packet','@'+OWNER+' — the evidence-review role has prepared this packet.','','Status: '+status,'PR: #'+str(number),'Exact head SHA: '+sha,'Auditor workflow: '+audit_conclusion,'Check status: '+state,'','Changed files']
    body += ['- '+x for x in paths] or ['- None returned']
    body += ['','Check runs']+['- '+x for x in labels or ['No check runs found.']]
    body += ['','Findings']+['- '+x for x in findings or ['No automated policy findings.']]
    body += ['','This role prepares evidence only. It cannot approve, merge, edit repository contents, or sign on the owner’s behalf. Any required owner authorization must be an authenticated owner action through the configured gate.']
    body_text='\n'.join(body)
    ready=status.startswith('READY FOR HUMAN REVIEW ONLY')
    final_marker='<!-- openfooty-evidence-final:'+sha+' -->'
    has_final=any(final_marker in (x.get('body') or '') for x in comments)
    if existing:
        if (existing.get('body') or '') != body_text:
            api('PATCH','/repos/'+REPO+'/issues/comments/'+str(existing['id']),{'body':body_text})
            print('Updated evidence packet for PR #'+str(number)+' SHA '+sha)
        if ready and not has_final:
            final_body='\n'.join([final_marker,'## Evidence review completed', '@'+OWNER+' — all observed project checks have completed successfully for this exact SHA.','PR: #'+str(number),'Head SHA: '+sha,'This is ready for human review only; it is not an approval or merge authorization.'])
            api('POST','/repos/'+REPO+'/issues/'+str(number)+'/comments',{'body':final_body})
            print('Posted final owner notification for PR #'+str(number)+' SHA '+sha)
    else:
        if ready: body.insert(1,final_marker)
        api('POST','/repos/'+REPO+'/issues/'+str(number)+'/comments',{'body':'\n'.join(body)})
        print('Posted evidence packet for PR #'+str(number)+' SHA '+sha)

def main():
    mode=os.environ['ROLE_MODE']
    sha=os.environ['HEAD_SHA']
    raw_number=os.environ.get('PR_NUMBER','').strip()
    number=int(raw_number) if raw_number else resolve_pr_number(sha)
    if number<1: raise ValueError('PR_NUMBER must be a positive integer')
    if mode=='auditor': audit(number,sha)
    elif mode=='evidence': evidence(number,sha,os.environ.get('TRIGGER_WORKFLOW',''),os.environ.get('AUDIT_CONCLUSION',''))
    else: raise SystemExit('ROLE_MODE must be auditor or evidence')

if __name__=='__main__':
    try: main()
    except (KeyError,ValueError,OSError,RuntimeError) as exc:
        print('Role review failed closed: '+str(exc),file=sys.stderr); raise SystemExit(1)
