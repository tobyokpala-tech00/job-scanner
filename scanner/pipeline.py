"""Job scan pipeline, v2.1 (2026-10-23). Runs in the cloud workspace on dumps collected from the browser.

  python3 pipeline.py stage1 --js <JobSearch copy> --dumps <dir> --work <dir> [--today YYYY-MM-DD]
      normalize every dump -> filters -> years/comp (lib.py) -> fit() -> draft tiers.
      writes work/stage1.json, work/grade_queue.json, work/gen/verify_*.js (+ verify_plan.json)
  python3 pipeline.py verify --work <dir> --dumps <dir> [--round 2]
      blind re-parse of the live verify dumps, field-by-field reconcile, audit mismatch rule,
      writes work/verify_result.json, work/stepb.json and (if the audit triggers) round-2 verify snippets
  python3 pipeline.py final --js <JobSearch copy> --work <dir> --out <dir>
      applies grades.json + verification, re-tiers, integrity asserts, writes the xlsx, digest.html,
      digest_subject.txt and updated state files into --out (copy those back to the JobSearch folder).
"""
import sys, os, re, json, glob, random, argparse, datetime, collections, html
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lib
import issues as ISS  # 2026-11-30: self-repair loop (catch -> propose -> approve -> apply)

VERSION = 'v2.2'  # 2026-11-30 gap fixes
BIGTECH = {'Amazon', 'Google', 'Meta'}
FEED_SRC = {'greenhouse', 'ashby', 'lever', 'smartrecruiters'}
# User preferences live in config (scanner_companies.json -> _settings), never in code. See examples/.
COMP_FLOOR = 0          # Tier 0 needs a top-of-band pay at or above this (_settings.comp_floor; 0 = no floor)
COMP_PREF = 0           # marks rows whose top of band reaches this (_settings.comp_preferred; 0 = off)
EXCLUDE_COMPANIES = []  # company names never shown, e.g. a current employer (_settings.exclude_companies)
DIRECT_COMPANIES = []   # companies read by custom direct-site snippets, for the Coverage tab (_settings.direct_companies)
def apply_settings(settings):
    """Load user preferences from _settings into module globals; returns the dict that is stored in stage1 meta."""
    global COMP_FLOOR, COMP_PREF, EXCLUDE_COMPANIES, DIRECT_COMPANIES
    s = settings or {}
    COMP_FLOOR = int(s.get('comp_floor') or 0); COMP_PREF = int(s.get('comp_preferred') or 0)
    EXCLUDE_COMPANIES = [c for c in (s.get('exclude_companies') or []) if c]
    DIRECT_COMPANIES = [c for c in (s.get('direct_companies') or []) if c]
    if s.get('location_order'):  # e.g. ["Remote", "CA", "NYC", "US-Other"]; buckets come from lib.bucket()
        BORDER.clear(); BORDER.update({b: i for i, b in enumerate(s['location_order'])})
    return dict(comp_floor=COMP_FLOOR, comp_preferred=COMP_PREF, exclude_companies=EXCLUDE_COMPANIES, direct_companies=DIRECT_COMPANIES, location_order=s.get('location_order'))
def comp_pref(top):
    return 1 if COMP_PREF and (top or 0) >= COMP_PREF else 0
JOBBOARD = {'dice', 'ziprecruiter'}  # 2026-11-19: Dice + ZipRecruiter connector rows (job-board helper); they lose dedupe to company/alert rows and need a Step B read to reach Tier 0-3 as verified

# ---------------------------------------------------------------- fit(), exactly as the runbook states it
KW = [('payment', 3), ('fintech', 3), ('growth', 2.5), ('marketplace', 2.5), ('trust', 2.5), ('risk', 2), ('fraud', 2), ('monetiz', 2), ('operations', 2), ('product ops', 2.5), ('billing', 2.5), ('checkout', 2.5), ('lending', 3), ('bank', 2), ('merchant', 2), ('commerce', 1.5), ('platform', 1), ('data', 1.2), ('wallet', 2.5), ('payout', 3), ('card', 2), ('credit', 2), ('compliance', 1.5), ('safety', 1.5), ('abuse', 1.5), ('activation', 2)]
LEADER = re.compile(r'principal|director|head of|\bvp\b|vice president|svp|executive director|senior manager|sr\.? manager|group product', re.I)
def fit(t, my=None, bigtech=False, lvl=''):
    t = (t or '').lower()
    hits = sorted([w for kw, w in KW if kw in t], reverse=True)
    dom = 0.0
    for i, w in enumerate(hits[:3]):
        dom += w * (1.0 if i == 0 else (0.5 if i == 1 else 0.25))
    v = 2.0 + min(dom, 6.0)
    if re.search(r'\bsenior\b|\bsr\b|\blead\b|\bstaff\b', t): v += 0.5
    if re.search(r'associate|intern|\bapm\b|chief of staff|communications|sourcing|accounting|quality|reliability|security\b', t): v -= 1.5
    if 'marketing' in t: v -= 1.2
    if bigtech: v += 1.0
    L = (lvl or '').lower()
    if L.startswith(('early', 'mid')): v += 0.5
    elif L.startswith(('advanced', 'director')): v -= 1.0
    if my is not None:
        if my <= 4: v += 1.5
        elif my >= 8: v -= 2.0
    if LEADER.search(t): v *= 0.55
    if my is not None and my >= 8: v *= 0.75
    return round(max(0.0, v), 1)

EARLY = re.compile(r'new grad|\bapm\b|associate product manager|rotational|accelerator|early[- ]career|university grad', re.I)
PAYSTATE = re.compile(r'california|, ?CA\b|new york|, ?NY\b|colorado|, ?CO\b|washington|, ?WA\b|seattle|bellevue|redmond|denver|san francisco|los angeles|nyc', re.I)
CLOSED = re.compile(r'no longer accepting applications|job is no longer available|position has been filled|this job has expired|job (posting )?not found|no longer (open|available)|this position is closed', re.I)
KNOCK = re.compile(r'crypto|blockchain|web3|digital asset|investment bank|consulting (firm|background|experience)|management consult|computer science degree|degree in computer science|BS in (CS|computer)|engineering background|software engineering experience|security clearance|clearance|cross[- ]border|platform infrastructure', re.I)

def jload(p, d=None):
    try: return json.load(open(p))
    except Exception: return d
def jsave(p, o): json.dump(o, open(p, 'w'), indent=1, ensure_ascii=False, default=str)
def norm(s): return re.sub(r'[^a-z0-9]+', ' ', (s or '').lower()).strip()
def ntitle(s):
    s = norm(s); s = re.sub(r'\b(sr|senior)\b', 'senior', s); return re.sub(r'\s+', ' ', s)

ALIAS = {'jp morgan chase': 'jpmorgan chase', 'jpmorgan': 'jpmorgan chase', 'jp morgan': 'jpmorgan chase', 'jpmorganchase': 'jpmorgan chase',
         'amex': 'american express', 'block square': 'block', 'square': 'block', 'meta platforms': 'meta', 'alphabet': 'google', 'amazon com': 'amazon'}
def canon(s):
    """2026-11-30: one name per company for dedupe ('JPMorgan Chase &amp; Co.' = 'JP Morgan Chase' = 'JPMorgan Chase'). Exact match only, never fuzzy."""
    s = norm(html.unescape(s or '').replace('&', ' '))
    s = re.sub(r'\b(inc|llc|ltd|corp|corporation|co|company|plc|n a|na|the|holdings)\b', ' ', s)
    s = re.sub(r'\s+', ' ', s).strip()
    return ALIAS.get(s, s)

def configured_companies(js):
    """Every company scanned directly (feeds, Workday, direct sites) - used by the missed-jobs (recall) report."""
    out = set(DIRECT_COMPANIES)
    for v in (jload(os.path.join(js, 'scanner_companies.json'), {}) or {}).values():
        if isinstance(v, list): out.update(e.get('co', '') for e in v if isinstance(e, dict))
    out.update(t.get('co', '') for t in (jload(os.path.join(js, 'workday_tenants.json'), {}) or {}).get('tenants', []))
    return {c for c in out if c}

def pdate(s):
    """Parse the date formats the sources use -> datetime.date or None."""
    if s is None or s == '': return None
    if isinstance(s, (int, float)): return datetime.datetime.utcfromtimestamp(s / (1000 if s > 1e11 else 1)).date()
    s = str(s).strip()
    m = re.match(r'(\d{4})-(\d{2})-(\d{2})', s)
    if m: return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    s2 = re.sub(r'\s+', ' ', s)
    for f in ('%B %d, %Y', '%b %d, %Y', '%d %B %Y', '%m/%d/%Y'):
        try: return datetime.datetime.strptime(s2, f).date()
        except Exception: pass
    return None

# ---------------------------------------------------------------- stage 1
def load_dumps(d):
    out = {}
    for f in sorted(glob.glob(os.path.join(d, '*.json'))):
        o = jload(f, {})
        if 'k' in o: out[o['k']] = o
    return out

