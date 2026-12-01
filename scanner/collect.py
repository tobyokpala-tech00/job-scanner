"""Collect browser dumps saved by the harness as tool-result files and reassemble them.
Usage: python3 collect.py <tool_results_dir> <out_dir> [--since EPOCH_MS]
Writes <out_dir>/<key>.json for every complete dump; prints a status line per key (complete / missing chunks).
Later chunks of the same key+index overwrite earlier ones (latest file wins), so a re-dump simply supersedes.
"""
import sys, os, re, json, glob, gzip, base64
src, out = sys.argv[1], sys.argv[2]
since = 0
if '--since' in sys.argv: since = float(sys.argv[sys.argv.index('--since') + 1]) / 1000
os.makedirs(out, exist_ok=True)
RX = re.compile(r'@@DUMP@@([^|@]+)\|(\d+)\|(\d+)\|([A-Za-z0-9+/=]*)@@END@@')
parts = {}  # key -> {n, chunks{i:(mtime,data)}}
def strings(o):
    if isinstance(o, str): yield o
    elif isinstance(o, list):
        for x in o: yield from strings(x)
    elif isinstance(o, dict):
        for x in o.values(): yield from strings(x)
for f in sorted(glob.glob(os.path.join(src, '*')), key=os.path.getmtime):
    mt = os.path.getmtime(f)
    if mt < since: continue
    raw = open(f, errors='replace').read()
    try: texts = list(strings(json.loads(raw)))
    except Exception: texts = [raw]
    for t in texts:
        for m in RX.finditer(t):
            k, i, n, d = m.group(1), int(m.group(2)), int(m.group(3)), m.group(4)
            p = parts.setdefault(k, {'n': n, 'c': {}})
            if p['n'] != n:  # a newer dump of the same key with a different chunk count supersedes
                if mt >= max([c[0] for c in p['c'].values()] or [0]): p.update(n=n, c={})
                else: continue
            p['c'][i] = (mt, d)
        if '[truncated' in t and '@@DUMP@@' in t:
            print('WARNING: a dump in', os.path.basename(f), 'was truncated by the bridge - re-show that chunk alone')
ok = True
for k, p in sorted(parts.items()):
    miss = [i for i in range(p['n']) if i not in p['c']]
    if miss:
        ok = False; print(f'{k}: INCOMPLETE, missing chunks {miss} of {p["n"]}'); continue
    b = ''.join(p['c'][i][1] for i in range(p['n']))
    try:
        obj = json.loads(gzip.decompress(base64.b64decode(b)))
    except Exception as e:
        ok = False; print(f'{k}: DECODE ERROR {e}'); continue
    json.dump(obj, open(os.path.join(out, k.replace('/', '_') + '.json'), 'w'))
    o = obj.get('o', {})
    print(f"{k}: ok, {len(o.get('rows', []))} rows, at {obj.get('at')}" + (f" ERR {o.get('err')}" if o.get('err') else ''))
sys.exit(0 if ok else 1)
