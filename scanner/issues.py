"""Catch -> propose -> approve -> apply: the scanner's self-repair loop (v2.3, 2026-11-30).

The scanner never changes its own live code. It (1) records problems it can see, (2) lets the AI draft a fix in a
COPY of the code with a new test made from the real mistake, (3) proves the fix with every test plus a replay of past
data, (4) asks the user, and (5) only after "approve" copies the fix into the live code. Every approved fix leaves a
permanent test in learned_fixtures.json, so the same mistake fails the pre-scan self-test if it ever comes back.

  python3 issues.py check   --code <candidate _code dir>            # run all tests + replay on a candidate fix
  python3 issues.py propose --js <config_dir> --code <dir> --issue <signature> --summary "..." [--out <dir>]
  python3 issues.py status  --js <config_dir>                        # plain-words list of open proposals
  python3 issues.py approve <F#> --js <config_dir>                   # the user said yes: apply now (tests must pass)
  python3 issues.py reject  <F#> --js <config_dir> [--why "..."]     # the user said no: never propose this again
  python3 issues.py apply   --js <config_dir>                        # apply anything approved but not yet applied
  python3 issues.py report  --js <config_dir> --url <job url> --what "said 5 years, JD says 6" [--expected 6]   # the user spotted a mistake

collect_issues() is called by `pipeline.py final`; it is pure code (no AI cost on a clean run).
"""
import sys, os, json, re, shutil, subprocess, datetime, hashlib, argparse, filecmp
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lib
MAX_PROPOSALS_PER_RUN = 2
CODE_FILES = ['lib.py', 'pipeline.py', 'prep.py', 'collect.py', 'alerts.py', 'jobboards.py', 'fresh.py', 'learned_fixtures.json']

def jload(p, d=None):
    try: return json.load(open(p))
    except Exception: return d
def jsave(p, o):
    os.makedirs(os.path.dirname(p) or '.', exist_ok=True); json.dump(o, open(p, 'w'), indent=1, ensure_ascii=False, default=str)
def sig(kind, key): return kind + ':' + hashlib.sha1(str(key).encode()).hexdigest()[:10]
def fixdir(js): return os.path.join(js, 'fixes')
def pending(js, out=None):
    P = (jload(os.path.join(out, 'pending.json'), None) if out else None) or jload(os.path.join(fixdir(js), 'pending.json'), None) or {}
    P.setdefault('fixes', []); P.setdefault('rejected', {}); P.setdefault('next', 1); return P
def save_pending(js, P): jsave(os.path.join(fixdir(js), 'pending.json'), P)