def normalize(dumps, today, seen, granks):
    rows, stats = [], {}
    for k, d in dumps.items():
        if k.startswith('verify'): continue
        o = d.get('o', {})
        if k == 'feeds':
            for co, st in o.get('stats', {}).items():
                stats[co + '|' + str(st.get('feed'))] = dict(method=f"{st.get('feed')}", raw=st.get('raw', 0), cand=st.get('cand', 0), err=st.get('err'), pool_err=st.get('pool_err'))
        elif k == 'google':
            stats['Google'] = dict(method='direct/google', raw=o.get('stat', {}).get('raw', 0), cand=o.get('stat', {}).get('prod', 0), err=o.get('stat', {}).get('err'), extra=o.get('stat', {}).get('cards'))
        elif k == 'linkedin':
            pass
        else:
            st = o.get('stat', {})
            co = st.get('co') or k
            meth = ('workday' if k.startswith('wd_') else 'direct/' + k)
            stats[co] = dict(method=meth, raw=st.get('raw', st.get('tot', 0)), cand=st.get('prod', len(o.get('rows', []))), err=st.get('err') or o.get('err'), tot=st.get('tot', st.get('hits')), d30=st.get('d30'), cap=st.get('cap'), oldest=st.get('oldest'), pool_err=o.get('pool_err') or st.get('pool_err'))
        for r in o.get('rows', []):
            x = dict(src=r.get('src'), company=r.get('co') or '', title=(r.get('title') or '').strip(), loc=r.get('loc') or '', url=(r.get('url') or '').strip(),
                     jd=r.get('jd') or '', jd_src=r.get('jd_src') or ('none' if not r.get('jd') else 'list'), lvl=r.get('lvl') or '', extra={}, date_basis=r.get('date_basis') or '')
            if r.get('loc_detail'): x['loc'] = r['loc_detail'] if x['src'] in ('workday', 'intuit', 'meta') else (x['loc'] + '; ' + r['loc_detail'])
            if r.get('offices'): x['loc'] = x['loc'] + '; ' + r['offices']
            if x['src'] == 'workday' and not r.get('loc_detail'): x['loc'] = lib.wd_loc(r.get('loc'), r.get('path'))
            if r.get('jd_err'): x['extra']['jd_err'] = r['jd_err']
            if r.get('card'): x['extra']['card'] = r['card']
            src = x['src'] or ''
            age, bound, basis = None, False, x['date_basis']
            pd = None
            if src == 'workday':
                pd = pdate(r.get('start_date'))
                if pd: basis = 'Workday startDate'
                else:
                    a = lib.wd_age(r.get('posted_rel'))
                    if isinstance(a, int): age = a; basis = 'postedOn: ' + r.get('posted_rel', '')
            elif src == 'google':
                pass  # rank bracketing below
            elif src.startswith('alert:'):
                if r.get('closed'): x['extra']['closed'] = True
                a = lib.rel_age(r.get('posted_rel')) if r.get('posted_rel') else None
                if a is not None: age = a; basis = 'LinkedIn page: ' + r.get('posted_rel')
                else:
                    ed = pdate(r.get('email_date'))
                    if ed: age = (today - ed).days; bound = True; basis = 'alert email date (upper bound)'
                x['extra']['status'] = r.get('status')
                x['extra']['salary'] = r.get('salary')
            else:
                pd = pdate(r.get('posted'))
            if pd: age = (today - pd).days
            if src in FEED_SRC or src == 'themuse':
                fs = pdate(seen.get(x['url']))
                if fs and age is not None: age = max(age, (today - fs).days)
                if src == 'themuse' and (age is None or age <= 7):
                    age = None; basis = 'Muse publication_date resets on re-index (not re-read)'
            x.update(age=age, age_bound=bound, date_basis=basis, posted_date=pd.isoformat() if pd else None)
            rows.append(x)
    # Google rank bracketing
    prev = {k: v for k, v in granks.items() if not k.startswith('_')}
    prev_date = pdate(granks.get('_last_run'))
    bounds = dict(granks.get('_bounds', {}))
    g = dumps.get('google', {}).get('o', {})
    new_bounds = {}
    for q, ids in (g.get('ranks') or {}).items():
        old = set(prev.get(q, []))
        for i, gid in enumerate(ids):
            if gid in bounds or gid in new_bounds: continue
            below = ids[i + 1:]
            if gid not in old and prev_date and any(b in old for b in below):
                new_bounds[gid] = prev_date.isoformat()
    bounds.update(new_bounds)
    for x in rows:
        if x['src'] == 'google':
            gid = (re.search(r'results/(\d+)', x['url']) or [None, None])[1]
            b = pdate(bounds.get(gid))
            if b: x.update(age=(today - b).days, age_bound=True, date_basis=f'rank bracket: new since {b.isoformat()} run (upper bound)')
            else: x.update(age=None, date_basis='date unknown (Google publishes no date; no anchor)')
    return rows, stats, bounds, g.get('ranks') or {}

UNCLEAR = re.compile(r'remote|anywhere|nationwide|work from home|multiple locations|hybrid|north america|flexible', re.I)
def us_ok(x):
    u = lib.us(x['loc'])
    if u is None:
        if re.search(r'United States|\bUSA\b|\bU\.S\.(?=\W|$)|\bUS\b', x['loc'] + ' ' + (x['jd'] or '')[:4000]): return True, 'US (from JD text)'
        # 2026-11-30: a bare 'Remote' / 'Multiple Locations' row is kept for review (never Tier 0) instead of silently dropped
        if UNCLEAR.search(x['loc'] or '') and not lib.NONUS.search((x['jd'] or '')[:1500]): return True, 'location unclear (no country given) - check'
        return False, 'location not identifiable as US'
    return u, ''

def comp_for(x, overrides):
    o = overrides.get(x['url'])
    if o:
        return dict(top=o.get('max'), disp=o.get('label') or f"${o.get('max', 0)//1000}K max", src='override')
    early = bool(EARLY.search(x['title']))
    c = lib.comp(x['jd'], x['bucket'] == 'CA')
    if c:
        return dict(top=c['hi'], lo=c['lo'], disp=f"${c['lo']//1000}K-{c['hi']//1000}K", src='posted', used=c['used'])
    if early: return dict(top=None, disp='unknown', src='unknown')
    co, y, t = x['company'], x.get('min_yrs'), x['title'].lower()
    lvl = (x.get('lvl') or '').lower()
    if co in ('Google', 'Meta'):
        if (y is not None and y <= 3) or lvl.startswith('early'): return dict(top=260000, lo=190000, disp='$190K-260K TC (est.)', src='est.')
        return dict(top=350000, lo=250000, disp='$250K-350K TC (est.)', src='est.')
    if co == 'Amazon':
        if y is not None and y <= 4 and not re.search(r'senior|sr\.|principal', t): return dict(top=230000, lo=160000, disp='$160K-230K TC (est.)', src='est.')
        if re.search(r'senior|sr\.|principal', t): return dict(top=330000, lo=230000, disp='$230K-330K TC (est.)', src='est.')
        return dict(top=230000, lo=160000, disp='$160K-230K TC (est.)', src='est.')
    if re.search(r'senior|\bsr\b|staff|lead|principal', t): return dict(top=260000, lo=180000, disp='$180K-260K (est.)', src='est.')
    return dict(top=210000, lo=150000, disp='$150K-210K (est.)', src='est.')

def req_section(jd, n=800):
    m = lib.REQH.search(jd or '')
    if m: return (jd[m.start():m.start() + n]).strip()
    st = lib.statements(jd or '')
    return ' … '.join(s['ev'] for s in st)[:n]

BORDER = {'CA': 0, 'Remote': 1, 'NYC': 2, 'US-Other': 3}  # default rank order of location buckets; _settings.location_order overrides it
GORDER = {'A': 0, 'B': 1, 'C': 2, 'D': 3, '': 4, None: 4}

def assign_tier(x, thr):
    a, f, y = x['age'], x['fit'], x.get('min_yrs')
    yok = y is None or y <= 4
    known = a is not None
    if known and a <= 3 and f >= thr and yok and x['conf'] != 'low' and not x.get('knockout') and not x['lead'] and (x['comp'].get('top') or 0) >= COMP_FLOOR and not x['extra'].get('loc_unclear'):
        return 0
    if x['company'] in BIGTECH and known and a <= 30 and yok and not x['lead'] and f >= thr: return 1
    if known and a <= 3 and f >= thr: return 2
    if known and a <= 7 and f >= thr: return 3
    if known and a <= 7: return 4
    if (not known) or a <= 30: return 5
    return 6

def src_status(st, final, prev_raw):
    """2026-11-30: one honest label per source: failed / empty / partial / ok / ok (no matches).
    A board that lists 0 jobs two runs in a row, or drops to 0 from a normal count, is 'failed', not 'zero'."""
    if not st: return 'failed', 'no data in dump (not fetched)'
    if st.get('err'): return 'failed', str(st['err'])
    raw = st.get('raw') or 0
    if raw == 0:
        if prev_raw == 0: return 'failed', 'board listed 0 jobs two runs in a row - check the slug / endpoint'
        if isinstance(prev_raw, (int, float)) and prev_raw >= 3: return 'failed', f'went to 0 jobs (was {prev_raw}) - likely an outage or changed endpoint'
        return 'empty', 'board listed 0 jobs'
    part = []
    if st.get('pool_err'): part.append(f"{st['pool_err']} page fetches failed")
    jm = st.get('jd_missing') or 0
    if jm >= max(3, 0.1 * (st.get('cand') or 0)): part.append(f"{jm} job descriptions not read")  # small misses are noise, not a partial source
    if st.get('cap'): part.append('stopped at its paging limit')
    if part: return 'partial', '; '.join(part)
    return ('ok' if final else 'ok (no matching roles)'), ''

def check_tier0(x, thr):
    """Independent re-check of every Tier 0 condition (Phase 5.4)."""
    errs = []
    if x['age'] is None or x['age'] > 3: errs.append('age')
    if x['fit'] < thr: errs.append('fit')
    if x.get('min_yrs') is not None and x['min_yrs'] > 4: errs.append('years')
    if x['conf'] == 'low': errs.append('confidence')
    if x.get('knockout'): errs.append('knockout')
    if LEADER.search(x['title']): errs.append('leadership')
    if not x['comp'].get('top') or x['comp']['top'] < COMP_FLOOR: errs.append('comp')
    if x['extra'].get('loc_unclear'): errs.append('location unclear')
    return errs

def score_rows(rows, today, thr, overrides, cache, counts):
    out = []
    for x in rows:
        jd = x['jd'] or x['extra'].get('card', '')
        low = (not x['jd']) or len(x['jd']) < 500
        y = lib.years(jd, low)
        st = lib.statements(jd)
        nums = [s['n'] for s in st if s['subj'] != 'tool']
        x['old_rule'] = min(nums) if nums else None
        x['min_yrs'] = y['min_yrs']; x['yl'] = y['label']; x['ybasis'] = y['basis']; x['yev'] = y['evidence']; x['conf'] = y['confidence']
        if x['min_yrs'] == 5: x['yl'] = x['yl'].replace('5', '5 stretch', 1) if x['yl'].startswith('5') else x['yl']
        x['bucket'] = lib.bucket(x['loc'])
        x['early'] = bool(EARLY.search(x['title']))
        x['lead'] = bool(LEADER.search(x['title']))
        x['comp'] = comp_for(x, overrides)
        x['yrs_parser'] = x['min_yrs']; x['comp_parser_top'] = x['comp'].get('top') if x['comp'].get('src') == 'posted' else None  # what the CODE read, for the self-repair check
        x['comp_pref'] = comp_pref(x['comp'].get('top'))
        pm = 1.2 if 'marketing' in x['title'].lower() else 0
        x['fit'] = fit(x['title'], x['min_yrs'], x['company'] in BIGTECH, x.get('lvl'))
        x['pmm'] = bool(pm)
        x['knock_hint'] = sorted(set(m.group(0).lower() for m in KNOCK.finditer(req_section(x['jd'], 1500))))
        cache[x['url']] = dict(min_yrs=x['min_yrs'], label=x['yl'], basis=x['ybasis'], evidence=x['yev'], confidence=x['conf'],
                               comp=x['comp'].get('disp'), parser_version=VERSION, fetched_on=today.isoformat())
        if x['min_yrs'] is not None and x['min_yrs'] >= 6:
            counts['dropped_6plus'] += 1
            if x['old_rule'] is not None and x['old_rule'] < 6: counts['newly_dropped_vs_old_rule'] += 1
            continue
        if x['age'] is not None and x['age'] > 90: counts['older_90'] += 1; continue
        if x['age'] is not None and x['age'] > 30 and x['fit'] < thr: counts['older_lowfit_filtered'] += 1; continue
        out.append(x)
    return out

