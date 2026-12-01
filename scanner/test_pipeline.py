"""End-to-end pipeline test on made-up data (added 2026-11-30, v2.2). No browser, no network, no personal data.

    python3 test_pipeline.py        # exit code 1 on any failure

Builds a tiny fake JobSearch folder + browser dumps in a temp dir, runs `pipeline.py stage1 -> verify -> final`,
then checks one assertion per gap fixed on 2026-11-30 (and the guards against their side effects).
"""
import sys, os, json, tempfile, subprocess, datetime
HERE = os.path.dirname(os.path.abspath(__file__))
TODAY = datetime.date(2026, 12, 1)
D = lambda n: (TODAY - datetime.timedelta(days=n)).isoformat()
JD = lambda yrs=3, pay='$150,000 - $220,000 USD', extra='': (f"About the role. {extra} Basic qualifications: {yrs}+ years of product management experience. "
                                                              f"Pay range: {pay}. " + 'We build payment products for small businesses. ' * 15)

def row(src, co, title, loc, url, age, **kw):
    r = dict(src=src, co=co, title=title, loc=loc, url=url, posted=D(age), jd=kw.pop('jd', JD()))
    r.update(kw); return r

def build(tmp):
    js, dumps, work, out = (os.path.join(tmp, d) for d in ('js', 'dumps', 'work', 'out'))
    for d in (js, dumps, work, out): os.makedirs(d)
    W = lambda p, o: json.dump(o, open(p, 'w'))
    W(os.path.join(js, 'scanner_companies.json'), {'_settings': {'fit_threshold': 5.0, 'comp_floor': 150000, 'comp_preferred': 200000, 'exclude_companies': ['Current Employer Inc']}, 'fintech': [
        {'co': 'Acme Pay', 'feed': 'greenhouse', 'slug': 'acmepay'}, {'co': 'Deadco', 'feed': 'greenhouse', 'slug': 'deadco'}]})
    W(os.path.join(js, 'workday_tenants.json'), {'tenants': [{'co': 'Wells Fargo', 'sub': 'wf', 'dc': 'wd1', 'site': 'WF'}]})
    W(os.path.join(js, 'run_log.json'), {'runs': [{'date': D(4), 'per_source_raw': {'Deadco|greenhouse': 0, 'Acme Pay|greenhouse': 40, 'Wells Fargo': 300}}]})
    W(os.path.join(js, 'seen_titles.json'), {
        # common title, legacy entry (no last_seen): must NOT age a brand-new posting
        'acme pay|senior product manager': {'first_seen': D(40), 'url': 'https://job-boards.greenhouse.io/acmepay/jobs/OLD1'},
        # real repost: old posting was live 4 days ago, now gone, same job back under a new id
        'acme pay|product manager billing': {'first_seen': D(35), 'url': 'https://job-boards.greenhouse.io/acmepay/jobs/OLD2', 'last_seen': D(4)}})
    for f in ('seen_jobs.json', 'google_ranks.json', 'comp_overrides.json', 'minyrs_cache.json', 'applied_jobs.json', 'coverage_static.json'): W(os.path.join(js, f), {})
    gh = 'https://job-boards.greenhouse.io/acmepay/jobs/'
    feeds = [
        row('greenhouse', 'Acme Pay', 'Senior Product Manager', 'San Francisco, CA', gh + '1', 1),
        row('greenhouse', 'Acme Pay', 'Product Manager, Billing', 'New York, NY', gh + '2', 1),
        row('greenhouse', 'Acme Pay', 'PM, Merchant Support', 'Remote', gh + '3', 2, jd=JD(extra='We hire across the U.S. and')),
        row('greenhouse', 'Acme Pay', 'Product Manager, Payments', 'Toronto, ON, CA', gh + '4', 1),
        row('greenhouse', 'Acme Pay', 'Product Manager, Growth', 'Austin, TX', gh + '5', 25),
        row('greenhouse', 'Acme Pay', 'Product Manager, Lending', 'Chicago, IL', gh + '6', 2),
        row('greenhouse', 'Acme Pay', 'Product Manager, Risk', 'Denver, CO', gh + '7', 2),
        row('greenhouse', 'Acme Pay', 'Product Manager, Fraud', 'Boston, MA', gh + '8', 2),
        row('greenhouse', 'Acme Pay', 'Product Manager, Checkout', 'Seattle, WA', gh + '9', 2),
        row('greenhouse', 'Acme Pay', 'Product Manager, Payouts', 'Remote', gh + '10', 1),
        row('greenhouse', 'Current Employer, Inc.', 'Product Manager, Payments', 'Austin, TX', gh + '11', 1),
    ]
    wd = 'https://wf.wd1.myworkdayjobs.com/WF/job/New-York-NY/'
    wf = [dict(src='workday', co='Wells Fargo', title='Senior Product Manager', loc='New York, NY', path='/job/New-York-NY/SPM_R1', posted_rel='Posted Today', url=wd + 'SPM_R1', jd=JD(), start_date=D(0)),
          dict(src='workday', co='Wells Fargo', title='Senior Product Manager', loc='New York, NY', path='/job/New-York-NY/SPM_R2', posted_rel='Posted Today', url=wd + 'SPM_R2', jd=JD(2), start_date=D(0))]
    li = 'https://www.linkedin.com/jobs/view/'
    alerts = [dict(src='alert:linkedin', co='Acme Pay', title='Product Manager, Growth', loc='Austin, Texas Metropolitan Area', url=li + '111/', posted_rel='3 days ago', jd=JD()),
              dict(src='alert:linkedin', co='Acme Pay', title='Product Manager, Payments Ops', loc='Remote', url=li + '222/', posted_rel='2 days ago', jd=JD(extra='Open to candidates in the US.')),
              dict(src='alert:linkedin', co='Othercorp', title='Product Manager, Payments', loc='Miami, FL', url=li + '333/', posted_rel='1 day ago', jd=JD())]
    dice = [dict(src='dice', co='Wells Fargo &amp; Co.', title='Senior Product Manager', loc='New York, NY', url='https://www.dice.com/job-detail/abc', posted=D(1), jd='')]
    feeds_stats = {'Acme Pay': dict(feed='greenhouse', raw=40, cand=len(feeds)), 'Deadco': dict(feed='greenhouse', raw=0, cand=0)}
    W(os.path.join(dumps, 'feeds.json'), {'k': 'feeds', 'o': {'rows': feeds, 'stats': feeds_stats}})
    W(os.path.join(dumps, 'wd_wf.json'), {'k': 'wd_wf', 'o': {'rows': wf, 'stat': {'co': 'Wells Fargo', 'raw': 300, 'tot': 300, 'prod': 2}}})
    W(os.path.join(dumps, 'linkedin.json'), {'k': 'linkedin', 'o': {'rows': alerts}})
    W(os.path.join(dumps, 'dice.json'), {'k': 'dice', 'o': {'rows': dice, 'stat': {'co': 'Dice (job board)', 'raw': 1, 'prod': 1}}})
    return js, dumps, work, out