# ---------------------------------------------------------------- 1. catch (pure code, runs inside pipeline final)
def collect_issues(js, work, rows, stepb, cov, prev_health, meta):
    """-> list of issues {sig, kind, fixable, what, evidence, url, company, title}. Skips anything already proposed,
    applied or rejected, so the user is never asked twice about the same thing."""
    P = pending(js); known = set(P['rejected']) | {f['issue'] for f in P['fixes'] if f['status'] in ('proposed', 'approved', 'applied')}
    out = []
    byurl = {x['url']: x for x in rows}
    # (a) the AI's full read of a page disagrees with the parser on the same page -> parser bug candidate (fixable)
    for u, s in (stepb or {}).items():
        x = byurl.get(u)
        if not x: continue
        first = x.get('yrs_parser')
        if 'min_yrs' in s and s['min_yrs'] != first:  # includes 'code said unstated, page states a number'
            out.append(dict(sig=sig('years', u), kind='parser_years', fixable=True, url=u, company=x['company'], title=x['title'],
                            what=f"years: the code read {first if first is not None else 'unstated'}, the job page says {s.get('label') or s['min_yrs']}", evidence=s.get('evidence', ''), expected=s['min_yrs']))
        r = lib.parse_range(str(s.get('comp') or ''))
        if r:
            top, ptop = r[1], x.get('comp_parser_top')
            if not ptop or abs(top - ptop) > 0.05 * top:
                out.append(dict(sig=sig('comp', u), kind='parser_comp', fixable=True, url=u, company=x['company'], title=x['title'],
                                what=(f"pay: the code read top ${ptop//1000}K" if ptop else 'pay: the code found no posted range') + f", the job page says {s['comp']}",
                                evidence=s.get('evidence', ''), expected=s['comp']))
    # (b) mistakes the user reported in chat (fixes/reported.json: [{"url","what","expected","status":"new"}])
    for r in jload(os.path.join(fixdir(js), 'reported.json'), []) or []:
        if r.get('status', 'new') == 'new':
            out.append(dict(sig=sig('reported', r.get('url', '') + r.get('what', '')), kind='reported', fixable=True, url=r.get('url', ''),
                            company=r.get('company', ''), title=r.get('title', ''), what='you reported: ' + r.get('what', ''), evidence=r.get('evidence', ''), expected=r.get('expected')))
    # (c) roles found only through alerts / job boards at companies we scan directly (recall gaps) - one issue per company
    gaps = {}
    for g in meta.get('recall_gaps', []): gaps.setdefault(g['company'], []).append(g)
    for co, gs in gaps.items():
        out.append(dict(sig=sig('recall', co + '|' + '|'.join(sorted(g['title'] for g in gs))), kind='recall_gap', fixable=False, company=co,
                        url=gs[0]['url'], title=gs[0]['title'], what=f"{len(gs)} role(s) at {co} were found only via {', '.join(sorted(set(g['found_by'] for g in gs)))}; {co}'s own site did not return them",
                        evidence='; '.join(g['title'] for g in gs[:3]), suggestion='check this source in the next monthly new-company pass (filter, paging or a second careers site)'))
    # (d) a source that failed this run AND last run (one-off outages are not worth a notification)
    for c in cov:
        if c[5] == 'failed' and c[0] in set((prev_health or {}).get('failed', [])):
            out.append(dict(sig=sig('source', c[0]), kind='source_failed', fixable=False, company=c[0], url='', title='',
                            what=f"{c[0]} failed two runs in a row ({c[6][:120]})", evidence='', suggestion='needs a browser check of the careers site (monthly pass)'))
    seen = set(); res = []
    for i in out:
        if i['sig'] in known or i['sig'] in seen: continue
        seen.add(i['sig']); res.append(i)
    return res

def issues_html(issues, P):
    """Digest section: open proposals waiting for the user + new problems found this run."""
    import html; e = html.escape
    waiting = [f for f in P['fixes'] if f['status'] == 'proposed']
    if not issues and not waiting: return ''
    s = '<h3>Problems found and proposed fixes</h3>'
    if waiting:
        s += '<p><b>Waiting for your OK</b> (reply "approve F#" or "reject F#" in a Claude chat; nothing changes until you do):</p><ul>'
        for f in waiting: s += f"<li><b>{e(f['id'])}</b>: {e(f['summary'])} <i>Tests: {e(f['tests'])}. Past-data replay: {e(f['replay'])}.</i></li>"
        s += '</ul>'
    if issues:
        s += '<p><b>New this run:</b></p><ul>'
        for i in issues: s += f"<li>{e(i['what'])}" + (f" - {e(i['company'])}: {e(i['title'])}" if i.get('title') else '') + (' <i>(fix will be drafted)</i>' if i['fixable'] else f" <i>({e(i.get('suggestion', 'report only'))})</i>") + '</li>'
        s += '</ul>'
    return s

# ---------------------------------------------------------------- 2. prove a candidate fix
def replay(code_dir):
    """Run the candidate lib.py over the regression corpus (real titles and locations from past runs) and list every
    answer that changes. Changes are not automatically bad (a fix is supposed to change something) - they are shown to the user."""
    corpus = jload(os.path.join(HERE, 'regression_corpus.json'), {}) or {}
    code = ("import sys,json;sys.path.insert(0,sys.argv[1]);import lib;c=json.load(open(sys.argv[2]));ch=[]\n"
            "for t,v in c.get('tf',{}).items():\n  n=lib.tf(t)\n  ch+=[['title',t,v,n]] if n!=v else []\n"
            "for l,v in c.get('us',{}).items():\n  n=lib.us(l)\n  ch+=[['location',l,v,n]] if n!=v else []\n"
            "print(json.dumps(ch))")
    r = subprocess.run([sys.executable, '-I', '-c', code, os.path.abspath(code_dir), os.path.join(HERE, 'regression_corpus.json')], capture_output=True, text=True)
    try: ch = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception: return dict(ok=False, error=(r.stderr or r.stdout)[-500:], changes=[], n=sum(len(v) for v in corpus.values() if isinstance(v, dict)))
    return dict(ok=True, changes=ch, n=sum(len(v) for v in corpus.values() if isinstance(v, dict)))