def tier_all(rows, thr):
    for x in rows:
        x['tier'] = assign_tier(x, thr)
        # departures caused by a real 5-year minimum
        if x['tier'] != 0 and x.get('min_yrs') == 5:
            y = dict(x); y['min_yrs'] = 4
            x['t0_if_5_ok'] = assign_tier(y, thr) == 0
    def key(x):
        b = BORDER.get(x['bucket'], 3); a = x['age'] if x['age'] is not None else 999
        if x['tier'] == 0: return (0, -x['comp_pref'], GORDER.get((x.get('grade') or '')[:1], 4), -x['fit'], a, b)
        return (x['tier'], -x['fit'], a, b)
    rows.sort(key=key)
    for i, x in enumerate(rows, 1): x['rank'] = i

# ---------------------------------------------------------------- verification snippets
VKIND = {'greenhouse': 'gh', 'ashby': 'ashby', 'lever': 'lever', 'smartrecruiters': 'sr', 'workday': 'wd'}
# Custom direct-site sources can be added here with a matching branch in js/50_verify.js (e.g. 'ld' = read the page's JSON-LD).
API_CLOSE = {'gh', 'lever', 'sr', 'wd', 'ashby'}  # sources whose API says outright when a job is gone

def vgroup(x, cfgs):
    s = x['src']
    if s.startswith('alert:'): return (None, None, None)  # alert-sourced rows have no API re-read here; they go to the Step B full-read list
    k = VKIND.get(s)
    if not k: return (None, None, None)
    if k in ('gh', 'ashby', 'lever', 'sr'): return ('ats', 'https://example.com', k)  # the ATS APIs allow CORS from any origin
    if k == 'wd':
        host = x['url'].split('/')[2]; site = x['url'].split('/')[3]
        return ('wd_' + host.split('.')[0], f'https://{host}/{site}', k)
    return (None, None, None)

def vitem(x):
    u = x['url']; s = x['src']; a = {}
    if s == 'greenhouse':
        m = re.search(r'greenhouse\.io/([^/]+)/jobs/(\d+)', u); a = dict(slug=m.group(1), id=m.group(2))
    elif s == 'ashby':
        m = re.search(r'ashbyhq\.com/([^/]+)/([0-9a-f-]+)', u); a = dict(slug=m.group(1) if m else '', id=m.group(2) if m else '')
    elif s == 'lever':
        m = re.search(r'lever\.co/([^/]+)/([0-9a-f-]+)', u); a = dict(slug=m.group(1) if m else '', id=m.group(2) if m else '')
    elif s == 'smartrecruiters':
        m = re.search(r'smartrecruiters\.com/([^/]+)/(\d+)', u); a = dict(slug=m.group(1) if m else '', id=m.group(2) if m else '')
    elif s == 'workday':
        p = u.split('/'); a = dict(sub=p[2].split('.')[0], site=p[3], path='/' + '/'.join(p[4:]))
    elif s in ('microsoft', 'paypal'):
        a = dict(id=re.search(r'(?:pid=|job/)(\d+)', u).group(1), domain=s + '.com')
    elif s in ('jpmc', 'amex'):
        a = dict(id=re.search(r'job/(\d+)', u).group(1), site='CX_1001' if s == 'jpmc' else 'CX_1')
    elif s in ('ebay', 'cisco', 'rocket'):
        a = dict(id=u.rstrip('/').split('/')[-1], lang='en_global' if s == 'cisco' else 'en_us', country='global' if s == 'cisco' else 'us')
    elif s == 'walmart':
        a = dict(id=u.rstrip('/').split('/')[-1])
    elif s == 'netflix':
        a = dict(id=u.rstrip('/').split('/')[-1])
    elif s == 'meta':
        a = dict(id=re.search(r'jobs/(\d+)', u).group(1))
    elif s == 'uber':
        a = dict(id=re.search(r'jobs/(\d+)', u).group(1))
    elif s == 'snap':
        a = dict(id=u.split('id=')[1])
    elif s.startswith('alert:'):
        a = dict(id=re.search(r'view/(\d+)', u).group(1))
    return dict(u=u, a=a)

def write_verify_snippets(work, groups, tag):
    gen = os.path.join(work, 'gen'); os.makedirs(gen, exist_ok=True)
    pre = '\n'.join(l for l in open(os.path.join(HERE, 'js', '00_prelude.js')).read().splitlines() if not l.strip().startswith('//'))
    tpl = '\n'.join(l for l in open(os.path.join(HERE, 'js', '50_verify.js')).read().splitlines() if not l.startswith('//'))
    plan = []
    for g, (origin, kind, items) in sorted(groups.items()):
        # chunk large groups so each call stays well under the timeout
        size = 25 if kind == 'li' else 60
        for ci in range(0, len(items), size):
            part = items[ci:ci + size]
            name = f'verify{tag}_{g}_{ci // size}'
            keep = []
            kinds = set(it.get('k') or kind for it in part)
            for l in tpl.splitlines():
                m = re.match(r"if\(K=='(\w+)'(\|\|K=='(\w+)')?\)", l)
                kinds = set(it.get('k') or kind for it in part)
                if m and not (kinds & {m.group(1), m.group(3)}): continue
                keep.append(l)
            body = '\n'.join(keep)
            for helper, need in (('const LD=', bool(kinds & {'html', 'ld'})),):
                if not need: body = '\n'.join(l for l in body.splitlines() if not l.startswith(helper))
            body = body.replace('/*KEY*/', json.dumps(name)).replace('/*KIND*/', json.dumps(kind)).replace('/*LIST*/', json.dumps(part, separators=(',', ':')))
            fn = os.path.join(gen, name + '.js'); open(fn, 'w').write(pre + '\n' + body)
            plan.append(dict(snippet=os.path.basename(fn), origin=origin, kind=kind, n=len(part)))
    jsave(os.path.join(work, f'verify_plan{tag}.json'), plan)
    return plan

# ---------------------------------------------------------------- already-applied roles (added 2026-11-19 at the user's request)
def load_applied(js, work):
    """applied_jobs.json (state) + work/applied.tsv (this run's Gmail helper: date, company, role, linkedin_job_id)."""
    A = jload(os.path.join(js, 'applied_jobs.json'), {}) or {}
    for k in ('linkedin_ids', 'titles', 'companies'): A.setdefault(k, {})
    p = os.path.join(work, 'applied.tsv')
    if os.path.exists(p):
        for l in open(p):
            r = [c.strip() for c in l.rstrip('\n').split('\t')]
            if not r or not re.match(r'\d{4}-\d{2}-\d{2}', r[0]): continue
            d = r[0][:10]; co = r[1] if len(r) > 1 else ''; role = r[2] if len(r) > 2 else ''; jid = r[3] if len(r) > 3 else ''
            if re.fullmatch(r'\d{6,12}', jid): A['linkedin_ids'].setdefault(jid, d)
            if co:
                k = norm(co); c = A['companies'].setdefault(k, dict(name=co, applied=0, last=d))
                c['applied'] += 1; c['last'] = max(c['last'], d)
                if role:
                    tk = k + '|' + ntitle(role)
                    if tk not in A['titles'] or d > A['titles'][tk]['date']: A['titles'][tk] = dict(date=d, company=co, role=role, status='applied')
    return A

def applied_match(x, A):
    """-> (note, moved). LinkedIn id or company+normalized title = already applied (row moves to the Already Applied tab); company only = a note."""
    m = re.search(r'linkedin\.com/jobs/view/(\d+)', x['url'])
    if m and m.group(1) in A['linkedin_ids']: return ('applied ' + A['linkedin_ids'][m.group(1)] + ' (LinkedIn confirmation)', True)
    t = A['titles'].get(norm(x['company']) + '|' + ntitle(x['title']))
    if t: return (f"applied {t['date']} ({t.get('status', 'applied')})", True)
    c = A['companies'].get(norm(x['company']))
    if c: return (f"you applied to {c['name']} before ({c['applied']} application(s), last {c['last']}; not this role)", False)
    return (None, False)

