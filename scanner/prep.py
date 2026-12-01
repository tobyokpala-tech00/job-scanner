"""Generate ready-to-paste browser snippets (prelude + config baked in) into <work>/gen/.
Usage: python3 prep.py <config_dir> <work_dir>

Reads scanner_companies.json (ATS feeds) and workday_tenants.json from <config_dir>; either may be absent.
Templates in js/ named 1x-4x are filled; a template whose KEY has no matching config is skipped.
"""
import json, sys, os, re, glob
JS, WORK = sys.argv[1], sys.argv[2]
HERE = os.path.dirname(os.path.abspath(__file__))
os.makedirs(os.path.join(WORK, 'gen'), exist_ok=True)
pre = open(os.path.join(HERE, 'js', '00_prelude.js')).read()
pre = '\n'.join(l for l in pre.splitlines() if not l.strip().startswith('//'))
def jload(name, default):
    """Optional config: a missing file just means that source is not scanned."""
    p = os.path.join(JS, name)
    return json.load(open(p)) if os.path.exists(p) else default
sc = jload('scanner_companies.json', {})
feeds = {'greenhouse': [], 'ashby': [], 'lever': [], 'smartrecruiters': []}
DEAD = set()
for k, v in sc.items():
    if k.startswith('_dead') or k.startswith('_broken'):
        DEAD |= set(re.findall(r"'([a-z0-9-]+)'", str(v)))
for k, v in sc.items():
    if isinstance(v, list):
        for x in v:
            f = x.get('feed') if isinstance(x, dict) else None
            if f in feeds and not x.get('retired'):
                feeds[f].append([x['co'], x['slug']])
cfgs = {'feeds': feeds}
wd = jload('workday_tenants.json', {}).get('tenants', [])
for t in wd:
    cfgs['wd_' + t['sub']] = t
written = []
for tpl in sorted(glob.glob(os.path.join(HERE, 'js', '[1-4]*.js'))):
    name = os.path.basename(tpl)
    body = open(tpl).read()
    # template header line: // KEY=<cfg key or prefix*>
    m = re.search(r'//\s*KEY=(\S+)', body)
    keys = [None]
    if m:
        pat = m.group(1)
        keys = [k for k in cfgs if (k == pat or (pat.endswith('*') and k.startswith(pat[:-1])))]
    elif '/*CFG*/' in body:
        keys = ['feeds']
    for k in keys:
        c = cfgs[k] if k else None
        if isinstance(c, dict): c = {kk: vv for kk, vv in c.items() if not kk.startswith('_')}
        body2 = '\n'.join(l for l in body.splitlines() if not l.startswith('//'))
        out = body2.replace('/*CFG*/', json.dumps(c, separators=(',', ':')))
        fn = name if not (m and m.group(1).endswith('*')) else name[:-3] + '_' + k[len(m.group(1)) - 1:] + '.js'
        open(os.path.join(WORK, 'gen', fn), 'w').write(('' if '// CONT' in body else pre + '\n') + out)
        written.append(fn)
# ordered fetch plan: snippet -> URL to navigate to first
wdurl = {('20_workday_' + t['sub'] + '.js'): f"https://{t['sub']}.{t['dc']}.myworkdayjobs.com/{t['site']}" for t in wd}
origin = {'10_feeds_list.js': 'https://example.com (the ATS APIs allow CORS from any origin)', '11_feeds_detail.js': '(same tab)', '12_feeds_dump.js': '(same tab)'}
origin.update(wdurl)
with open(os.path.join(WORK, 'gen', 'PLAN.txt'), 'w') as f:
    for w in written: f.write(f"{w}\t{origin.get(w, '?')}\n")
print('\n'.join(written))
print('feeds:', {k: len(v) for k, v in feeds.items()})
