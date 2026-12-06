import json, os, re, sys, time, urllib.error, urllib.request
from collections import Counter
from pathlib import Path

# Running this file directly sets sys.path[0] to scripts/agent_roles.
# Add the repository root so scripts.cloud_agent imports resolve in Actions.
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
API='https://api.github.com'
REPO='OpenFooty-Data-Engine/football-prediction-app'
OWNER='jacksonader003-ship-it'
PROTECTED={'.github/workflows/cloud-ai-agent-pr-only.yml','.github/workflows/cloud-agent-owner-signoff.yml','.github/workflows/agent-independent-auditor.yml','.github/workflows/agent-evidence-review.yml','.github/workflows/agent-eligible-auto-merge.yml','scripts/cloud_agent/access_policy.py','scripts/cloud_agent/signoff_merge.py','scripts/cloud_agent/role_contract.py','scripts/agent_roles/pr_review.py','scripts/agent_roles/merge_eligible_pr.py'}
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

TEST_SIGNAL_RE = re.compile(
    r"^\s*(?:"
    r"def\s+test_[A-Za-z0-9_]*\s*\("
    r"|class\s+Test[A-Za-z0-9_]*\b"
    r"|class\s+[A-Za-z0-9_]+\s*\([^)]*unittest\.TestCase\b"
    r"|assert\b"
    r"|self\.assert[A-Za-z0-9_]*\s*\("
    r"|(?:with\s+)?pytest\.raises\s*\("
    r"|@pytest\.mark\.parametrize\b"
    r")"
)


def is_test_path(path):
    normalized = str(path or "").replace("\\", "/").lower()
    name = normalized.rsplit("/", 1)[-1]
    return "/tests/" in "/" + normalized + "/" or name.startswith("test_") or name.endswith("_test.py")


def _normalized_test_signal(line):
    return " ".join(line.strip().split())


def test_integrity_findings(files):
    """Fail closed on test-signal deletions, discovery-breaking renames, or missing test diffs."""
    test_files = [
        item for item in files
        if is_test_path(item.get("filename"))
        or is_test_path(item.get("previous_filename"))
    ]
    if not test_files:
        return []

    removed_signals = []
    added_signals = []
    deleted_lines = added_lines = 0
    removed_files = []
    renamed_out_of_discovery = []
    unavailable_patches = []

    for item in test_files:
        filename = item.get("filename") or "unknown test file"
        previous_filename = item.get("previous_filename")
        status = item.get("status")

        if status == "removed" and is_test_path(filename):
            removed_files.append(filename)
        if (
            status == "renamed"
            and is_test_path(previous_filename)
            and not is_test_path(filename)
        ):
            renamed_out_of_discovery.append(f"{previous_filename} -> {filename}")

        deleted_lines += int(item.get("deletions") or 0)
        added_lines += int(item.get("additions") or 0)
        patch = item.get("patch")
        if patch is None:
            unavailable_patches.append(filename)
            continue

        for line in patch.splitlines():
            if line.startswith("---") or line.startswith("+++"):
                continue
            if line.startswith("-") and TEST_SIGNAL_RE.search(line[1:]):
                removed_signals.append(_normalized_test_signal(line[1:]))
            elif line.startswith("+") and TEST_SIGNAL_RE.search(line[1:]):
                added_signals.append(_normalized_test_signal(line[1:]))

    findings = []
    unmatched_removed = Counter(removed_signals) - Counter(added_signals)
    if unmatched_removed:
        samples = sorted(unmatched_removed.elements())[:5]
        detail = "; ".join(samples)
        findings.append(
            "Test functions/assertions were removed without exact equivalent "
            f"replacement signals ({sum(unmatched_removed.values())} unmatched): {detail}"
        )

    if removed_files and not removed_signals:
        findings.append(
            "Test file removal has no inspectable test signals: "
            + ", ".join(removed_files)
        )
    elif removed_files and unmatched_removed:
        findings.append(
            "Test file removal without exact equivalent replacement: "
            + ", ".join(removed_files)
        )

    if renamed_out_of_discovery:
        findings.append(
            "Test file renamed out of test discovery paths: "
            + ", ".join(renamed_out_of_discovery)
        )

    if unavailable_patches:
        findings.append(
            "Test file diff unavailable; test integrity cannot be established: "
            + ", ".join(unavailable_patches)
        )

    if deleted_lines - added_lines >= 40 and added_lines < deleted_lines:
        findings.append(
            f"Test files have a large net deletion ({deleted_lines} removed, "
            f"{added_lines} added lines); owner review is required."
        )
    return findings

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