def cmd_stage1(a):
    today = pdate(a.today) if a.today else datetime.date.today()
    js = a.js
    sc = jload(os.path.join(js, 'scanner_companies.json'), {})
    thr = float(sc.get('_settings', {}).get('fit_threshold', 5.0))
    settings = apply_settings(sc.get('_settings', {}))
    seen = jload(os.path.join(js, 'seen_jobs.json'), {})
    granks = jload(os.path.join(js, 'google_ranks.json'), {})
    overrides = jload(os.path.join(js, 'comp_overrides.json'), {}).get('overrides', {})
    seen_titles = jload(os.path.join(js, 'seen_titles.json'), {})
    dumps = load_dumps(a.dumps)
    if not dumps: sys.exit('no dumps found in ' + a.dumps)
    rows, stats, bounds, ranks = normalize(dumps, today, seen, granks)
    # 2026-11-30: rows whose job description was never read (time budget / error) mark their source 'partial' in Coverage
    for co, n in collections.Counter(x['company'] for x in rows if x['extra'].get('jd_err') or (x['src'] != 'google' and x['src'] not in JOBBOARD and not x['jd'] and not x['src'].startswith('alert:'))).items():
        for k, v in stats.items():
            if k == co or k.startswith(co + '|'): v['jd_missing'] = n
    counts = collections.Counter()
    counts['normalized'] = len(rows)
    all_urls = sorted(set(x['url'] for x in rows if x['url']))
    # alert-only rows: drop closed / unreadable (never invent fields)
    keep = []
    for x in rows:
        if x['src'].startswith('alert:'):
            if x['extra'].get('closed'): counts['alert_closed'] += 1; continue
            if not x['title'] or not x['company']: counts['alert_unreadable'] += 1; continue
            if x['extra'].get('salary'): x['jd'] += '\nSalary: ' + x['extra']['salary']
        if any(canon(c) == canon(x['company']) for c in EXCLUDE_COMPANIES): counts['excluded_company'] += 1; continue
        if not lib.tf(x['title']): counts['title_filtered'] += 1; continue
        ok, why = us_ok(x)
        if not ok: counts['non_us'] += 1; continue
        if why: x['extra']['us_note'] = why
        if why.startswith('location unclear'): x['extra']['loc_unclear'] = True
        if not x['url']: counts['no_url'] += 1; continue
        keep.append(x)
    rows = keep
    # dedupe: url, then company+title+city (feed/direct beats alert)
    by_url = {}
    for x in rows:
        if x['url'] in by_url: counts['dup_url'] += 1; continue
        by_url[x['url']] = x
    rows = list(by_url.values())
    pri = lambda x: (2 if x['src'] in JOBBOARD else (1 if x['src'].startswith('alert:') else 0), x['src'] == 'themuse')
    groups = collections.defaultdict(list)
    for x in rows:
        city = norm(re.split(r'[;,|]', x['loc'])[0]) if x['loc'] else ''
        groups[(canon(x['company']), ntitle(x['title']), city)].append(x)
    rows = []
    for k, g in groups.items():
        g.sort(key=pri); best = g[0]
        # 2026-11-30: two postings from the SAME source are different jobs (e.g. two Wells Fargo reqs) - keep both
        rows.extend(y for y in g[1:] if y['src'] == best['src'])
        others = [y for y in g[1:] if y['src'] != best['src']]
        if others:
            counts['dup_cross_source'] += len(others)
            best['extra']['also_in'] = sorted(set(y['src'] for y in others))
        rows.append(best)
    # 2026-11-19: a job-board row (Dice/ZipRecruiter) is dropped when any company/alert row has the same company + title, whatever the city wording
    # 2026-11-30: the same rule now covers LinkedIn alert rows vs company rows (city wording differs between the two),
    # the company row keeps the OLDER date (a LinkedIn repost date can't push an old role into Tier 0), and alert/job-board
    # rows at companies we scan directly that the direct scan did NOT return are listed as recall gaps.
    company_rows, own = {}, {}
    for x in rows:
        k = canon(x['company']) + '|' + ntitle(x['title'])
        if x['src'] not in JOBBOARD and not x['src'].startswith('alert:'): company_rows.setdefault(k, x)
        if x['src'] not in JOBBOARD: own.setdefault(k, x)
    configured = set(canon(c) for c in configured_companies(js))
    keep, recall = [], []
    for x in rows:
        k = canon(x['company']) + '|' + ntitle(x['title'])
        o = company_rows.get(k) if x['src'].startswith('alert:') else (own.get(k) if x['src'] in JOBBOARD else None)
        if o is not None and o is not x:
            counts['dup_jobboard' if x['src'] in JOBBOARD else 'dup_alert'] += 1
            o['extra']['also_in'] = sorted(set(o['extra'].get('also_in', []) + [x['src']]))
            continue
        if (x['src'].startswith('alert:') or x['src'] in JOBBOARD) and canon(x['company']) in configured:
            recall.append(dict(company=x['company'], title=x['title'], found_by=x['src'], url=x['url']))
        keep.append(x)
    rows = keep; counts['missed_by_direct_scan'] = len(recall)
    # repost detection (same company + normalized title, different url, first seen > 14 days ago)
    # 2026-11-30: a repost only when the OLD posting is gone from this run and was still live within the last 14 days
    # (it closed and the same job reopened). Otherwise it is a separate job with a common title ('Senior Product Manager')
    # and keeps its own date. Older entries with no last_seen only get a 'possible repost' note (shown in Needs Review).
    live_urls = set(all_urls)
    for x in rows:
        k = norm(x['company']) + '|' + ntitle(x['title'])
        prev = seen_titles.get(k)
        if prev and prev.get('url') != x['url'] and prev.get('url') not in live_urls:
            fs = pdate(prev.get('first_seen')); ls = pdate(prev.get('last_seen'))
            if fs and (today - fs).days > 14:
                if ls and (today - ls).days <= 14:
                    x['extra']['repost'] = f"repost (first seen {(today - fs).days} days ago)"
                    if x['age'] is None or x['age'] < (today - fs).days: x['age'] = (today - fs).days; x['date_basis'] += '; repost - older age used'
                elif not ls:
                    x['extra']['repost'] = f"possible repost (same title first seen {(today - fs).days} days ago; own date kept)"
    cache = jload(os.path.join(js, 'minyrs_cache.json'), {})
    if not isinstance(cache, dict): cache = {}
    rows = score_rows(rows, today, thr, overrides, cache, counts)
    # already-applied roles leave the ranked list (no grading/verification spent on them)
    A = load_applied(js, a.work); applied = []; keep = []
    for x in rows:
        why, moved = applied_match(x, A)
        if moved: x['applied'] = why; applied.append(x); continue
        if why: x['extra']['applied_co'] = why
        keep.append(x)
    rows = keep; counts['already_applied'] = len(applied)
    tier_all(rows, thr)
    for x in rows: x['first_seen'] = seen.get(x['url']) or today.isoformat(); x['tier_stage1'] = x['tier']
    # grade queue (Tier 0-3)
    gq = [dict(url=x['url'], tier=x['tier'], company=x['company'], title=x['title'], loc=x['loc'][:80], min_yrs=x['yl'], fit=x['fit'],
               knock_hints=x['knock_hint'], required=req_section(x['jd'])) for x in rows if x['tier'] <= 3]
    jsave(os.path.join(a.work, 'grade_queue.json'), gq)
    # verification: every Tier 0-3 row + random audit sample of 10 Tier 4-5 rows with a readable source
    rnd = random.Random(today.toordinal())
    top = [x for x in rows if x['tier'] <= 3]
    pool = [x for x in rows if x['tier'] in (4, 5) and vgroup(x, None)[0]]
    sample = rnd.sample(pool, min(10, len(pool)))
    for x in sample: x['audit'] = True
    vg = {}
    for x in top + sample:
        g, origin, kind = vgroup(x, None)
        if not g: x['verified'] = False; x['vnote'] = 'no live read method for this source (' + x['src'] + ')'; continue
        it = vitem(x); it['k'] = kind
        vg.setdefault(g, (origin, kind, []))[2].append(it)
    plan = write_verify_snippets(a.work, vg, '')
    alert_stats = jload(os.path.join(a.work, 'alert_stats.json'), {}) or {}
    stats_out = dict(today=today.isoformat(), thr=thr, settings=settings, counts=counts, source_stats=stats, n_rows=len(rows), all_urls=all_urls, alert_stats=alert_stats, recall_gaps=recall,
                     tiers=collections.Counter(x['tier'] for x in rows), google_bounds=bounds, google_ranks=ranks)
    jsave(os.path.join(a.work, 'stage1.json'), dict(meta=stats_out, rows=rows, applied=applied))
    jsave(os.path.join(a.work, 'minyrs_cache.new.json'), cache)
    print(json.dumps(dict(rows=len(rows), tiers=dict(sorted(stats_out['tiers'].items())), counts=counts), default=str))
    print('grade queue:', len(gq), '-> write work/grades.json as {url: {"grade": "A-D", "reason": "...", "knockout": false}}')
    print('verify plan:', len(plan), 'snippets (navigate to origin, paste snippet, get_page_text):')
    for p in plan: print('  ', p['snippet'], '@', p['origin'], f"({p['n']} rows)")
    errs = [f"{k}: {v.get('err')}" for k, v in stats.items() if v.get('err')]
    if errs: print('SOURCE ERRORS:', '; '.join(errs))

