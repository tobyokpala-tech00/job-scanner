"""Test of the self-repair loop on a real parser miss (added 2026-11-30). Runs in temp copies; never touches live code.

    python3 test_selfrepair.py      # exit code 1 on any failure

The miss: "Product management experience of 6+ years" -> the parser said 'unstated' (the number comes AFTER
"experience of"). Steps: catch (Step B disagrees) -> draft fix in a copy + learned fixture -> check -> propose ->
approve -> apply -> the live copy now has the fix and a permanent test. Also: reject = never asked again,
and a fix without a test, or one that breaks a test, is refused.
"""
import sys, os, json, shutil, tempfile, subprocess
HERE = os.path.dirname(os.path.abspath(__file__))
FAILS = []
def check(name, ok, detail=''):
    print(('PASS' if ok else 'FAIL'), name, '' if ok else '| ' + str(detail)[:400]); ok or FAILS.append(name)
def run(code, *args):
    return subprocess.run([sys.executable, '-I', os.path.join(code, 'issues.py')] + list(args), capture_output=True, text=True)

with tempfile.TemporaryDirectory() as tmp:
    js = os.path.join(tmp, 'JobSearch'); live = os.path.join(js, '_code'); os.makedirs(js)
    shutil.copytree(HERE, live, ignore=shutil.ignore_patterns('__pycache__'))
    json.dump([], open(os.path.join(live, 'learned_fixtures.json'), 'w'))
    # F1 was approved on 2026-11-30, so the real code no longer has this miss. Put the old (buggy) line back in the
    # TEMP copy only, so this test always has a real mistake to catch and repair.
    lp = os.path.join(live, 'lib.py'); ls = open(lp).read()
    open(lp, 'w').write(ls.replace('not re.search(r"experience(?:\\s+of)?\\W{0,3}$",before,re.I)', 'not re.search(r"experience\\W{0,3}$",before,re.I)'))
    sys.path.insert(0, live); import issues as ISS, lib
    TEXT = 'Requirements: Product management experience of 6+ years.'
    url = 'https://example.com/job/1'
    # 1. catch: the AI's full read (Step B) says 6, the code said unstated
    rows = [dict(url=url, company='Acme Pay', title='Product Manager', yrs_parser=lib.years(TEXT)['min_yrs'], comp_parser_top=None)]
    found = ISS.collect_issues(js, tmp, rows, {url: dict(min_yrs=6, label='6', evidence=TEXT)}, [], {}, {})
    check('catch: Step B disagreement becomes a fixable issue', len(found) == 1 and found[0]['fixable'] and found[0]['kind'] == 'parser_years', found)
    # 2. draft: candidate copy + learned fixture (must FAIL before the fix - proves the test catches the mistake)
    cand = os.path.join(tmp, 'cand'); shutil.copytree(live, cand)
    json.dump([dict(id='F1', kind='years', input=TEXT, expected=6, note='number after "experience of"')], open(os.path.join(cand, 'learned_fixtures.json'), 'w'))
    r = subprocess.run([sys.executable, '-I', os.path.join(cand, 'selftest.py')], capture_output=True, text=True)
    check('new test fails before the fix (it really catches the mistake)', r.returncode == 1 and 'FAIL LEARNED' in r.stdout)
    # a proposal with a broken test suite is refused
    r = run(live, 'propose', '--js', js, '--code', cand, '--issue', found[0]['sig'], '--summary', 'x')
    check('propose refuses a candidate whose tests fail', r.returncode == 1 and 'tests failed' in r.stdout, r.stdout[-300:])
    # the fix itself: allow 'experience of' before the number
    p = os.path.join(cand, 'lib.py'); s = open(p).read()
    old = 'not re.search(r"experience\\W{0,3}$",before,re.I)'
    check('fix target found in lib.py', old in s)
    open(p, 'w').write(s.replace(old, 'not re.search(r"experience(?:\\s+of)?\\W{0,3}$",before,re.I)'))
    # a proposal without a learned test is refused
    nof = os.path.join(tmp, 'nofixture'); shutil.copytree(cand, nof); json.dump([], open(os.path.join(nof, 'learned_fixtures.json'), 'w'))
    r = run(live, 'propose', '--js', js, '--code', nof, '--issue', 'x', '--summary', 'x')
    check('propose refuses a fix with no new test', r.returncode == 1 and 'must add a test' in r.stdout, r.stdout[-300:])
    # 3. propose: tests pass on the candidate, replay runs, live code untouched
    r = run(live, 'propose', '--js', js, '--code', cand, '--issue', found[0]['sig'], '--summary', 'Read "experience of 6+ years" as 6 (was unstated).')
    check('propose accepts a passing fix', r.returncode == 0, r.stdout[-600:] + r.stderr[-300:])
    P = json.load(open(os.path.join(js, 'fixes', 'pending.json')))
    check('proposal is waiting for approval', P['fixes'][0]['status'] == 'proposed' and P['fixes'][0]['id'] == 'F1')
    check('live code unchanged before approval', 'experience(?:\\s+of)?' not in open(os.path.join(live, 'lib.py')).read())
    check('the same issue is not raised again while waiting', not ISS.collect_issues(js, tmp, rows, {url: dict(min_yrs=6, label='6', evidence=TEXT)}, [], {}, {}))
    # 4. approve -> apply -> live code has the fix and the permanent test
    r = run(live, 'approve', 'F1', '--js', js)
    check('approve applies the fix', "'F1', 'applied'" in r.stdout, r.stdout[-400:] + r.stderr[-300:])
    check('live lib.py now has the fix', 'experience(?:\\s+of)?' in open(os.path.join(live, 'lib.py')).read())
    lf = json.load(open(os.path.join(live, 'learned_fixtures.json')))
    check('learned test is permanent in the live code', any(f['input'] == TEXT for f in lf))
    r = subprocess.run([sys.executable, '-I', os.path.join(live, 'selftest.py')], capture_output=True, text=True)
    check('live self-test passes with the new test', r.returncode == 0 and 'PASS LEARNED F1' in r.stdout, r.stdout[-300:])
    check('changelog records the approval', 'F1 (approved by the user)' in open(os.path.join(live, 'CHANGELOG.md')).read())
    # 5. reject: never proposed again
    rows2 = [dict(url='https://example.com/job/2', company='B', title='PM', yrs_parser=3, comp_parser_top=None)]
    i2 = ISS.collect_issues(js, tmp, rows2, {'https://example.com/job/2': dict(min_yrs=4, label='4', evidence='e')}, [], {}, {})
    c2 = os.path.join(tmp, 'c2'); shutil.copytree(live, c2)
    lf2 = json.load(open(os.path.join(c2, 'learned_fixtures.json'))) + [dict(id='F2', kind='tf', input='Product Manager, Card', expected=True)]
    json.dump(lf2, open(os.path.join(c2, 'learned_fixtures.json'), 'w'))
    r = run(live, 'propose', '--js', js, '--code', c2, '--issue', i2[0]['sig'], '--summary', 'test reject')
    r = run(live, 'reject', 'F2', '--js', js, '--why', 'not needed')
    check('reject recorded', 'F2 rejected' in r.stdout, r.stdout)
    check('a rejected issue is never raised again', not ISS.collect_issues(js, tmp, rows2, {'https://example.com/job/2': dict(min_yrs=4, label='4', evidence='e')}, [], {}, {}))
print('SELF-REPAIR TEST', 'OK' if not FAILS else f'FAILED ({len(FAILS)}): ' + '; '.join(FAILS))
sys.exit(1 if FAILS else 0)