def run(*args):
    r = subprocess.run([sys.executable, '-I', os.path.join(HERE, 'pipeline.py')] + list(args), capture_output=True, text=True)
    if r.returncode not in (0,): print(r.stdout[-3000:], r.stderr[-3000:])
    return r

def main():
    fails = []
    def check(name, ok, detail=''):
        print(('PASS' if ok else 'FAIL'), name, ('' if ok else '| ' + str(detail))); ok or fails.append(name)
    with tempfile.TemporaryDirectory() as tmp:
        js, dumps, work, out = build(tmp)
        r = run('stage1', '--js', js, '--dumps', dumps, '--work', work, '--today', TODAY.isoformat())
        check('stage1 runs', r.returncode == 0, r.stderr[-500:])
        S = json.load(open(os.path.join(work, 'stage1.json')))
        rows = {x['url']: x for x in S['rows']}
        gh = 'https://job-boards.greenhouse.io/acmepay/jobs/'
        check('exclude_companies (config) drops the excluded employer', gh + '11' not in rows and S['meta']['counts'].get('excluded_company') == 1)
        check('two same-title Wells Fargo reqs are both kept', sum(1 for u in rows if 'SPM_R' in u) == 2)
        check('job-board row with "&amp; Co." merges into the Workday row', not any('dice.com' in u for u in rows))
        check('bare "Remote" + "across the U.S." in JD is kept', gh + '3' in rows)
        check('"PM, Merchant Support" passes the title filter', gh + '3' in rows)
        check('"Toronto, ON, CA" is dropped as non-US', gh + '4' not in rows)
        check('common title (legacy seen_titles) keeps its own 1-day age', rows.get(gh + '1', {}).get('age') == 1, rows.get(gh + '1', {}).get('age'))
        check('...and gets a "possible repost" note', 'possible repost' in rows.get(gh + '1', {}).get('extra', {}).get('repost', ''))
        check('real repost (old id gone, live 4 days ago) uses the older age', (rows.get(gh + '2', {}).get('age') or 0) >= 35, rows.get(gh + '2', {}).get('age'))
        check('LinkedIn copy of a 25-day-old feed role is merged (no fresh date)', 'https://www.linkedin.com/jobs/view/111/' not in rows and rows[gh + '5']['age'] == 25)
        gaps = S['meta']['recall_gaps']
        check('alert row at a scanned company, missing from its feed, is a recall gap', any(g['url'].endswith('/222/') for g in gaps), gaps)
        check('alert row at an unscanned company is not a recall gap', not any(g['url'].endswith('/333/') for g in gaps))
        # ---- verification: write live re-reads for the Tier 0-3 rows
        plan = json.load(open(os.path.join(work, 'verify_plan.json')))
        top = [x for x in S['rows'] if x['tier'] <= 3]
        live = []
        for x in top:
            u = x['url']
            if u == gh + '6': live.append(dict(u=u, status=503, closed=False, how='Greenhouse live API'))
            elif u == gh + '7': live.append(dict(u=u, status=429, closed=False, how='Greenhouse live API', err='Unexpected token < in JSON'))
            elif u == gh + '8': live.append(dict(u=u, status=404, closed=True, how='Greenhouse live API'))
            else: live.append(dict(u=u, status=200, closed=False, how='live', text=x['jd'], title=x['title'], loc=x['loc'], posted=D(x['age'] or 0)))
        json.dump({'k': 'verify_t', 'o': {'rows': live}}, open(os.path.join(dumps, 'verify_t.json'), 'w'))
        r = run('verify', '--work', work, '--dumps', dumps)
        check('verify runs', r.returncode == 0, r.stderr[-500:])
        S = json.load(open(os.path.join(work, 'stage1.json'))); rows = {x['url']: x for x in S['rows']}
        if gh + '6' in rows: check('HTTP 503 re-read is NOT verified', not rows[gh + '6'].get('verified'), rows[gh + '6'].get('vnote'))
        if gh + '7' in rows: check('HTTP 429 re-read is NOT verified', not rows[gh + '7'].get('verified'), rows[gh + '7'].get('vnote'))
        if gh + '8' in rows: check('HTTP 404 re-read is closed', rows[gh + '8'].get('closed'))
        check('a successful re-read is verified', any(x.get('verified') for x in S['rows']))
        # Step B comp written as '$185K' must not crash final
        json.dump({gh + '9': {'comp': '$185K', 'note': 'full read'}}, open(os.path.join(work, 'stepb_done.json'), 'w'))
        r = run('final', '--js', js, '--work', work, '--out', out)
        check('final runs and every integrity assert passes', r.returncode == 0, (r.stdout + r.stderr)[-800:])
        xl = [f for f in os.listdir(out) if f.endswith('.xlsx')]
        check('spreadsheet written', bool(xl))
        if xl:
            from openpyxl import load_workbook
            wb = load_workbook(os.path.join(out, xl[0]))
            check('tab names unchanged (downstream tools read them)', wb.sheetnames == ['Last 3 Days', 'Ranked Scan', 'Last 7 Days', 'Big Tech', 'Workday', 'Already Applied', 'Needs Review', 'Coverage', 'Verification', 'Notes'], wb.sheetnames)
            cov = {r[0]: r[5] for r in wb['Coverage'].iter_rows(min_row=2, values_only=True)}
            check('feed empty two runs in a row is "failed", not "zero"', cov.get('Deadco') == 'failed', cov.get('Deadco'))
            nr = [r[0] for r in wb['Needs Review'].iter_rows(min_row=2, values_only=True)]
            check('recall gap listed in Needs Review', any(str(i).startswith('missed by direct scan') for i in nr), nr)
            check('unclear location listed in Needs Review', any(str(i).startswith('location unclear') for i in nr), nr)
            t0 = [r for r in wb['Ranked Scan'].iter_rows(min_row=2, values_only=True) if r[0] == 0]
            check('unclear-location row is kept but not in Tier 0', gh + '10' in rows and rows[gh + '10']['tier'] != 0 and not any(r[5] == 'Product Manager, Payouts' for r in t0))
        st = json.load(open(os.path.join(out, 'seen_titles.json')))
        check('seen_titles records last_seen', all('last_seen' in v for k, v in st.items() if k.startswith('wells fargo')))
        rl = json.load(open(os.path.join(out, 'run_log.json')))['runs'][-1]
        check('run_log has a health block', 'health' in rl and 'Deadco' in rl['health']['failed'], rl.get('health'))
    print('PIPELINE TEST', 'OK' if not fails else f'FAILED ({len(fails)}): ' + '; '.join(fails))
    sys.exit(1 if fails else 0)

if __name__ == '__main__':
    main()