# ---------------------------------------------------------------- verify
def cmd_verify(a):
    S = jload(os.path.join(a.work, 'stage1.json'))
    rows = S['rows']; today = pdate(S['meta']['today']); thr = S['meta']['thr']; apply_settings(S['meta'].get('settings'))
    byurl = {x['url']: x for x in rows}
    live = {}
    for f in glob.glob(os.path.join(a.dumps, 'verify*.json')):
        for r in jload(f, {}).get('o', {}).get('rows', []): live[r['u']] = r
    res = jload(os.path.join(a.work, 'verify_result.json'), {'log': [], 'stepb': []})
    # 2026-11-30: failed reads are not 'done', so a re-run snippet (e.g. 'time budget - rerun') gets processed
    res['log'] = [l for l in res['log'] if not l.get('fetch_error') or l['url'] not in live]
    done = set(l['url'] for l in res['log'])
    counts_v = collections.Counter()
    mism_src = collections.Counter(); audit_n = 0; audit_mis = 0; top_n = 0; top_mis = 0
    for u, L in live.items():
        x = byurl.get(u)
        if not x or u in done: continue
        entry = dict(url=u, tier=x['tier'], company=x['company'], title=x['title'], src=x['src'], audit=bool(x.get('audit')), changes=[])
        txt = L.get('text') or ''
        st = L.get('status') or 0
        ok_http = 200 <= st < 300
        closed_text = bool(CLOSED.search(txt[:3000] + ' ' + txt[-1500:]))
        # 2026-11-30: 'closed' only on a real signal - HTTP 404/410, closed wording, or an API flag on a page that loaded.
        # A page-layout miss (no JSON-LD / anchor) on a 200 is a read failure, not a closure.
        closed = st in (404, 410) or closed_text or (L.get('closed') and ok_http and VKIND.get(x['src']) in API_CLOSE)
        if not closed and (L.get('err') or not ok_http or len(txt) < 200):
            why = L.get('err') or (f'HTTP {st}' if not ok_http else 'page read too short / layout changed')
            entry['how'] = 'fetch error: ' + why; entry['fetch_error'] = True
            x['verified'] = False; x['vnote'] = 'live re-read failed (' + why + ') - not verified'
            res['log'].append(entry); counts_v['fetch_errors'] += 1; continue
        if closed:
            entry['changes'].append('closed'); x['closed'] = True
        else:
            low = len(txt) < 500
            y = lib.years(txt, low)
            ca = lib.bucket(L.get('loc') or x['loc']) == 'CA'
            c = lib.comp(txt, ca)
            if (y['min_yrs'] != x.get('min_yrs')) and not (low and y['min_yrs'] is None):
                entry['changes'].append(f"years {x['yl']} -> {y['label']} ({y['evidence']})")
                x['yrs_parser'] = y['min_yrs']
                x['min_yrs'] = y['min_yrs']; x['yl'] = y['label'] if y['min_yrs'] != 5 else y['label'].replace('5', '5 stretch', 1); x['yev'] = y['evidence']; x['conf'] = y['confidence']; x['ybasis'] = y['basis']
            if c and x['comp'].get('src') != 'override' and (x['comp'].get('src') != 'posted' or abs((x['comp'].get('top') or 0) - c['hi']) > 0.05 * c['hi']):
                entry['changes'].append(f"comp {x['comp'].get('disp')} -> ${c['lo']//1000}K-{c['hi']//1000}K")
                x['comp'] = dict(top=c['hi'], lo=c['lo'], disp=f"${c['lo']//1000}K-{c['hi']//1000}K", src='posted', used=c['used'])
                x['comp_parser_top'] = c['hi']
                x['comp_pref'] = comp_pref(c['hi'])
            lp = pdate(L.get('posted'))
            la = (today - lp).days if lp else (lib.rel_age(L.get('posted_rel')) if L.get('posted_rel') else None)
            if la is not None:
                if x['age'] is None or la > x['age']:
                    entry['changes'].append(f"date {x['age']}d -> {la}d"); x['age'] = la; x['age_bound'] = False; x['date_basis'] = 'live page'
            if L.get('title') and ntitle(L['title']) != ntitle(x['title']):
                entry['changes'].append(f"title -> {L['title']}"); x['title'] = L['title']
                # 2026-11-30: refresh every title-based field so tiering and the Tier 0 check agree
                x['lead'] = bool(LEADER.search(x['title'])); x['early'] = bool(EARLY.search(x['title'])); x['pmm'] = 'marketing' in x['title'].lower()
                if not lib.tf(x['title']): entry['changes'].append('new title is not a PM role -> drop'); x['closed'] = True
            if L.get('loc') and norm(L['loc']) != norm(x['loc']):
                ok, _ = us_ok(dict(loc=L['loc'], jd=txt))
                if not ok: entry['changes'].append('location non-US -> drop'); x['closed'] = True
                else: x['loc'] = L['loc']; x['bucket'] = lib.bucket(L['loc'])
            # Step B triggers (Tier 0-3 only)
            why = []
            if x['tier'] <= 3:
                if y['confidence'] == 'low' or (y['min_yrs'] is None and len(txt) > 1500 and not y['label'].startswith('unstated (pref')): why.append('no years found on a long page' if not low else 'low confidence')
                if y['confidence'] == 'medium': why.append('conflicting year statements: ' + y['label'])
                if not c and PAYSTATE.search(x['loc']) and x['comp'].get('src') != 'override' and re.search(r'\$\s?\d', txt): why.append('pay-state role: page shows $ figures but no range was parsed')
            if why: res['stepb'].append(dict(url=u, tier=x['tier'], company=x['company'], title=x['title'], why=why))
        x['verified'] = True; x['vhow'] = L.get('how') or 'live read'; x['vcorr'] = entry['changes']
        entry['how'] = x['vhow']
        res['log'].append(entry)
        material = [c for c in entry['changes'] if not c.startswith('title')]
        if x.get('audit'):
            audit_n += 1; audit_mis += bool(material)
        elif x['tier'] <= 3:
            top_n += 1; top_mis += bool(material)
        if material: mism_src[x['src']] += 1
    res.setdefault('rounds', []).append(dict(round=a.round, top=[top_n, top_mis], audit=[audit_n, audit_mis], mismatch_sources=dict(mism_src), fetch_errors=counts_v['fetch_errors']))
    # v2.1 audit rule: extend only the mismatching sources' Tier 4 rows
    extend = []
    if a.round == 1:
        trig = (top_n and top_mis / top_n > 0.10) or audit_mis >= 2
        if trig:
            srcs = set(mism_src)
            ext = [x for x in rows if x['tier'] == 4 and not x.get('verified') and not x.get('closed') and x['src'] in srcs]
            vg = {}
            for x in ext:
                g, origin, kind = vgroup(x, None)
                if g:
                    it = vitem(x); it['k'] = kind
                    vg.setdefault(g, (origin, kind, []))[2].append(it)
            plan = write_verify_snippets(a.work, vg, '2')
            extend = plan
            res['extension'] = dict(triggered=True, sources=sorted(srcs), rows=len(ext), reason=f"top {top_mis}/{top_n}, audit {audit_mis}/{audit_n}")
        else:
            res['extension'] = dict(triggered=False, reason=f"top {top_mis}/{top_n}, audit {audit_mis}/{audit_n}")
    # dedupe stepb list
    seenb = set(); sb = []
    for s in res['stepb']:
        if s['url'] in seenb: continue
        seenb.add(s['url']); sb.append(s)
    res['stepb'] = sb
    for x in rows:
        if x['tier'] <= 3 and x['src'] in JOBBOARD and not x.get('verified') and x['url'] not in set(s['url'] for s in res['stepb']):
            res['stepb'].append(dict(url=x['url'], tier=x['tier'], company=x['company'], title=x['title'], why=['job-board row (no API re-read): open the posting (follow it to the employer page when there is one), read it, record in stepb_done.json']))
            print('  T%d %s | %s | job-board row: Step B read required | %s' % (x['tier'], x['company'], x['title'][:60], x['url']))
    jsave(os.path.join(a.work, 'verify_result.json'), res)
    jsave(os.path.join(a.work, 'stage1.json'), S)
    print(json.dumps(res['rounds'][-1]), 'extension:', res.get('extension'))
    print('Step B (read with get_page_text, then record in work/stepb_done.json):', len(res['stepb']))
    for s in res['stepb'][:40]: print('  T%d %s | %s | %s | %s' % (s['tier'], s['company'], s['title'][:60], '; '.join(s['why']), s['url']))
    if extend:
        print('ROUND 2 verify snippets:')
        for p in extend: print('  ', p['snippet'], '@', p['origin'], f"({p['n']} rows)")
    unver = [x for x in rows if x['tier'] <= 3 and not x.get('verified')]
    print('Tier 0-3 not yet verified:', len(unver))