def check(code_dir):
    res = {}
    for t in ('selftest.py', 'test_pipeline.py'):
        r = subprocess.run([sys.executable, '-I', os.path.join(code_dir, t)], capture_output=True, text=True, cwd=code_dir)
        res[t] = dict(ok=r.returncode == 0, tail=(r.stdout + r.stderr).strip().splitlines()[-1:] or [''], fails=[l for l in r.stdout.splitlines() if l.startswith('FAIL')][:10])
    res['replay'] = replay(code_dir)
    res['ok'] = all(res[t]['ok'] for t in ('selftest.py', 'test_pipeline.py')) and res['replay']['ok']
    return res

def changed_files(code_dir):
    return [f for f in CODE_FILES if os.path.exists(os.path.join(code_dir, f)) and (not os.path.exists(os.path.join(HERE, f)) or not filecmp.cmp(os.path.join(code_dir, f), os.path.join(HERE, f), shallow=False))]

# ---------------------------------------------------------------- 3. propose (never touches live code)
def propose(js, code_dir, issue, summary, out=None):
    P = pending(js, out)  # a second proposal in the same run builds on the first one's pending.json
    if issue in P['rejected']: return dict(ok=False, why='the user rejected this before')
    if any(f['issue'] == issue and f['status'] in ('proposed', 'approved', 'applied') for f in P['fixes']): return dict(ok=False, why='already proposed')
    files = changed_files(code_dir)
    if not files: return dict(ok=False, why='candidate code is identical to the live code')
    if 'learned_fixtures.json' not in files: return dict(ok=False, why='a fix must add a test case to learned_fixtures.json (the real mistake), so it can never come back')
    c = check(code_dir)
    if not c['ok']: return dict(ok=False, why='tests failed on the candidate - fix discarded', check=c)
    fid = f"F{P['next']}"; P['next'] += 1
    dest = os.path.join(out or fixdir(js), fid)
    os.makedirs(os.path.join(dest, 'files'), exist_ok=True)
    for f in files: shutil.copy2(os.path.join(code_dir, f), os.path.join(dest, 'files', f))
    rp = c['replay']
    rtxt = f"{len(rp['changes'])} of {rp['n']} past titles/locations change" + (': ' + '; '.join(f"{k} '{v[:50]}' {a}->{b}" for k, v, a, b in rp['changes'][:5]) if rp['changes'] else '')
    rec = dict(id=fid, issue=issue, status='proposed', date=datetime.date.today().isoformat(), summary=summary, files=files,
               tests='all pass (' + ', '.join(c[t]['tail'][0] for t in ('selftest.py', 'test_pipeline.py')) + ')', replay=rtxt)
    jsave(os.path.join(dest, 'proposal.json'), dict(rec, check=c))
    P['fixes'].append(rec)
    # in a cloud run the config copy is read-only staging: write pending.json next to the proposal (both get committed)
    jsave(os.path.join(out, 'pending.json'), P) if out else save_pending(js, P)
    if out:  # cost tracking: count fixes proposed in this run's log entry (W/out/run_log.json, written by pipeline final)
        rl = jload(os.path.join(os.path.dirname(os.path.abspath(out)), 'run_log.json'), None)
        if rl and rl.get('runs'):
            h = rl['runs'][-1].setdefault('health', {}); h['fixes_proposed'] = h.get('fixes_proposed', 0) + 1
            jsave(os.path.join(os.path.dirname(os.path.abspath(out)), 'run_log.json'), rl)
    return dict(ok=True, id=fid, record=rec)

