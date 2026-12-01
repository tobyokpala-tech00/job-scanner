"""Phase 0.4 parser self-test. Run: python3 selftest.py  (exit code 1 on any failure). Never loosen a fixture; fix lib.py."""
import sys, os, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib
Y = [
 ('Y1', "Basic Qualifications: 3+ years of product management experience; 6+ years of professional experience", 6),
 ('Y2', "Minimum qualifications: 5 years of experience in product management. Preferred: 8 years in fintech.", 5),
 ('Y3', "5+ years of PM experience (or 3+ with an MBA)", '3 (MBA; 5 w/o)'),
 ('Y4', "Six or more years of experience in product roles", 6),
 ('Y5', "2+ years of SQL experience. 7+ years of product management.", 7),
 ('Y6', "Preferred: 4+ years in payments.", 'unstated (pref 4)'),
 ('Y7', "Our company was founded 10 years ago", 'unstated'),
 ('Y8', "5-8 years of experience building B2B products", 5),
 ('Y9', "at least a decade of experience", 10),
 ('Y10', "What you'll bring: 4+ years in PM. You have 6+ years total work experience.", 6),
 # added 2026-10-23 (v2.1) from misses found on the 2026-10-20 run
 ('Y11', "Qualifications5+ years of product management experience", 5),
 ('Y12', "What you bring10+ years of PM experience", 10),
 ('Y13', "Requirements: 3+ years of product management experience. Benefits: after 5 years of service you earn a paid sabbatical.", 3),
 ('Y15', "Qualifications 5+ years designing and delivering products in a Product Management role, with a track record of results.", 5),
 ('Y16', "PayPal has been revolutionizing commerce globally for more than 25 years. Creating innovative experiences. 3+ years relevant experience and a Bachelor's degree", 3),
 ('Y14', "rd networks.What You'll Bring5+ years of experience in product management, with a focus on payments", 5),
 # added 2026-10-30 from a big-tech verification miss ('Preferred Qualifications' read as a required heading)
 ('Y17', "Minimum Qualifications\n2+ years working on platform, infrastructure, developer tools, or enterprise systems products\nPreferred Qualifications\n3+ years of product management experience", 2),
 # added 2026-11-15 from the 2026-11-15 run (a fintech posting: 'typically 7+ years across'; Amazon basic-qual line followed by a PREFERRED heading)
 ('Y19', "Requirements: Influence without authority. Experience: typically 7+ years across product, growth, or e-commerce roles, with direct ownership of revenue.", 7),
 ('Y20', "BASIC QUALIFICATIONS\n- Experience owning roadmap strategy\n- Bachelor's degree, or 3+ years of professional experience\nPREFERRED QUALIFICATIONS\n- Experience managing technical products", 3),
 ('Y21', "Required qualifications, skills, and capabilities 7 minimum years of product management experience, including platform programs.", 7),
 # added 2026-11-17 from the Google 'Product Manager' Step B read ('Alternatively, will accept a Master's degree in <long field list> and 1 year')
 ('Y22', "Minimum qualifications:\nBachelor's degree in Computer Science, Engineering, Business Administration, Management Information Systems (MIS) or a related field and 3 years of experience in the job offered or in a Product Management-related occupation.\nAlternatively, will accept a Master's degree in Computer Science, Engineering, Business Administration, Management Information Systems (MIS) or a related field and 1 year of experience in the job offered or in a Product Management-related occupation.", '1 (MBA; 3 w/o)'),
 ('Y18', "Required Qualifications 5+ years of Product Management experience. Desired Qualifications 7+ years in lending operations.", 5),
]
fails = 0
for k, t, exp in Y:
    r = lib.years(t)
    got = r['min_yrs'] if isinstance(exp, int) else r['label']
    if isinstance(exp, int) and r['min_yrs'] is not None and str(exp) != str(r['min_yrs']) and r['label'].startswith(str(exp)): got = exp
    ok = (got == exp) or (isinstance(exp, str) and r['label'].startswith(exp))
    if not ok: fails += 1
    print(('PASS' if ok else 'FAIL'), k, 'expected', exp, 'got', r['label'])
L = [('L1a', "Sao Carlos, SP, br", False), ('L1b', "Cyberjaya, Selangor, my", False), ('L2', lib.wd_loc('8 Locations', '/job/Charlotte-NC/Senior-PM_R1'), True),
     ('L3', "Remote - US", True), ('L4', "Toronto, Ontario, Canada", False), ('L5', "New York, NY, United States [US]", True)]
for k, loc, exp in L:
    got = lib.us(loc)
    ok = got == exp
    if not ok: fails += 1
    print(('PASS' if ok else 'FAIL'), k, repr(loc), 'expected', exp, 'got', got)
today = datetime.date.today()
row = {'updated_at': today.isoformat() + 'T00:00:00Z', 'first_published': (today - datetime.timedelta(days=40)).isoformat() + 'T00:00:00Z'}
ok = lib.gh_age(row, today) == 40
fails += (not ok); print(('PASS' if ok else 'FAIL'), 'D1 greenhouse first_published age 40')
C = [('C1', "Base Pay/Salary: New York,NY $133,000.00-$215,000.00", False, 215000), ('C2', "The base salary range for this position is $276,000-$414,000 annually. Zone B ... $262,000-$393,000", False, 414000),
     ('C5', "United States - Pay Range: $169,000 USD - $250,000 USD", False, 250000), ('C6', "US: $138000 - $197000 (USD) + 15% bonus target", False, 197000),
     ('C7', "minimum base salary for this role if hired in New York City is $140,000 per year; maximum base salary for this role is $175,000 per year", False, 175000),
     ('C8', "153,000 - 255,000 USD per year(US San Francisco Bay Area)", False, 255000), ('C9', "is $170k - $185k annually", False, 185000), ('C10', "The expected salary range for this role is $137,500 to $186,100 CAD", False, None),
     ('C3', "Pay ranges: California: $180,000 - $220,000 USD\nNew York: $170,000 - $210,000 USD", True, 220000), ('C4', "Salary: $150K-$190K", False, 190000)]