# ---------------------------------------------------------------- final
def cmd_final(a):
    S = jload(os.path.join(a.work, 'stage1.json'))
    meta, rows = S['meta'], S['rows']
    applied = S.get('applied', []) or []
    today = pdate(meta['today']); thr = meta['thr']; js = a.js; apply_settings(meta.get('settings'))
    os.makedirs(a.out, exist_ok=True)
    grades = jload(os.path.join(a.work, 'grades.json'), {}) or {}
    stepb = jload(os.path.join(a.work, 'stepb_done.json'), {}) or {}
    vres = jload(os.path.join(a.work, 'verify_result.json'), {'log': [], 'stepb': []})
    counts = collections.Counter(meta['counts'])
    extra = jload(os.path.join(a.work, 'notes.json'), {}) or {}
    meta['extra_notes'] = meta.get('extra_notes', []) + extra.get('extra_notes', [])
    meta['digest_notes'] = meta.get('digest_notes', []) + extra.get('digest_notes', [])
    # Step B results from Claude's full reads: {url: {"min_yrs": n|null, "label": "...", "evidence": "...", "comp": "lo-hi"|null, "closed": bool, "note": "..."}}
    for u, s in stepb.items():
        x = next((r for r in rows if r['url'] == u), None)
        if not x: continue
        x['escalated'] = True; x['vnote'] = (x.get('vnote', '') + ' full read: ' + (s.get('note') or '')).strip()
        if s.get('closed'): x['closed'] = True
        elif x['src'] in JOBBOARD: x['verified'] = True; x['vhow'] = 'full read (Step B, job-board row)'
        if 'min_yrs' in s and s['min_yrs'] != x.get('min_yrs'):
            x.setdefault('vcorr', []).append(f"years {x['yl']} -> {s.get('label') or s['min_yrs']} (full read)")
            x['min_yrs'] = s['min_yrs']; x['yl'] = s.get('label') or str(s['min_yrs']); x['yev'] = s.get('evidence', x.get('yev')); x['conf'] = 'high'
        if s.get('comp_disp'):
            # 2026-10-30: a posted range in a non-USD currency (e.g. CAD) is shown as posted, but is not converted or counted toward the USD comp floor (COMP_FLOOR)
            x['comp'] = dict(top=s.get('comp_top_usd') or 0, lo=0, disp=s['comp_disp'], src='posted'); x['comp_pref'] = 0
        elif s.get('comp'):
            r = lib.parse_range(str(s['comp']))  # 2026-11-30: '$185K', 'up to 210k', '150.5K-200K' no longer crash or misread
            if r:
                lo, hi = r
                x['comp'] = dict(top=hi, lo=lo, disp=(f"${lo//1000}K-{hi//1000}K" if lo != hi else f"up to ${hi//1000}K"), src='posted'); x['comp_pref'] = comp_pref(hi)
            else: x['vnote'] = (x.get('vnote', '') + f" (Step B comp '{s['comp']}' not understood - kept first-pass comp)").strip()
    n_closed = sum(1 for x in rows if x.get('closed'))
    rows = [x for x in rows if not x.get('closed')]
    out = []
    for x in rows:
        if x.get('min_yrs') is not None and x['min_yrs'] >= 6: counts['dropped_6plus_after_verify'] += 1; continue
        if x['age'] is not None and x['age'] > 30 and x['fit'] < thr: continue
        out.append(x)
    rows = out
    for x in rows:
        g = grades.get(x['url'])
        if g:
            x['grade'] = (g.get('grade') or '')[:1].upper(); x['rm'] = f"{x['grade']} - {g.get('reason', '')}".strip(' -'); x['knockout'] = bool(g.get('knockout'))
        x['fit'] = fit(x['title'], x.get('min_yrs'), x['company'] in BIGTECH, x.get('lvl'))
    tier_all(rows, thr)
    # newly promoted rows into Tier 0-3 that were never graded/verified are flagged (not silently shipped)
    for x in rows:
        if x['tier'] <= 3 and not x.get('verified') and not x.get('vnote') and x.get('tier_stage1', 9) > 3 and not x.get('audit'): x['vnote'] = 'moved into Tier 0-3 after verification (from Tier %s); not re-read' % x.get('tier_stage1')
        if x['tier'] <= 3 and x['url'] not in grades and not x.get('rm'): x['rm'] = '(not graded)'
    for x in applied:
        x['tier'] = assign_tier(x, thr); x['rank'] = ''; x['vnote'] = 'not re-verified (already applied)'
    applied.sort(key=lambda x: (x['tier'], x['age'] if x['age'] is not None else 999))
    if applied: meta['digest_notes'] = meta.get('digest_notes', []) + [f"{len(applied)} roles you already applied to were moved to the 'Already Applied' tab (matched on LinkedIn job id or company + title)."]
    # ---- integrity asserts (5.4)
    A = []
    urls = [x['url'] for x in rows]
    A.append(('no duplicate URLs', len(urls) == len(set(urls))))
    A.append(('every row has company, title, url', all(x['company'] and x['title'] and x['url'] for x in rows)))
    A.append(('no row has min_yrs >= 6', all(x.get('min_yrs') is None or x['min_yrs'] < 6 for x in rows)))
    A.append(('no non-US location', all(us_ok(x)[0] for x in rows)))
    A.append(('max fit <= 9.5', max([x['fit'] for x in rows] or [0]) <= 9.5))  # sanity limit raised from 9 to 9.5 on 2026-11-20 at the user's request (real big-tech payments/billing roles score 9.2)
    bad0 = [(x['url'], check_tier0(x, thr)) for x in rows if x['tier'] == 0 and check_tier0(x, thr)]
    A.append(('every Tier 0 row passes the independent Tier 0 check', not bad0))
    A.append(('every (est.) label has source est.', all(('(est.)' not in (x['comp'].get('disp') or '')) or x['comp']['src'] == 'est.' for x in rows)))
    A.append(('every Tier 0-3 row verified or has a reason', all(x.get('verified') or x.get('vnote') for x in rows if x['tier'] <= 3)))
    failed = [n for n, ok in A if not ok]
    # ---- coverage
    stats = meta['source_stats']
    per_co = collections.Counter(x['company'] for x in rows)
    cov = []
    sc = jload(os.path.join(js, 'scanner_companies.json'), {})
    rl = jload(os.path.join(js, 'run_log.json'), {}) or {}
    runs = rl.get('runs', []) if isinstance(rl, dict) else rl
    prev = runs[-1] if runs else {}
    prev_raw_all = dict(prev.get('per_source_raw', {}))
    for k, v in sc.items():
        if isinstance(v, list):
            for e in v:
                st = stats.get(e['co'] + '|' + e['feed'], {})
                if e.get('feed') == 'eightfold_pcsx': continue
                status, why = src_status(st, per_co.get(e['co'], 0), prev_raw_all.get(e['co'] + '|' + e['feed']))
                cov.append([e['co'], f"{e['feed']}/{e['slug']}", st.get('raw', 0), st.get('cand', 0), per_co.get(e['co'], 0), status, why])
    for t in jload(os.path.join(js, 'workday_tenants.json'), {}).get('tenants', []):
        st = stats.get(t['co'], {})
        det = f"total {st.get('tot')}; 30+ dropped {st.get('d30')}" + ('; paging capped at 240 per query' if st.get('cap') else '') if st else 'not fetched'
        status, why = src_status(st, per_co.get(t['co'], 0), prev_raw_all.get(t['co']))
        cov.append([t['co'], f"workday/{t['sub']}", st.get('raw', 0), st.get('cand', 0), per_co.get(t['co'], 0), status, '; '.join(v for v in (why, det) if v)])
    for co in DIRECT_COMPANIES:
        st = stats.get(co, {})
        status, det = src_status(st, per_co.get(co, 0), prev_raw_all.get(co))
        if st.get('oldest'): det += f" oldest scanned {st['oldest']}"
        cov.append([co, st.get('method', 'direct'), st.get('raw', 0), st.get('cand', 0), per_co.get(co, 0), status, det.strip()])
    for jb, lab in (('Dice', 'dice'), ('ZipRecruiter', 'ziprecruiter')):
        st = stats.get(jb + ' (job board)', {})
        cov.append([jb + ' (job board, connector)', 'connector/' + lab, st.get('raw', 0), st.get('cand', 0), sum(1 for x in rows if x['src'] == lab), ('failed' if st.get('err') else 'ok') if st else 'not run', st.get('err') or ('' if st else 'no jobboard dump this run')])
    for k, v in sorted(meta.get('alert_stats', {}).items()):
        n_rows = sum(1 for x in rows if x['src'] == 'alert:' + k)
        stt = 'ok' if (n_rows or not v.get('ids')) else 'check'  # 2026-11-30: ids found but no rows = the LinkedIn reads failed or were skipped
        cov.append([f'Gmail alerts: {k}', 'gmail (read-only)', v.get('emails', 0), v.get('ids', 0), n_rows, stt, '; '.join(x for x in (v.get('note', ''), f"unreadable {counts.get('alert_unreadable', 0)}, closed {counts.get('alert_closed', 0)}, merged into company rows {counts.get('dup_alert', 0)}") if x)])
    for e in jload(os.path.join(js, 'coverage_static.json'), {}).get('entries', []):
        cov.append([e['company'], '-', 0, 0, 0, e['status'], e['reason']])
    # ---- drift vs previous run
    prev_raw = dict(prev_raw_all)
    if not prev_raw:
        for co, w in (prev.get('workday') or {}).items(): prev_raw[co] = w.get('raw', 0)
        feedof = {e['co']: e['feed'] for v in sc.values() if isinstance(v, list) for e in v}
        for co, f in (prev.get('feeds') or {}).items(): prev_raw[co + '|' + feedof.get(co, '')] = f.get('raw', 0)
        prev_raw.update(prev.get('per_company_direct') or {})
    now_raw = {co: v.get('raw', 0) for co, v in stats.items()}
    drift = []
    if not prev.get('per_source_raw'):
        # first v2.1 run: the previous log only has FINAL counts for direct sites - compare like with like
        for co, p in (prev.get('per_company_direct') or {}).items():
            prev_raw.pop(co, None); n = per_co.get(co, 0)
            if p >= 3 and n == 0: drift.append(dict(source=co, prev=p, now=n, note='final rows went to zero'))
            elif p >= 5 and n < 0.4 * p: drift.append(dict(source=co, prev=p, now=n, note='final rows dropped >60%'))
            elif p >= 5 and n > 3 * p: drift.append(dict(source=co, prev=p, now=n, note='final rows jumped >3x'))
    for co, p in prev_raw.items():
        n = now_raw.get(co)
        if n is None or not isinstance(p, (int, float)): continue
        if p >= 3 and n == 0: drift.append(dict(source=co, prev=p, now=n, note='went to zero'))
        elif p >= 5 and n < 0.4 * p: drift.append(dict(source=co, prev=p, now=n, note='dropped >60%'))
        elif p >= 5 and n > 3 * p: drift.append(dict(source=co, prev=p, now=n, note='jumped >3x'))
    # ---- source health (2026-11-30): one line that names every source needing attention
    bad = [c for c in cov if c[5] in ('failed', 'partial', 'check')]
    health = dict(failed=sorted(c[0] for c in cov if c[5] == 'failed'), partial=sorted(c[0] for c in cov if c[5] == 'partial'),
                  check=sorted(c[0] for c in cov if c[5] == 'check'), drift=[d['source'] for d in drift], missed_by_direct_scan=len(meta.get('recall_gaps', [])),
                  verify_fetch_errors=sum(r.get('fetch_errors', 0) for r in vres.get('rounds', [])))
    if bad or drift or health['missed_by_direct_scan']:
        meta['digest_notes'] = [f"Source health: {len(health['failed'])} failed, {len(health['partial'])} partial, {len(drift)} drift flags; "
                                f"{health['missed_by_direct_scan']} roles found only through alerts/job boards at companies we scan directly (see Needs Review); "
                                f"{health['verify_fetch_errors']} top-row re-reads failed (marked not verified)."] + meta.get('digest_notes', [])
    # ---- self-repair: problems the code can see (pure code; the AI drafts fixes only when this list has fixable items)
    issue_rows = rows + [r for r in S['rows'] if r.get('closed')]
    found = ISS.collect_issues(js, a.work, issue_rows, stepb, cov, prev.get('health'), meta)
    jsave(os.path.join(a.out, 'issues.json'), found)
    health['issues_new'] = len(found); health['issues_fixable'] = sum(1 for i in found if i['fixable'])
    # ---- numbers
    T = collections.Counter(x['tier'] for x in rows)
    hot = sum(1 for x in rows if x['age'] is not None and x['age'] <= 3)
    new = sum(1 for x in rows if x['age'] is not None and 4 <= x['age'] <= 7)
    big = sum(1 for x in rows if x['company'] in BIGTECH)
    top = [x for x in rows if x['tier'] <= 3]
    ver = sum(1 for x in top if x.get('verified'))
    vlog = vres.get('log', [])
    corr = [l for l in vlog if l['changes']]
    rd = vres.get('rounds', [{}])
    audit = rd[0].get('audit', [0, 0]) if rd else [0, 0]
    ycount = dict(resolved=sum(1 for x in rows if x.get('min_yrs') is not None), unstated=sum(1 for x in rows if x.get('min_yrs') is None),
                  low_conf=sum(1 for x in rows if x['conf'] == 'low'), dropped_6plus=counts['dropped_6plus'] + counts['dropped_6plus_after_verify'],
                  newly_dropped_vs_old_rule=counts['newly_dropped_vs_old_rule'])
    early_in = sum(1 for x in rows if x['early']); early_unknown = sum(1 for x in rows if x['early'] and not x['comp'].get('top'))
    gunk = sum(1 for x in rows if x['src'] == 'google' and x['age'] is None)
    t0dep5 = sum(1 for x in rows if x.get('t0_if_5_ok'))
    nums = dict(rows=len(rows), tiers=dict(sorted(T.items())), hot=hot, new=new, big=big, verified=f'{ver}/{len(top)}', corrections=len(corr),
                closed_dropped=n_closed, stepb=len(stepb), audit=f'{audit[1]}/{audit[0]}', years=ycount, early_in=early_in, early_comp_unknown=early_unknown,
                google_date_unknown=gunk, older_lowfit_filtered=counts['older_lowfit_filtered'], t0_departures_5yr=t0dep5, drift=drift, asserts_failed=failed, already_applied=len(applied))
    # ---- workbook
    xl = os.path.join(a.out, f"Job_Scan_{today.isoformat()}.xlsx")
    write_xlsx(xl, rows, cov, vlog, meta, nums, counts, vres, today, thr, applied)
    # ---- digest
    subj = f"Product Job Scan - {today.isoformat()} - {len(rows)} roles ({hot} hot <=3d, {new} new <=7d, {big} big tech) - {ver} verified"
    open(os.path.join(a.out, 'digest_subject.txt'), 'w').write(subj)
    dg = digest_html(rows, cov, nums, meta, vres, today)
    sec = ISS.issues_html(found, ISS.pending(js))
    if sec: dg = dg.replace('<h3>BEST MATCH', sec + '<h3>BEST MATCH', 1)
    open(os.path.join(a.out, 'digest.html'), 'w').write(dg)
    # ---- state
    seen = jload(os.path.join(js, 'seen_jobs.json'), {})
    new_urls = 0
    for u in meta.get('all_urls', []) + [x['url'] for x in rows + applied]:
        if u not in seen: seen[u] = today.isoformat(); new_urls += 1
    jsave(os.path.join(a.out, 'seen_jobs.json'), seen)
    A = load_applied(js, a.work); A['updated'] = today.isoformat(); jsave(os.path.join(a.out, 'applied_jobs.json'), A)
    st_titles = jload(os.path.join(js, 'seen_titles.json'), {}) or {}
    for x in rows + applied:
        k = norm(x['company']) + '|' + ntitle(x['title'])
        e = st_titles.get(k)
        if not e: st_titles[k] = dict(first_seen=today.isoformat(), url=x['url'], last_seen=today.isoformat())
        elif e.get('url') == x['url'] or x['extra'].get('repost', '').startswith('repost'):
            e['url'] = x['url']; e['last_seen'] = today.isoformat()  # 2026-11-30: last_seen lets the repost check tell 'closed and reopened' from 'another job, same title'
    # entries not seen for 60+ days expire, so a common title starts fresh
    for k in [k for k, e in st_titles.items() if (pdate(e.get('last_seen') or e.get('first_seen')) or today) < today - datetime.timedelta(days=60)]: del st_titles[k]
    jsave(os.path.join(a.out, 'seen_titles.json'), st_titles)
    gr = jload(os.path.join(js, 'google_ranks.json'), {}) or {}
    if meta.get('google_ranks'):
        for q, ids in meta['google_ranks'].items(): gr[q] = ids
        gr['_last_run'] = today.isoformat(); gr['_updated'] = today.isoformat()
        gr['_bounds'] = meta.get('google_bounds', {})
        gr['_bounds_note'] = 'v2.1: google job id -> date of the run it was first seen ABOVE an anchor (so it was posted after the previous run). Age shown as <= today minus that date.'
    jsave(os.path.join(a.out, 'google_ranks.json'), gr)
    cache = jload(os.path.join(a.work, 'minyrs_cache.new.json'), {})
    for x in rows:
        if x['url'] in cache: cache[x['url']].update(min_yrs=x.get('min_yrs'), label=x['yl'], evidence=x.get('yev'), confidence=x['conf'], comp=x['comp'].get('disp'))
    jsave(os.path.join(a.out, 'minyrs_cache.json'), cache)
    entry = dict(date=today.isoformat(), model=a.model, runbook=VERSION, final_rows=len(rows), tiers=dict(sorted((str(k), v) for k, v in T.items())),
                 per_source_final=dict(collections.Counter(x['src'] for x in rows)), per_source_raw=now_raw,
                 workday={co: v for co, v in stats.items() if v.get('method') == 'workday'},
                 years=ycount, verification=dict(tier0_3=len(top), verified=ver, corrections=len(corr), audit_mismatch=nums['audit'], extension=vres.get('extension'), stepb=len(stepb)),
                 gmail=meta.get('alert_stats', {}), already_applied=len(applied), drift_flags=drift, health=health, seen_jobs_new=new_urls, asserts_failed=failed, phase2=a.phase2 or 'not recorded',
                 timing=jload(os.path.join(a.work, 'timing.json'), {}))
    runs.append(entry)
    if isinstance(rl, dict): rl['runs'] = runs
    else: rl = {'runs': runs}
    jsave(os.path.join(a.out, 'run_log.json'), rl)
    print(json.dumps(nums, default=str))
    print('xlsx:', xl)
    print('subject:', subj)
    if failed: print('ASSERTS FAILED:', failed, bad0[:5]); sys.exit(2)

