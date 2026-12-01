"""Fresh check (added 2026-11-20 at the user's request): Mon/Wed/Thu light scan between the Tue/Fri full scans.
It reuses the browser snippets and `pipeline.py stage1`, but NEVER runs `pipeline.py final` and never writes the full
scan's state files (seen_jobs, seen_titles, google_ranks, minyrs_cache, run_log). Its only state is fresh_state.json.

  python3 fresh.py candidates --js <JobSearch copy> --work <work>
      -> <work>/fresh_candidates.json: stage1 Tier 0 (Best Match) rows that no full scan has shown yet
         (url not in seen_jobs.json) and no earlier fresh check has notified (fresh_state.json).
  python3 fresh.py finish --js <JobSearch copy> --work <work> --out <out>
      reads <work>/fresh_checked.json written by Claude after reading each candidate's live posting:
        {url: {"open": true|false, "min_yrs": n|null, "comp_top": n|null, "us": true|false,
               "grade": "A"-"D", "reason": "...", "knockout": false, "evidence": "short quote"}}
      -> <work>/fresh_result.json, <work>/fresh_push.txt (notification text, or empty when nothing passed)
         and <out>/fresh_state.json (commit it back to JobSearch).
Best Match test re-applied on the LIVE read: open, US, no knockout, grade A-C, min_yrs <= 4 or unstated, comp_top >= COMP_FLOOR.
"""
import sys, os, json, argparse, datetime
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import pipeline as PL

def load(p, d):
    try: return json.load(open(p))
    except Exception: return d

ap = argparse.ArgumentParser()
ap.add_argument('cmd', choices=['candidates', 'finish'])
ap.add_argument('--js'); ap.add_argument('--work'); ap.add_argument('--out'); ap.add_argument('--today')
a = ap.parse_args()
today = datetime.date.fromisoformat(a.today) if a.today else datetime.date.today()
state = load(os.path.join(a.js, 'fresh_state.json'), {}) or {}
state.setdefault('notified', {}); state.setdefault('log', [])
PL.apply_settings((load(os.path.join(a.js, 'scanner_companies.json'), {}) or {}).get('_settings'))  # comp_floor etc. come from config

if a.cmd == 'candidates':
    S = load(os.path.join(a.work, 'stage1.json'), None)
    if not S: sys.exit('no stage1.json - run pipeline.py stage1 first')
    seen = load(os.path.join(a.js, 'seen_jobs.json'), {}) or {}
    rows = S['rows']
    t0 = [x for x in rows if x['tier'] == 0]
    cand = [x for x in t0 if x['url'] not in seen and x['url'] not in state['notified']]
    out = [dict(url=x['url'], company=x['company'], title=x['title'], loc=x['loc'][:100], min_yrs=x['yl'], comp=x['comp'].get('disp'),
                comp_src=x['comp'].get('src'), comp_top_first=x['comp'].get('top'), posted=PL.posted_txt(x), src=x['src'], fit=x['fit'], knock_hints=x.get('knock_hint'),
                required=PL.req_section(x['jd'])) for x in cand]
    json.dump(out, open(os.path.join(a.work, 'fresh_candidates.json'), 'w'), indent=1, ensure_ascii=False)
    print(f"rows {len(rows)}; Tier 0 {len(t0)}; already shown by a full scan or a previous fresh check {len(t0) - len(cand)}; NEW candidates {len(cand)}")
    for c in out: print(f"  {c['company']} | {c['title']} | {c['loc'][:40]} | {c['min_yrs']} | {c['posted']} | {c['comp']} | {c['url']}")
    print('next: read each candidate\'s live posting (get_page_text), grade it against the resume, write work/fresh_checked.json, then run: fresh.py finish')
else:
    cand = load(os.path.join(a.work, 'fresh_candidates.json'), []) or []
    chk = load(os.path.join(a.work, 'fresh_checked.json'), {}) or {}
    passed, failed, unread = [], [], []
    for c in cand:
        k = chk.get(c['url'])
        if not k: unread.append(c); continue
        why = []
        if not k.get('open', True): why.append('closed')
        if k.get('us') is False: why.append('not US')
        if k.get('knockout'): why.append('knockout')
        if (k.get('grade') or 'D')[:1].upper() not in 'ABC': why.append('grade ' + str(k.get('grade')))
        if k.get('min_yrs') is not None and k['min_yrs'] > 4: why.append(f"{k['min_yrs']} yrs required")
        # no posted pay on the live page -> same rule as the full scan: the market estimate stands in, labelled (est.)
        top = k.get('comp_top') or (c.get('comp_top_first') if c.get('comp_src') in ('est.', 'override') else None)
        c['top'] = top; c['top_est'] = not k.get('comp_top')
        if not top or top < PL.COMP_FLOOR: why.append('pay top below $%dK' % (PL.COMP_FLOOR // 1000))
        c.update(check=k, why=why)
        (failed if why else passed).append(c)
    order = {'A': 0, 'B': 1, 'C': 2}
    passed.sort(key=lambda c: (order.get((c['check'].get('grade') or 'C')[:1].upper(), 3), -(c.get('top') or 0)))
    lines = []
    if passed:
        lines.append(f"Fresh check {today.isoformat()}: {len(passed)} new Best Match role{'s' if len(passed) != 1 else ''} since the last scan.")
        for c in passed[:6]:
            k = c['check']
            lines.append(f"{c['company']} - {c['title']} ({c['loc'][:40]}; {c['posted']}; up to ${(c['top'] or 0)//1000}K{' (est.)' if c['top_est'] else ''}; {('min ' + str(k['min_yrs']) + ' yrs') if k.get('min_yrs') is not None else 'yrs unstated'}; grade {k.get('grade')}: {k.get('reason', '')[:90]}) {c['url']}")
        if len(passed) > 6: lines.append(f"+{len(passed) - 6} more in fresh_result.json")
    open(os.path.join(a.work, 'fresh_push.txt'), 'w').write('\n'.join(lines))
    json.dump(dict(date=today.isoformat(), passed=passed, failed=failed, unread=unread), open(os.path.join(a.work, 'fresh_result.json'), 'w'), indent=1, ensure_ascii=False)
    for c in passed + failed: state['notified'][c['url']] = today.isoformat()   # never re-check the same posting on a later fresh day
    state['last_check'] = today.isoformat()
    state['log'] = (state['log'] + [dict(date=today.isoformat(), candidates=len(cand), passed=len(passed), failed=len(failed), unread=len(unread))])[-60:]
    os.makedirs(a.out, exist_ok=True)
    json.dump(state, open(os.path.join(a.out, 'fresh_state.json'), 'w'), indent=1, ensure_ascii=False)
    print(f"candidates {len(cand)}: passed {len(passed)}, failed {len(failed)}, not read {len(unread)}")
    for c in failed: print('  dropped:', c['company'], '|', c['title'], '|', '; '.join(c['why']))
    print('push text:\n' + ('\n'.join(lines) or '(nothing passed - no notification)'))