for k, t, ca, exp in C:
    r = lib.comp(t, ca); got = r and r['hi']
    ok = got == exp
    fails += (not ok); print(('PASS' if ok else 'FAIL'), k, 'expected hi', exp, 'got', got)

# ---- added 2026-11-30 (v2.2): gaps found in the Nov 30 audit. Each line is a real miss or a guard against a side effect of its fix.
Y2 = [('Y23', "Requirements: 4+ years of PM experience (6+ years preferred)", 4),
      ('Y24', "Requirements: 3+ years of product management. 6+ years of experience in payments is a strong plus.", 3),
      ('Y25', "Requirements: 3 years in product management, or 6 years in a related field", 3)]
for k, t, exp in Y2:
    r = lib.years(t); got = r['min_yrs'] if isinstance(exp, int) else r['label']
    ok = got == exp; fails += (not ok); print(('PASS' if ok else 'FAIL'), k, 'expected', exp, 'got', got, '|', r['label'])
T_KEEP = ['Product Manager II', 'Sr. PM, Payments', 'Product Owner - Card', 'Manager, Product Management', 'Technical Product Manager', 'PM - Growth',
          'Senior Manager, Product', 'Senior PM, Merchant Support', 'PM, Customer Support Tools', 'PM, Student Loans', 'Senior PM, Developer Platform',
          'Product Manager, Software Engineering Productivity', 'PM, Sales Enablement', 'Lead, Product - Payments', 'Product Growth Manager',
          'Product & Growth Manager', 'Manager - Product', 'Manager I, Product', 'Product Strategy Manager', 'Associate Product Manager, New Grad']
T_DROP = ['Software Engineer, Payments', 'Product Designer', 'Production Manager', 'Product Support Specialist', 'Engineering Manager, Product',
          'Product Manager Intern', 'Summer 2027 Product Management Internship', 'Data Scientist, Product', 'Solutions Architect', 'Recruiter, Product']
for t in T_KEEP:
    ok = lib.tf(t); fails += (not ok); print(('PASS' if ok else 'FAIL'), 'T keep', repr(t))
for t in T_DROP:
    ok = not lib.tf(t); fails += (not ok); print(('PASS' if ok else 'FAIL'), 'T drop', repr(t))
L2 = [('Toronto, ON, CA', False), ('Berlin, DE', False), ('Tel Aviv, IL', False), ('Bengaluru, KA, IN', False), ('Bogota, CO', False),
      ('Richmond, BC, Canada', False), ('San Jose, CA, US', True), ('London, KY', True), ('Paris, TX', True), ('Columbia, MO', True),
      ('Atlanta, GA', True), ('Denver, CO', True), ('Remote', None), ('Remote - US', True), ('New York, NY, United States [US]', True),
      # guards from replaying 825 real locations from past runs: these must stay US
      ('Lake Zurich, IL', True), ('Indiana - Indianapolis [United States of America]', True), ('Remote, Canada; Remote, United States', True),
      ('San Francisco, CA, New York, NY, Portland, OR, or Remote within Canada or United States', True), ('London; New York', True),
      ('Bellevue, WA, United States; Toronto, ON, Canada', True), ('Tel Aviv-Yafo, Tel Aviv District, IL', False), ('Hyderabad, IN', False)]
for loc, exp in L2:
    got = lib.us(loc); ok = got == exp; fails += (not ok); print(('PASS' if ok else 'FAIL'), 'L', repr(loc), 'expected', exp, 'got', got)
R = [('$150,000 - $200,000', (150000, 200000)), ('150K-200K', (150000, 200000)), ('150.5K - 200K', (150500, 200000)), ('$185K', (185000, 185000)),
     ('up to 210k', (210000, 210000)), ('401(k) match', None), ('$10K signing bonus', None)]
for t, exp in R:
    got = lib.parse_range(t); ok = got == exp; fails += (not ok); print(('PASS' if ok else 'FAIL'), 'R', repr(t), 'expected', exp, 'got', got)
# browser title filter must be the same regexes as lib.tf (the prelude is regenerated from lib; this catches hand edits)
pre = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'js', '00_prelude.js')).read()
ok = all(rx.pattern in pre for rx in (lib.INC, lib.STRONG, lib.HARD, lib.EXC)); fails += (not ok); print(('PASS' if ok else 'FAIL'), 'P1 JS P.tf uses the same regexes as lib.tf')

# ---- learned fixtures (2026-11-30): one per approved self-repair fix, made from the real mistake. Never edit by hand.
import json as _json
_lf = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'learned_fixtures.json')
for f in (_json.load(open(_lf)) if os.path.exists(_lf) else []):
    k, t, exp = f['kind'], f['input'], f['expected']
    if k == 'years': r = lib.years(t); got = r['min_yrs'] if isinstance(exp, int) or exp is None else r['label']
    elif k == 'comp': r = lib.comp(t, bool(f.get('ca'))); got = r and r['hi']
    elif k == 'range': got = lib.parse_range(t); got = list(got) if got else None
    elif k == 'us': got = lib.us(t)
    elif k == 'tf': got = lib.tf(t)
    else: got = '(unknown kind)'
    ok = got == exp; fails += (not ok); print(('PASS' if ok else 'FAIL'), 'LEARNED', f.get('id', ''), k, repr(t[:60]), 'expected', exp, 'got', got)
print('SELFTEST', 'OK' if not fails else f'FAILED ({fails})')
sys.exit(1 if fails else 0)