# ---------------------------------------------------------------- xlsx
def posted_txt(x):
    a = x['age']
    if a is None: return 'date unknown'
    s = ('≤%dd' % a) if x.get('age_bound') else ('today' if a == 0 else '%dd' % a)
    if x.get('age_bound') and 'alert' in (x.get('date_basis') or ''): s += ' (alert)'
    return s

def write_xlsx(path, rows, cov, vlog, meta, nums, counts, vres, today, thr, applied=None):
    from openpyxl import Workbook
    from openpyxl.styles import PatternFill, Font, Alignment
    wb = Workbook(); wb.remove(wb.active)
    H = ['Tier', 'Rank', 'Fit', 'Resume Match', 'Company', 'Role', 'Location', 'Min Yrs', 'Yrs Evidence', 'Posted', 'Comp', 'Comp Source', 'Verified', 'Notes', 'Apply']
    HF = PatternFill('solid', fgColor='1F6765'); HFont = Font(bold=True, color='FFFFFF', name='Arial')
    TF = {0: 'FCE4D6', 1: 'DDEBF7', 2: 'FFF2CC', 3: 'FFF2CC'}
    def head(ws, h):
        ws.append(h)
        for c in ws[1]: c.fill = HF; c.font = HFont
        ws.freeze_panes = 'A2'
    def note(x):
        n = []
        if x['extra'].get('also_in'): n.append('also in: ' + ', '.join(x['extra']['also_in']))
        if x['extra'].get('repost'): n.append(x['extra']['repost'])
        if x.get('vcorr'): n.append('corrected: ' + '; '.join(x['vcorr']))
        if x.get('vnote'): n.append(x['vnote'])
        if x.get('pmm'): n.append('PMM (-1.2 fit)')
        if x['src'].startswith('alert:'): n.append('source ' + x['src'])
        if x.get('applied'): n.append('ALREADY APPLIED: ' + x['applied'])
        if x['extra'].get('applied_co'): n.append(x['extra']['applied_co'])
        return ' | '.join(n)
    def put(ws, rr):
        head(ws, H)
        for x in rr:
            ver = ('yes - ' + x.get('vhow', '')) if x.get('verified') else ('no' + (' - ' + x['vnote'] if x.get('vnote') else ''))
            ws.append([x['tier'], x['rank'], x['fit'], x.get('rm', ''), x['company'], x['title'], x['loc'][:120], x['yl'], (x.get('yev') or '')[:140], posted_txt(x),
                       x['comp'].get('disp'), x['comp'].get('src'), ver if x['tier'] <= 3 or x.get('audit') or x.get('verified') else '', note(x), 'Apply'])
            r = ws.max_row
            c = ws.cell(r, 15); c.hyperlink = x['url']; c.font = Font(color='0563C1', underline='single')
            if x['tier'] in TF:
                for cc in ws[r][:14]: cc.fill = PatternFill('solid', fgColor=TF[x['tier']])
            pc = ws.cell(r, 10)
            if x['age'] is None: pc.fill = PatternFill('solid', fgColor='EDEDED')
            elif x['age'] <= 3: pc.fill = PatternFill('solid', fgColor='C6E0B4')
            elif x['age'] <= 7: pc.fill = PatternFill('solid', fgColor='E2EFDA')
        for col, w in zip('ABCDEFGHIJKLMNO', [5, 6, 5, 40, 22, 48, 30, 16, 40, 10, 22, 10, 26, 40, 8]): ws.column_dimensions[col].width = w
    l3 = [x for x in rows if x['age'] is not None and x['age'] <= 3]
    ws = wb.create_sheet('Last 3 Days'); put(ws, l3)
    if not l3: ws.append(['No roles posted in the last 3 days - see Ranked Scan'])
    put(wb.create_sheet('Ranked Scan'), rows)
    put(wb.create_sheet('Last 7 Days'), [x for x in rows if x['age'] is not None and x['age'] <= 7])
    put(wb.create_sheet('Big Tech'), [x for x in rows if x['company'] in BIGTECH])
    put(wb.create_sheet('Workday'), [x for x in rows if x['src'] == 'workday'])
    ws = wb.create_sheet('Already Applied'); put(ws, applied or [])
    if not applied: ws.append(['No roles you already applied to were found in this scan'])
    ws = wb.create_sheet('Needs Review'); head(ws, ['Issue', 'Company', 'Role', 'Detail', 'Apply'])
    def nr(issue, x, d):
        ws.append([issue, x['company'], x['title'], d, 'Apply']); c = ws.cell(ws.max_row, 5); c.hyperlink = x['url']; c.font = Font(color='0563C1', underline='single')
    for x in rows:
        if x['conf'] == 'low': nr('low-confidence years', x, x['yl'])
        elif x['conf'] == 'medium': nr('conflicting year statements', x, x['yl'] + ' | ' + (x.get('yev') or ''))
        if x['extra'].get('repost'): nr('repost suspect', x, x['extra']['repost'])
        if x['extra'].get('loc_unclear'): nr('location unclear (no country given)', x, x['loc'][:120])
        if x.get('vcorr'): nr('verification correction', x, '; '.join(x['vcorr']))
        if x['tier'] <= 3 and x['comp'].get('src') == 'est.' and PAYSTATE.search(x['loc']): nr('no posted pay range on a pay-transparency-state role', x, x['comp']['disp'])
    for g in meta.get('recall_gaps', []):
        nr('missed by direct scan (found only via ' + g['found_by'] + ')', dict(company=g['company'], title=g['title'], url=g['url']), 'company is scanned directly but its own site did not return this role - check the source filter/paging')
    ws = wb.create_sheet('Coverage'); head(ws, ['Company', 'Method', 'Raw count', 'Product/US count', 'Final rows', 'Status', 'Reason / detail'])
    for c in cov: ws.append(c)
    ws = wb.create_sheet('Verification'); head(ws, ['Tier', 'Company', 'Role', 'Audit sample', 'First pass -> live', 'How read', 'Apply'])
    for l in vlog:
        ws.append([l['tier'], l['company'], l['title'], 'yes' if l.get('audit') else '', '; '.join(l['changes']) or 'matches first pass', l.get('how', ''), 'Apply'])
        c = ws.cell(ws.max_row, 7); c.hyperlink = l['url']; c.font = Font(color='0563C1', underline='single')
    ws = wb.create_sheet('Notes'); head(ws, ['Topic', 'Note'])
    y = nums['years']
    wdn = '; '.join(f"{co} {v.get('d30')}" for co, v in meta['source_stats'].items() if v.get('method') == 'workday')
    caps = ', '.join(co for co, v in meta['source_stats'].items() if v.get('method') == 'workday' and v.get('cap'))
    ext = vres.get('extension') or {}
    notes = [
        ('Run', f"{today.isoformat()}, runbook {VERSION} (saved pipeline in JobSearch/_code). Rows {nums['rows']}. Tiers: " + ', '.join(f'T{k}={v}' for k, v in nums['tiers'].items())),
        ('Posted column', '"Nd" = real posted date. "≤Nd" = provable upper bound (Google rank bracketing: the role appeared above an anchor from the previous run). "≤Nd (alert)" = alert email received N days ago (upper bound). "date unknown" = no date and no provable bound; kept out of fresh tiers (Tier 5).'),
        ('Greenhouse dates', 'first_published is used, never updated_at (updated_at bulk re-indexes and once produced 217 fake fresh roles).'),
        ('Workday', f'Posted 30+ Days Ago rows dropped per tenant: {wdn}. Paging capped at offsets 0-140 (160 results) for: {caps or "none"}. Exact posting dates come from each job\'s startDate.'),
        ('Fit', f'fit() exactly as written in the runbook (title only plus min_yrs/big-tech/level adjustments). Threshold {thr} from _settings.fit_threshold. Max fit this run {max([x["fit"] for x in rows] or [0])} (sanity limit 9.5).'),
        ('Comp', '"(est.)" = market estimate band, NOT a posted figure. Order of trust: comp_overrides.json > posted range in the JD/feed or live page > estimate.'),
        ('Early-career', f"{nums['early_in']} early-career rows; {nums['early_comp_unknown']} have no posted range, so comp = unknown and they stay out of Tier 0."),
        ('Years rule (v2)', f"Governing minimum = the LARGEST required statement about general/product/domain/people experience; tool-only and preferred lines never set it; MBA branch applied. The smallest-wins rule was retired on 2026-09-29 at the user's request. This run: {y['resolved']} resolved, {y['unstated']} unstated (eligible), {y['low_conf']} low-confidence; {y['dropped_6plus']} dropped at 6+, of which {y['newly_dropped_vs_old_rule']} the old rule would have KEPT. v2.1 parser fixes (2026-10-23): numbers glued to the previous word ('Qualifications5+ years') and benefit/service-year lines are now handled; confidence 'low' means no JD or a JD under 500 characters (full descriptions delivered in list payloads count as full JDs)."),
        ('Verification', f"Tier 0-3: {nums['verified']} verified against the live source; {nums['corrections']} rows corrected; {nums['closed_dropped']} closed/removed rows dropped; Step B full reads: {nums['stepb']}. Audit sample (10 Tier 4-5 rows): {nums['audit']} mismatched. Extension: {ext.get('reason', '')}{' -> re-read Tier 4 rows from ' + ', '.join(ext.get('sources', [])) + f' ({ext.get(chr(114)+chr(111)+chr(119)+chr(115))} rows)' if ext.get('triggered') else ' -> not triggered'}."),
        ('Tier 0 and 5-year minimums', f"{nums['t0_departures_5yr']} roles would be Tier 0 if 5 years were allowed (they are labeled '5 stretch')."),
        ('Google', f"{nums['google_date_unknown']} Google rows are date unknown (no anchor)."),
        ('Older low-fit', f"{nums['older_lowfit_filtered']} roles older than 30 days with fit below {thr} were filtered."),
        ('Gmail alerts (v2.1)', 'LinkedIn job-alert emails only (read-only). Each job ID is opened on LinkedIn\'s public job page, so title, company, location, date and JD come from the posting itself. Indeed and Ladders alerts were retired on 2026-10-23 at the user\'s request (their pages cannot be opened to verify).'),
        ('Already applied', f"{nums.get('already_applied', 0)} roles matched your application history (applied_jobs.json: LinkedIn job id, or company + normalized title) and were moved to the 'Already Applied' tab. Rows at companies you applied to before (different role) carry a note."),
        ('Drift', '; '.join(f"{d['source']} {d['prev']}->{d['now']} ({d['note']})" for d in nums['drift']) or 'no drift flags'),
        ('Integrity asserts', 'all passed' if not nums['asserts_failed'] else 'FAILED: ' + '; '.join(nums['asserts_failed'])),
    ]
    for n in meta.get('extra_notes', []): notes.append(tuple(n))
    for t, n in notes:
        ws.append([t, n]); ws.cell(ws.max_row, 2).alignment = Alignment(wrap_text=True)
    ws.column_dimensions['A'].width = 24; ws.column_dimensions['B'].width = 140
    wb.save(path)