def api(method,path,body=None,token=None):
    token=(token or os.environ.get('GITHUB_TOKEN','')).strip()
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

def resolve_open_pr_for_branch(branch):
    """Resolve the current open same-repository PR for a workflow-run branch."""
    if not isinstance(branch,str) or not branch.strip() or branch in {'main','master'}:
        raise RuntimeError('A non-default PR head branch is required for Evidence Review')
    prs=paged('/repos/'+REPO+'/pulls?state=open')
    matches=[]
    for pr in prs:
        head=pr.get('head') or {}
        base=pr.get('base') or {}
        if (
            head.get('ref')==branch
            and (head.get('repo') or {}).get('full_name')==REPO
            and base.get('ref')=='main'
            and (base.get('repo') or {}).get('full_name')==REPO
            and isinstance(pr.get('number'),int)
        ):
            matches.append(pr)
    if len(matches)>1:
        raise RuntimeError('Multiple open same-repository PRs match workflow branch '+branch)
    return matches[0] if matches else None

def snapshot(number,sha):
    pr=api('GET','/repos/'+REPO+'/pulls/'+str(number))
    if pr.get('head',{}).get('sha')!=sha: raise RuntimeError('PR head SHA changed; refusing stale review')
    files=paged('/repos/'+REPO+'/pulls/'+str(number)+'/files')
    data=api('GET','/repos/'+REPO+'/commits/'+sha+'/check-runs?per_page=100'); checks=data.get('check_runs',[])
    if data.get('total_count',len(checks))>100: raise RuntimeError('Too many checks; refusing incomplete assessment')
    return pr,files,checks

def file_fingerprint(files):
    return tuple((x.get('filename'),x.get('previous_filename'),x.get('status'),x.get('patch')) for x in files)

def approval_eligibility_findings(pr,app_slug):
    findings=[]
    if pr.get('state')!='open' or pr.get('draft') is True:
        findings.append('PR is not open and ready for review.')
    if (pr.get('base',{}).get('repo') or {}).get('full_name')!=REPO:
        findings.append('Base repository is outside the approved repository.')
    if (pr.get('head',{}).get('repo') or {}).get('full_name')!=REPO:
        findings.append('Fork or cross-repository PRs are not eligible for automated approval.')
    bot_login=(app_slug or '').strip().lower()+'[bot]'
    if not app_slug or pr.get('user',{}).get('login','').lower()==bot_login:
        findings.append('Auditor App identity is missing or authored this PR; self-approval is prohibited.')
    return findings

def submit_approval(number,sha,app_token):
    reviews=paged('/repos/'+REPO+'/pulls/'+str(number)+'/reviews')
    app_slug=os.environ.get('AUDITOR_APP_SLUG','').strip().lower()
    bot_login=app_slug+'[bot]'
    for review in reviews:
        if (review.get('user') or {}).get('login','').lower()==bot_login and review.get('state')=='APPROVED' and review.get('commit_id')==sha:
            return 'already-approved'
    result=api('POST','/repos/'+REPO+'/pulls/'+str(number)+'/reviews',{
        'event':'APPROVE',
        'commit_id':sha,
        'body':'Independent Auditor approval for this exact head SHA. Automated checks passed; no protected, sensitive, or credential-bearing changes were detected.'
    },token=app_token)
    if result.get('state')!='APPROVED' or result.get('commit_id')!=sha:
        raise RuntimeError('GitHub did not confirm approval for the exact audited SHA')
    return 'approved'

