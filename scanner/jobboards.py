"""Job-board helper output -> pipeline dumps (added 2026-11-19).
Usage: python3 jobboards.py <work_dir> [YYYY-MM-DD today]
Reads <work>/jobboards_raw.jsonl written by the job-board helper (Dice + ZipRecruiter connectors), one JSON object per job:
  {"board": "dice"|"ziprecruiter", "query": "...", "title": "...", "company": "...", "location": "...",
   "posted": "ISO datetime" (Dice postedDate), "days_ago": n (ZipRecruiter), "salary": "...", "remote": true|false,
   "url": "...", "jd": "full description (Dice get_job_details) or ''"}
and optional <work>/jobboards_err.txt (one line per failed search). Writes <work>/dumps/dice.json and ziprecruiter.json
(same {k, at, o:{rows, stat}} shape as the browser dumps). Only copies what the connector returned - never fills fields.
"""
import sys, os, json, re, datetime
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import lib
W = sys.argv[1]
today = datetime.date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else datetime.date.today()
raw = []
p = os.path.join(W, 'jobboards_raw.jsonl')
if os.path.exists(p):
    for l in open(p):
        l = l.strip()
        if not l: continue
        try: raw.append(json.loads(l))
        except Exception: pass
errs = [l.strip() for l in open(os.path.join(W, 'jobboards_err.txt'))] if os.path.exists(os.path.join(W, 'jobboards_err.txt')) else []
os.makedirs(os.path.join(W, 'dumps'), exist_ok=True)
for board, label in (('dice', 'Dice (job board)'), ('ziprecruiter', 'ZipRecruiter (job board)')):
    seen, rows, n = set(), [], 0
    for j in raw:
        if j.get('board') != board: continue
        n += 1
        url = (j.get('url') or '').strip()
        if board == 'dice': url = url.split('?')[0]
        title = (j.get('title') or '').strip(); co = (j.get('company') or '').strip()
        key = url or (co + '|' + title)
        if not url or not title or not co or key in seen: continue
        seen.add(key)
        if not lib.tf(title): continue
        posted, basis = '', ''
        if board == 'dice' and j.get('posted'): posted = j['posted'][:10]; basis = 'Dice postedDate'
        elif board == 'ziprecruiter' and isinstance(j.get('days_ago'), (int, float)):
            posted = (today - datetime.timedelta(days=int(j['days_ago']))).isoformat(); basis = 'ZipRecruiter days_ago'
        loc = (j.get('location') or '').strip()
        if j.get('remote') and 'remote' not in loc.lower(): loc = (loc + ' (Remote)').strip()
        jd = (j.get('jd') or '').strip()
        nums = [float(v.replace(',', '')) for v in re.findall(r'\d[\d,]*(?:\.\d+)?', str(j.get('salary') or ''))]
        nums = [v for v in nums if v >= 1000]
        if isinstance(j.get('salary_min'), (int, float)) and isinstance(j.get('salary_max'), (int, float)): nums = [j['salary_min'], j['salary_max']]
        if len(nums) >= 2 and nums[1] >= nums[0]: jd += '\nSalary range: $%s - $%s' % (format(int(nums[0]), ','), format(int(nums[1]), ','))
        elif j.get('salary'): jd += '\nSalary: ' + str(j['salary'])
        rows.append(dict(src=board, co=co, title=title, loc=loc, posted=posted, date_basis=basis, url=url, jd=jd,
                         jd_src='connector detail' if j.get('jd') else 'connector card', query=j.get('query', '')))
    be = [e for e in errs if e.lower().startswith(board)]
    stat = dict(co=label, raw=n, prod=len(rows), err='; '.join(be)[:400] or None)
    json.dump(dict(k=board, at=datetime.datetime.now(datetime.timezone.utc).isoformat(), o=dict(rows=rows, stat=stat, err=stat['err'])),
              open(os.path.join(W, 'dumps', board + '.json'), 'w'))
    print(f"{board}: {n} results from the connector, {len(rows)} product-titled rows -> dumps/{board}.json" + (f" ERR {stat['err']}" if stat['err'] else ''))