def digest_html(rows, cov, nums, meta, vres, today):
    e = html.escape
    def table(rr, n=10):
        if not rr: return '<p><i>None this run.</i></p>'
        h = '<table border="1" cellpadding="4" cellspacing="0" style="border-collapse:collapse;font-family:Arial;font-size:12px"><tr style="background:#1F6765;color:#fff"><th>Rank</th><th>Fit</th><th>Resume Match</th><th>Company</th><th>Role</th><th>Location</th><th>Min Yrs</th><th>Posted</th><th>Comp</th><th>Apply</th></tr>'
        for x in rr[:n]:
            h += f"<tr><td>{x['rank']}</td><td>{x['fit']}</td><td>{e(x.get('rm', ''))}</td><td>{e(x['company'])}</td><td>{e(x['title'])}</td><td>{e(x['loc'][:60])}</td><td>{e(x['yl'])}</td><td>{e(posted_txt(x))}</td><td>{e(x['comp'].get('disp') or '')}</td><td><a href=\"{e(x['url'])}\">Apply</a></td></tr>"
        return h + '</table>'
    by = lambda t: [x for x in rows if x['tier'] == t]
    zeros = [c[0] for c in cov if c[5] in ('zero',) and (c[1].startswith('workday') or c[1].startswith('direct'))]
    fails = [f"{c[0]} ({c[6]})" for c in cov if c[5] == 'failed']
    direct = ', '.join(f"{c[0]} {c[4]}" for c in cov if c[1].startswith('direct') or c[1].startswith('workday'))
    y = nums['years']
    s = f"<h2>Product Job Scan - {today.isoformat()}</h2><h3>Summary</h3><ul>"
    s += f"<li><b>Rows:</b> {nums['rows']} ({nums['hot']} posted ≤3d, {nums['new']} 4-7d, {nums['big']} Amazon/Google/Meta).</li>"
    s += f"<li><b>Direct sites + Workday (final rows):</b> {e(direct)}. Zero rows: {e(', '.join(zeros) or 'none')}.</li>"
    s += f"<li><b>Source failures:</b> {e('; '.join(fails) or 'none')}.</li>"
    s += f"<li><b>Verification:</b> {nums['verified']} top rows verified on the live source; {nums['corrections']} corrected; {nums['closed_dropped']} closed roles removed; {nums['stepb']} needed a full read; audit sample mismatch {nums['audit']}.</li>"
    s += f"<li><b>Years:</b> {y['resolved']} resolved, {y['unstated']} unstated, {y['dropped_6plus']} dropped at 6+ ({y['newly_dropped_vs_old_rule']} newly caught vs the old smallest-number rule).</li>"
    s += f"<li><b>Early-career:</b> {nums['early_in']} included, {nums['early_comp_unknown']} with no posted pay (kept out of Tier 0). <b>Google date unknown:</b> {nums['google_date_unknown']}. <b>Older low-fit filtered:</b> {nums['older_lowfit_filtered']}. <b>Tier 0 departures from 5-year minimums:</b> {nums['t0_departures_5yr']}.</li>"
    for k, v in sorted(meta.get('alert_stats', {}).items()):
        s += f"<li><b>Gmail alerts ({e(k)}):</b> {v.get('emails', 0)} emails, {v.get('ids', 0)} job IDs, {sum(1 for x in rows if x['src'] == 'alert:' + k)} roles not covered by any other source.</li>"
    if nums['drift']: s += '<li><b>Drift alerts:</b> ' + e('; '.join(f"{d['source']} {d['prev']}->{d['now']} ({d['note']})" for d in nums['drift'])) + '</li>'
    for n in meta.get('digest_notes', []): s += f'<li>{e(n)}</li>'
    if nums['asserts_failed']: s += '<li><b style="color:#c00">Integrity asserts FAILED:</b> ' + e('; '.join(nums['asserts_failed'])) + '</li>'
    s += '</ul><p style="font-size:11px">"(est.)" comp is a market estimate, not a posted figure. "≤Nd" is an upper bound on age.</p>'
    s += '<h3>BEST MATCH (Tier 0)</h3>' + table(by(0)) + '<h3>SWEET SPOT (Tier 1: Amazon / Google / Meta)</h3>' + table(by(1))
    s += '<h3>PRIORITY (Tier 3, ≤7d, fit ≥ threshold)</h3>' + table(by(3)) + '<h3>ALSO FRESH ≤3d (Tier 2)</h3>' + table(by(2))
    s += '<h3>NEW this week (4-7d, Tier 4)</h3>' + table(by(4)) + '<h3>Best of the rest</h3>' + table(by(5) + by(6))
    return s

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['stage1', 'verify', 'final'])
    ap.add_argument('--js'); ap.add_argument('--dumps'); ap.add_argument('--work'); ap.add_argument('--out'); ap.add_argument('--today')
    ap.add_argument('--round', type=int, default=1); ap.add_argument('--model', default='claude-opus-5-5'); ap.add_argument('--phase2', default='')
    a = ap.parse_args()
    os.makedirs(a.work, exist_ok=True)
    {'stage1': cmd_stage1, 'verify': cmd_verify, 'final': cmd_final}[a.cmd](a)