def audit(number,sha):
    pr,files,checks=snapshot(number,sha)
    paths=[x.get('filename','') for x in files]
    findings=changed_path_findings(paths)
    if any(not x.get('patch') for x in files):
        findings.append('One or more changed-file patches are unavailable; complete review cannot be established.')
    findings+=secret_findings([x.get('patch','') for x in files])
    findings+=test_integrity_findings(files)
    state,labels=check_state(checks)
    if state!='passed': findings.append('GitHub check state is '+state+'.')
    approval_status='not-approved'
    if not findings:
        app_slug=os.environ.get('AUDITOR_APP_SLUG','').strip()
        findings+=approval_eligibility_findings(pr,app_slug)
    if not findings:
        # Re-fetch the entire PR snapshot immediately before review to close the
        # race between audit and approval. The head SHA and file patches must match.
        fresh_pr,fresh_files,fresh_checks=snapshot(number,sha)
        if file_fingerprint(files)!=file_fingerprint(fresh_files):
            findings.append('Changed-file snapshot changed during audit; refusing approval.')
        if approval_eligibility_findings(fresh_pr,os.environ.get('AUDITOR_APP_SLUG','').strip()):
            findings+=approval_eligibility_findings(fresh_pr,os.environ.get('AUDITOR_APP_SLUG','').strip())
        fresh_state,fresh_labels=check_state(fresh_checks)
        if fresh_state!='passed':
            findings.append('GitHub check state changed before approval: '+fresh_state+'.')
        if not findings:
            from scripts.cloud_agent.role_contract import Action,Role,permits
            if not permits(Role.AUDITOR,Action.APPROVE_PR):
                raise RuntimeError('Role contract does not permit Auditor approval.')
            app_token=os.environ.get('AUDITOR_APP_TOKEN','').strip()
            if not app_token:
                raise RuntimeError('Dedicated Auditor App token is unavailable.')
            approval_status=submit_approval(number,sha,app_token)
            labels=fresh_labels
    result='needs-attention' if findings else ('approved' if approval_status in {'approved','already-approved'} else 'approval-not-confirmed')
    report={'role':'auditor','repository':REPO,'pull_request':number,'head_sha':sha,'result':result,'approval_status':approval_status,'checks_state':state,'changed_files':paths,'findings':findings,'checks':labels,'permissions':'read-only audit plus pull-request approval only; no contents, settings, or merge permissions','approval_or_merge':approval_status in {'approved','already-approved'},'merge_authority':False}
    Path('role-review-report.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    summary=os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        lines=['## Independent auditor report — PR #'+str(number),'Head SHA: '+sha,'Result: '+result,'Approval: '+approval_status,'','Findings']+['- '+x for x in findings or ['No automated policy findings.']]
        lines+=['','Check runs']+['- '+x for x in labels or ['No check runs found.']]
        Path(summary).write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(json.dumps(report,indent=2))

def resolve_audit_conclusion(number,sha,trigger_workflow,event_conclusion,deadline=None,trigger_sha=None,monotonic=None,sleep=None):
    monotonic = monotonic or time.monotonic
    sleep = sleep or time.sleep
    # A failed/cancelled test run will cause the dependent auditor workflow
    # to be skipped. Do not poll for a check that cannot exist.
    if trigger_workflow == 'Python tests' and trigger_sha == sha and event_conclusion != 'success':
        return 'python-tests-' + str(event_conclusion or 'unknown')
    if trigger_workflow == 'Agent Role - Independent Auditor' and (trigger_sha is None or trigger_sha == sha): return event_conclusion
    # Python tests can finish before the auditor check is created. Poll the
    # exact head-SHA check until the auditor completes or the shared deadline
    # expires; never publish a premature NOT READY packet for a missing check.
    if deadline is None: deadline=monotonic()+480
    latest=None
    while monotonic()<deadline:
        data=api('GET','/repos/'+REPO+'/commits/'+sha+'/check-runs?per_page=100')
        if not isinstance(data,dict) or not isinstance(data.get('check_runs'),list):
            raise RuntimeError('Malformed exact-SHA check-runs response while waiting for auditor')
        checks=[x for x in data['check_runs'] if x.get('name')=='Read-only PR audit']
        if checks:
            latest=max(checks,key=lambda x:(x.get('completed_at') or x.get('started_at') or '',x.get('id') or 0))
            if latest.get('status')=='completed':
                return latest.get('conclusion') or 'unknown'
        sleep(10)
    return (latest or {}).get('conclusion') or 'missing'

def evidence(number,sha,trigger_workflow,event_conclusion,trigger_sha=None,monotonic=None,sleep=None):
    monotonic = monotonic or time.monotonic
    sleep = sleep or time.sleep
    deadline=monotonic()+480
    audit_conclusion=resolve_audit_conclusion(number,sha,trigger_workflow,event_conclusion,deadline=deadline,trigger_sha=trigger_sha,monotonic=monotonic,sleep=sleep)
    while True:
        pr,files,checks=snapshot(number,sha)
        state,labels=check_state(checks)
        if state not in {'pending','unknown'} or monotonic()>=deadline: break
        sleep(20)
    paths=[x.get('filename','') for x in files]
    findings=changed_path_findings(paths)+secret_findings([x.get('patch','') for x in files])+test_integrity_findings(files)
    if any(not x.get('patch') for x in files):
        findings.append('One or more changed-file patches are unavailable; complete review cannot be established.')
    if audit_conclusion.startswith('python-tests-'):
        status='NOT READY — Python tests did not succeed'
    elif audit_conclusion!='success': status='NOT READY — auditor workflow did not succeed'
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
    event_sha=os.environ.get('HEAD_SHA','').strip()
    raw_number=os.environ.get('PR_NUMBER','').strip()
    if mode=='evidence':
        branch=os.environ.get('HEAD_BRANCH','').strip()
        if branch:
            current_pr=resolve_open_pr_for_branch(branch)
            if current_pr is None:
                print('Evidence review skipped: no open same-repository PR remains for branch '+branch)
                return
            number=int(current_pr['number'])
            sha=(current_pr.get('head') or {}).get('sha')
            if not isinstance(sha,str) or not re.fullmatch(r'[0-9a-f]{40}',sha):
                raise RuntimeError('Current PR head SHA is missing or malformed')
            if event_sha and sha != event_sha:
                print('Evidence review skipped: workflow event is stale; current PR head has advanced and its own test/auditor run will review it.')
                return
        else:
            sha=event_sha
            number=int(raw_number) if raw_number else resolve_pr_number(sha)
        if number<1: raise ValueError('PR_NUMBER must be a positive integer')
        try:
            evidence(number,sha,os.environ.get('TRIGGER_WORKFLOW',''),os.environ.get('AUDIT_CONCLUSION',''),trigger_sha=event_sha)
        except RuntimeError as exc:
            if any(marker in str(exc) for marker in ('PR is no longer open','PR head SHA changed')):
                print('Evidence review skipped: PR closed or advanced during review; a new workflow run will assess the current head.')
                return
            raise
        output=os.environ.get('GITHUB_OUTPUT')
        if output:
            with open(output,'a',encoding='utf-8') as handle:
                handle.write('head_sha='+sha+chr(10))
                handle.write('pr_number='+str(number)+chr(10))
    elif mode=='auditor':
        sha=event_sha
        number=int(raw_number) if raw_number else resolve_pr_number(sha)
        if number<1: raise ValueError('PR_NUMBER must be a positive integer')
        audit(number,sha)
    else: raise SystemExit('ROLE_MODE must be auditor or evidence')

if __name__=='__main__':
    try: main()
    except (KeyError,ValueError,OSError,RuntimeError) as exc:
        print('Role review failed closed: '+str(exc),file=sys.stderr); raise SystemExit(1)