# ---------------------------------------------------------------- 4. approve / reject / apply (live code changes only here)
def apply(js):
    P = pending(js); done = []
    for f in P['fixes']:
        if f['status'] != 'approved': continue
        src = os.path.join(fixdir(js), f['id'], 'files')
        bak = os.path.join(fixdir(js), f['id'], 'before'); os.makedirs(bak, exist_ok=True)
        for fn in f['files']:
            if os.path.exists(os.path.join(HERE, fn)): shutil.copy2(os.path.join(HERE, fn), os.path.join(bak, fn))
        if 'learned_fixtures.json' in f['files']:
            # merge, never overwrite: another fix may have added fixtures since this one was drafted
            live = jload(os.path.join(HERE, 'learned_fixtures.json'), []) or []; new = jload(os.path.join(src, 'learned_fixtures.json'), []) or []
            keys = {json.dumps([x.get('kind'), x.get('input')]) for x in live}
            merged = live + [x for x in new if json.dumps([x.get('kind'), x.get('input')]) not in keys]
        for fn in f['files']:
            if fn != 'learned_fixtures.json': shutil.copy2(os.path.join(src, fn), os.path.join(HERE, fn))
        if 'learned_fixtures.json' in f['files']: jsave(os.path.join(HERE, 'learned_fixtures.json'), merged)
        c = check(HERE)
        if not c['ok']:  # roll back - live code is never left failing
            for fn in f['files']:
                b = os.path.join(bak, fn)
                if os.path.exists(b): shutil.copy2(b, os.path.join(HERE, fn))
                elif os.path.exists(os.path.join(HERE, fn)):
                    try: os.remove(os.path.join(HERE, fn))
                    except OSError: open(os.path.join(HERE, fn), 'w').close()  # the device folder may not allow deletes: leave it empty instead
            f['status'] = 'failed_on_apply'; f['note'] = 'tests failed after applying (another change landed first) - rolled back; will be re-drafted'
        else:
            f['status'] = 'applied'; f['applied'] = datetime.date.today().isoformat()
            with open(os.path.join(HERE, 'CHANGELOG.md'), 'a') as fh: fh.write(f"\n- {f['applied']} {f['id']} (approved by the user): {f['summary']}\n")
        done.append((f['id'], f['status']))
    save_pending(js, P); return done

def set_status(js, fid, status, why=''):
    P = pending(js)
    f = next((f for f in P['fixes'] if f['id'].lower() == fid.lower()), None)
    if not f: return f'no fix {fid}'
    if f['status'] != 'proposed': return f"{f['id']} is already {f['status']}"
    f['status'] = status
    if status == 'rejected': P['rejected'][f['issue']] = dict(date=datetime.date.today().isoformat(), why=why, summary=f['summary'])
    save_pending(js, P)
    return f"{f['id']} {status}"

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['check', 'propose', 'status', 'approve', 'reject', 'apply', 'report'])
    ap.add_argument('fid', nargs='?'); ap.add_argument('--js'); ap.add_argument('--code'); ap.add_argument('--issue'); ap.add_argument('--summary', default='')
    ap.add_argument('--out'); ap.add_argument('--why', default=''); ap.add_argument('--url', default=''); ap.add_argument('--what', default=''); ap.add_argument('--expected')
    a = ap.parse_args()
    if a.cmd == 'check':
        c = check(a.code); print(json.dumps(dict(ok=c['ok'], selftest=c['selftest.py'], pipeline=c['test_pipeline.py'], replay_changes=c['replay']['changes'][:20]), indent=1)); sys.exit(0 if c['ok'] else 1)
    if a.cmd == 'propose':
        r = propose(a.js, a.code, a.issue, a.summary, a.out); print(json.dumps(r, indent=1, default=str)[:3000]); sys.exit(0 if r['ok'] else 1)
    if a.cmd == 'status':
        P = pending(a.js)
        for f in P['fixes']: print(f"{f['id']} [{f['status']}] {f['summary']} | tests: {f['tests']} | replay: {f['replay']}")
        if not P['fixes']: print('no fixes proposed yet')
    if a.cmd == 'approve':
        print(set_status(a.js, a.fid, 'approved')); print('applied:', apply(a.js))
    if a.cmd == 'reject': print(set_status(a.js, a.fid, 'rejected', a.why))
    if a.cmd == 'apply': print('applied:', apply(a.js))
    if a.cmd == 'report':
        p = os.path.join(fixdir(a.js), 'reported.json'); R = jload(p, []) or []
        R.append(dict(url=a.url, what=a.what, expected=a.expected, status='new', date=datetime.date.today().isoformat())); jsave(p, R)
        print('recorded - the next scan will draft a fix and ask you before changing anything')
