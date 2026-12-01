import re, json, datetime
PARSER_VERSION='v2.2'  # 2026-11-30: title filter, US test, 'or' alternatives, inline preferred cues, range parser
NUMW={'one':1,'two':2,'three':3,'four':4,'five':5,'six':6,'seven':7,'eight':8,'nine':9,'ten':10,'eleven':11,'twelve':12,'thirteen':13,'fourteen':14,'fifteen':15,'sixteen':16,'seventeen':17,'eighteen':18,'nineteen':19,'twenty':20}
NUM=r'(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty)'
REQH=re.compile(r"(basic|minimum|required)\s+qualifications|\brequirements\b|what you['’]?ll need|what you need|what you['’]?ll bring|what you bring|\byou have\b|who you are|must[- ]haves?|\bqualifications\b|about you|you['’]re a fit|you will have|what we['’]re looking for|we['’]re looking for",re.I)
PREH=re.compile(r"\bpreferred\b|\bbonus\b|nice[- ]to[- ]haves?|\bpluses\b|\bideally\b|\bplus if\b|\bdesired\b|\bextra credit\b|would be (a )?plus|is a plus",re.I)
NEUH=re.compile(r"what you['’]?ll do|responsibilities|about the (role|team|job)|about us|benefits|compensation|pay range|salary range|the role\b|what we offer|perks",re.I)
YRE=re.compile(r"(?:(at least|minimum(?: of)?|over|more than|min\.?)\s+)?(?:\(?(?:(?<=[A-Za-z:])(?=\d)|\b)"+NUM+r"\b\)?\s*(?:\(\d{1,2}\)\s*)?(?:\+|plus)?\s*(?:(?:-|–|—|to)\s*(\d{1,2})\s*\+?\s*)?(?:or more\s+|or greater\s+|minimum\s+)?(?:years?|yrs?)\b['’]?|(a decade))",re.I)
CTX_AFTER=re.compile(r"^\W{0,4}(of|in|as|with|across|working|applied|designing|developing|total|professional|relevant|related|hands-on|industry|experience|exp\b|leading|managing|building|product|pm\b|full[- ]time|post|progressive|direct|combined|work|practical|demonstrated|proven|owning|delivering|shipping|driving|technical|software|b2b|saas|consumer|fintech|payments|people)",re.I)
IGN=re.compile(r"\bago\b|\bold\b|for (more than|over|nearly|almost) \d+ years|sabbatical|\bafter\b|of service|service award|anniversar|\bevery\b|founded|anniversar|history|in business|contract|roadmap|runway|within|vest|warranty|tenure at|-year|year plan|years? (from|after) (now|start)|cliff|term\b",re.I)
TOOL=re.compile(r"\b(sql|python|java|javascript|tableau|looker|excel|jira|salesforce|sap|aws|azure|gcp|snowflake|spark|c\+\+|figma|amplitude|mixpanel|r programming|coding|programming)\b",re.I)
PPL=re.compile(r"(people|team) manage|managing (a team|teams|people|product managers|pms|direct reports|other)|manag(ing|ement of|ed) (product )?(managers|teams|people|a team)|direct reports|leading (a team|teams) of|line manage",re.I)
PMS=re.compile(r"product manag|product manager|\bpm\b|product role|product owner|product experience|in product|product development|product leadership|product strategy",re.I)
TOT=re.compile(r"professional|work experience|industry|overall|total|full[- ]time|post[- ]|career",re.I)
MBA_ALT=re.compile(r"^[^.;\n]{0,25}?\bor\s+"+NUM+r"\s*\+?\s*(?:years?)?\s*(?:of [^,;)]{0,30})?\s*(?:with|if you have|given|for candidates with|plus)\s+(?:an?\s+)?(?:mba|master|advanced|graduate|ph\.?d)",re.I)
MBA_PRE=re.compile(r"(master['’]?s?|mba|advanced degree|graduate degree|ph\.?d\.?)\s*(degree)?\s*(in [a-z ,()&/]{0,140})?\s*(and|with|plus|\+)\s*(a minimum of |at least |minimum )?$",re.I)
BA_PRE=re.compile(r"(bachelor['’]?s?|ba|bs|undergraduate|bachelor's degree)\s*(degree)?\s*(in [a-z ,()&/]{0,140})?\s*(and|with|plus|\+)\s*(a minimum of |at least |minimum )?$",re.I)
def nv(s):
    s=s.lower()
    return NUMW.get(s, int(s) if s.isdigit() else None)
def sections(text):
    marks=[]
    for rx,lab in ((REQH,'required'),(PREH,'preferred'),(NEUH,'unlabeled')):
        for m in rx.finditer(text):
            # 2026-10-30: 'Preferred/Desired Qualifications' is a preferred heading; the bare 'qualifications' word must not re-open a required section
            if lab=='required' and re.search(r"(preferred|desired|bonus|additional|nice[- ]to[- ]have)\W{0,3}$",text[max(0,m.start()-25):m.start()],re.I): continue
            marks.append((m.start(),lab))
    marks.sort(); return marks
def sec_at(marks,pos):
    s='unlabeled'
    for p,l in marks:
        if p<=pos: s=l
        else: break
    return s
def statements(text):
    text=re.sub(r'\s+',' ',text or '')
    marks=sections(text); out=[]
    for m in YRE.finditer(text):
        if m.group(4): n=10; lo=n
        else:
            n=nv(m.group(2)); 
            if n is None: continue
            lo=n
        if lo==0 or lo>25: continue
        after=text[m.end():m.end()+90]; before=text[max(0,m.start()-60):m.start()]
        seg=text[max(0,m.start()-40):m.end()+60]
        if text[m.end():m.end()+1]=='-' : continue
        if re.match(r"^\s*(ago|old)\b",after,re.I): continue
        if not CTX_AFTER.search(after) and not re.search(r"experience(?:\s+of)?\W{0,3}$",before,re.I): continue
        if IGN.search(text[max(0,m.start()-25):m.end()+25]) and not re.search(r'experience',after[:40],re.I): continue
        sentence=re.split(r'[.;\n•(]',after)[0][:90]  # 2026-11-30: '(6+ years preferred)' no longer marks the number before it as preferred
        # 2026-11-15: whitespace is flattened, so a following 'PREFERRED QUALIFICATIONS' heading must not leak into this sentence's inline cues
        sentence=re.split(r"\b(?:preferred|basic|minimum|required|desired)\s+qualifications\b",sentence,flags=re.I)[0]
        sec=sec_at(marks,m.start())
        # inline preferred cue just before
        if re.search(r"(preferred|ideally|bonus|nice to have|plus)\W{0,20}$",before,re.I): sec='preferred'
        if re.search(r"\b(is a plus|an? (strong |big |huge |major )?plus|preferred|nice to have|is desirable|desired)\b",sentence,re.I): sec='preferred'
        first=sentence[:45]
        if TOOL.search(first) and not PMS.search(first): subj='tool'
        elif PPL.search(sentence) or PPL.search(before[-30:]): subj='people_mgmt'
        elif PMS.search(sentence): subj='pm'
        elif TOT.search(sentence) or TOT.search(before[-25:]): subj='total'
        elif re.search(r"experience|exp\b",sentence,re.I): subj='total'
        else: subj='domain'
        cond=None; alt=None
        # 2026-11-30: '3 years in PM, or 6 years in a related field' - an 'or' alternative never raises the minimum
        if re.search(r"\bor\s+(?:alternatively\s+|equivalently\s+)?(?:at least\s+|a minimum of\s+)?$",before[-30:],re.I): cond='or'
        # 2026-11-17: degree clause can name a long field list ('Master's degree in CS, Engineering, Business Administration, MIS (MIS) or a related field and 1 year') - look back to the start of the sentence, up to 220 chars
        blong=re.split(r'[.;!?]\s',text[max(0,m.start()-220):m.start()])[-1]
        if MBA_PRE.search(before) or MBA_PRE.search(blong): cond='mba'
        elif BA_PRE.search(before) or BA_PRE.search(blong): cond='ba'
        ma=MBA_ALT.search(after)
        if ma: alt=nv(ma.group(1))
        out.append(dict(n=lo,sec=sec,subj=subj,cond=cond,alt=alt,pos=m.start(),ev=text[max(0,m.start()-30):m.end()+50].strip()))
    # drop statements that are actually the alt number inside a MBA_ALT phrase (already captured)
    return out
def years(text,low=False):
    st=statements(text)
    req=[s for s in st if s['sec'] in('required','unlabeled') and s['subj']!='tool']
    if any(s['cond']!='or' for s in req): req=[s for s in req if s['cond']!='or']
    pref=[s for s in st if s['sec']=='preferred' and s['subj']!='tool']
    tools=[s for s in st if s['subj']=='tool']
    if not req:
        if pref: return dict(min_yrs=None,label='unstated (pref %d)'%max(s['n'] for s in pref),basis='preferred',evidence=ev(max(pref,key=lambda s:s['n'])),confidence='low' if low else 'high',tools=[s['n'] for s in tools])
        return dict(min_yrs=None,label='unstated',basis='',evidence='',confidence='low' if low else 'high',tools=[s['n'] for s in tools])
    mba=[s for s in req if s['cond']=='mba']; alts=[s for s in req if s['alt']]
    plain=[s for s in req if s['cond'] is None]
    wo=max([s['n'] for s in req if s['cond']!='mba'] or [0])
    top=max(req,key=lambda s:s['n'] if s['cond']!='mba' else -1)
    vals=sorted(set(s['n'] for s in req if s['cond']!='mba'))
    if mba or alts:
        mv=[s['n'] for s in mba]+[ (s['alt'] if s['alt'] else s['n']) for s in req if s['cond'] is None]
        mbaval=max(mv) if mv else wo
        if mbaval<wo:
            lab='%d (MBA; %d w/o)'%(mbaval,wo); g=mbaval
        else: lab=str(wo); g=wo
    else:
        g=wo; lab=str(wo)
    conf='high'
    if len(vals)>1:
        conf='medium'; lab+=' (also says %s)'%', '.join('%d+'%v for v in vals if v!=wo)
    if low: conf='low'
    return dict(min_yrs=g,label=lab,basis='%s/%s'%(top['subj'],top['sec']),evidence=ev(top),confidence=conf,tools=[s['n'] for s in tools])
def ev(s):
    w=s['ev'].split(); return ' '.join(w[:18])
# comp
_M=r"(\d{1,3}(?:,\d{3})+|\d{5,7}|\d{2,3}(?:\.\d+)?\s?[kK])"
CRE=re.compile(r"\$\s?"+_M+r"(?:\.\d{2})?\s*(?:USD|annually|per year|/yr|a year|/year)?\s*(?:-|–|—|to|and)\s*(?:USD\s*)?\$?\s?"+_M+r"(?:\.\d{2})?(?!\s*(?:CAD|GBP|EUR|AUD|SGD|INR|C\$))")
CRE2=re.compile(r"(?<![\d$])(\d{2,3},\d{3})\s*(?:-|–|—|to)\s*(\d{2,3},\d{3})\s*USD")
CRE3=re.compile(r"minimum (?:base )?(?:salary|pay)[^$]{0,80}\$\s?"+_M+r"[^$]{0,120}?maximum (?:base )?(?:salary|pay)[^$]{0,60}\$\s?"+_M,re.I)
def money(s):
    s=s.replace(',','').replace(' ','')
    return float(s[:-1])*1000 if s[-1] in 'kK' else float(s)
def parse_range(s):
    """2026-11-30: Step B comp text -> (lo, hi) in dollars, or None. Handles '$150,000-$200,000', '150K-200K', '150.5K - 200K', '$185K', 'up to 210k'."""
    s=(s or '').replace(',','')
    v=[]; has_k=bool(re.search(r"\d\s*[kK]\b",s))
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*([kK]\b)?",s):
        n=float(m.group(1)); n=n*1000 if (m.group(2) or (has_k and n<1000)) else n  # '150-200K' -> both in K; '401(k)' is not pay
        if 30000<=n<=1500000: v.append(int(n))
    if not v: return None
    if len(v)==1: return (v[0],v[0])
    lo,hi=min(v[:2]),max(v[:2]); return (lo,hi)
CAX=re.compile(r"california|san francisco|bay area|los angeles|san jose|\bca\b|sf\b|zone ?1|tier ?1|palo alto|mountain view|sunnyvale|irvine|santa monica|san diego",re.I)
def comp(text,ca=False):
    text=re.sub(r'\s+',' ',text or ''); rs=[]
    for m in list(CRE.finditer(text))+list(CRE2.finditer(text))+list(CRE3.finditer(text)):
        lo,hi=money(m.group(1)),money(m.group(2))
        if lo<40000 or hi>1500000 or hi<lo: continue
        rs.append((lo,hi,text[max(0,m.start()-140):m.start()]))
    if not rs: return None
    used='highest US range'
    pick=None
    if ca:
        c=[r for r in rs if CAX.search(r[2][-90:])]
        if c: pick=max(c,key=lambda r:r[1]); used='California range'
    if not pick:
        pick=max(rs,key=lambda r:r[1]); used='only range' if len(rs)==1 else 'highest US range'
    return dict(lo=int(pick[0]),hi=int(pick[1]),used=used,n=len(rs))
# location
STATES='AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC'
USCODE=re.compile(r"\bUSA?\b|\bU\.S\.?|(?:,|\s|-)\s?(?:"+STATES+r")\b(?![a-z])")
USRE=re.compile(r"united states|alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new hampshire|new jersey|new mexico|new york|north carolina|north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|south carolina|south dakota|tennessee|texas|utah|vermont|virginia|washington|wisconsin|wyoming|san francisco|seattle|chicago|boston|los angeles|atlanta|denver|austin|dallas|miami|charlotte|bay area|silicon valley|nyc|brooklyn|palo alto|mountain view|sunnyvale|menlo park|cupertino|redmond|bellevue|san jose|san diego|irvine|santa monica|culver city|plano|phoenix|salt lake|philadelphia|pittsburgh|minneapolis|detroit|houston|nashville|raleigh|portland|columbus|st\.? louis|kansas city|tampa|orlando|jersey city|richmond|mclean|reston|arlington|wilmington|baltimore|cambridge, ma|burlingame|los gatos|oakland|pasadena",re.I)
NONUS=re.compile(r"canada|toronto|vancouver|montreal|ottawa|calgary|london|\buk\b|united kingdom|england|scotland|ireland|dublin|india|bangalore|bengaluru|hyderabad|pune|chennai|gurugram|gurgaon|noida|mumbai|delhi|singapore|germany|berlin|munich|frankfurt|hamburg|france|paris|spain|madrid|barcelona|netherlands|amsterdam|poland|warsaw|krakow|brazil|são paulo|sao paulo|sao carlos|mexico|argentina|buenos aires|colombia|bogota|japan|tokyo|china|shanghai|beijing|shenzhen|hong kong|taiwan|taipei|korea|seoul|australia|sydney|melbourne|israel|tel aviv|portugal|lisbon|lithuania|vilnius|bulgaria|sofia|romania|bucharest|hungary|budapest|czech|prague|sweden|stockholm|denmark|copenhagen|norway|oslo|finland|helsinki|switzerland|zurich|italy|milan|belgium|brussels|austria|vienna|philippines|manila|malaysia|kuala lumpur|cyberjaya|selangor|indonesia|jakarta|vietnam|thailand|bangkok|\buae\b|dubai|abu dhabi|saudi|riyadh|egypt|cairo|nigeria|lagos|kenya|nairobi|south africa|cape town|johannesburg|new zealand|auckland|chile|santiago|peru|lima|costa rica|uruguay|montevideo|emea|apac|latam|europe|estonia|tallinn|latvia|riga|serbia|belgrade|ukraine|kyiv|greece|athens|turkey|istanbul|edinburgh|manchester|luxembourg|guadalajara|monterrey|cork|belfast|barcelona|tbilisi|armenia|yerevan|pakistan|karachi|lahore|bangladesh|dhaka|sri lanka|colombo|qatar|doha|bahrain|kuwait|morocco|ghana|accra|puerto rico",re.I)
USX=re.compile(r"(?i:united states)|\bUSA?\b|\bU\.S\.?(?=\W|$)|\[US\]")
AMBIG_CC={'CA','DE','IL','IN','CO','AR','GA','PA','MA','ID'}  # US state codes that are also country codes
CA_PROV=re.compile(r",\s*(ON|BC|QC|AB|MB|NS|NB|NL|PE|SK|Ontario|British Columbia|Quebec|Alberta)\b,?\s*(Canada|CA)?\s*$")
def us(loc):
    """True = US, False = not US, None = can't tell.
    2026-11-30: a foreign city followed by a code that is also a country code is not US ('Berlin, DE', 'Tel Aviv, IL',
    'Hyderabad, IN', 'Toronto, ON, CA'); a US town named after a foreign place still is ('London, KY', 'Lake Zurich, IL');
    a multi-location list that names any US place is US."""
    loc=loc or ''
    if re.search(r",\s*([a-z]{2})\s*$",loc) and not re.search(r",\s*us\s*$",loc): return False
    single=';' not in loc and ' or ' not in loc
    m=re.search(r",\s*([A-Z]{2}),\s*([A-Z]{2})\s*$",loc)  # 'City, ST, CC'
    if single and m and m.group(2)!='US': return False
    if single and CA_PROV.search(loc): return False
    if USX.search(loc): return True
    strong=bool(USRE.search(loc))
    code=USCODE.search(loc)
    n=NONUS.search(loc)
    if strong: return True
    if code and n:
        cc=re.search(r"(?:,|\s|-)\s?([A-Z]{2})\b(?![a-z])",loc)
        if n.start()==0 and cc and cc.group(1) in AMBIG_CC: return False
        return True
    if code: return True
    if n: return False
    return None  # unknown (e.g. bare Remote)
def wd_loc(lt,path):
    if re.search(r"multiple|^\s*\d+\s+locations",lt or '',re.I):
        m=re.search(r"/job/([^/]+)/",path or '')
        if m: return m.group(1).replace('-',' ')
    return lt
def bucket(loc):
    l=(loc or '')
    if re.search(r"california|, ?CA\b|\bCA\b|san francisco|bay area|los angeles|san jose|palo alto|mountain view|sunnyvale|menlo park|irvine|santa monica|oakland|san diego|cupertino|culver city|los gatos|burlingame|redwood city|san mateo|foothill ranch|newport beach|costa mesa|orange county|pasadena|glendale|burbank|santa clara|emeryville|berkeley|sacramento|san bruno|playa vista|el segundo|long beach|torrance|santa ana|anaheim|fremont|milpitas",l,re.I): return 'CA'
    if re.search(r"remote",l,re.I): return 'Remote'
    if re.search(r"new york|nyc|brooklyn|manhattan",l,re.I): return 'NYC'
    return 'US-Other'
def wd_age(s):
    s=(s or '').lower()
    if '30+' in s: return None
    if 'today' in s: return 0
    if 'yesterday' in s: return 1
    m=re.search(r'(\d+)\s*day',s)
    if m: return int(m.group(1))
    m=re.search(r'(\d+)\s*week',s)
    if m: return 7*int(m.group(1))
    return 'unk'
def rel_age(s):
    s=(s or '').lower()
    if re.search(r'just now|today|hour|minute|moments',s): return 0
    if re.search(r'yesterday|\ba day ago',s): return 1
    m=re.search(r'(\d+)\+?\s*days?',s)
    if m: return int(m.group(1))
    m=re.search(r'(\d+)\+?\s*weeks?',s)
    if m: return 7*int(m.group(1))
    if re.search(r'\ba week',s): return 7
    m=re.search(r'(\d+)\+?\s*months?',s)
    if m: return 30*int(m.group(1))
    if re.search(r'\ba month',s): return 30
    return None
def gh_age(row,today):
    fp=row.get('first_published') or row.get('updated_at')
    d=datetime.date.fromisoformat(fp[:10]); return (today-d).days
# title filter (same regexes as the browser prelude P.tf)
# 2026-11-30: added 'Lead, Product', 'Product Growth/Strategy Manager', 'Manager - Product', 'Manager I, Product'.
# A title that plainly says product manager / product owner / PM only loses to HARD (internship words); the SOFT list
# ('support', 'developer', 'student', ...) now only removes titles that do not say PM ('Engineering Manager, Product').
INC=re.compile(r"product\s+(manager|management|mgr|mgmt|owner|lead|operations|ops|activation|marketing)|\bpm\b|\bapm\b|manager,?\s+product\b|head of product|director.{0,20}product|product.{0,6}director|\bvp\b.{0,12}product|vice president.{0,20}product|group product|principal product|product strategy (&|and) operations|rotational product|product accelerator|product leader|lead,?\s+product\b|product\s+(&\s+|and\s+)?(growth|strategy)\s+manager|manager\s*[-–—,:]\s*product\b|manager\s+(i{1,3}|[1-3]),?\s+product\b",re.I)
STRONG=re.compile(r"product\s+(manager|management|mgr|owner)|\bpm\b|\bapm\b|product\s+(&\s+|and\s+)?(growth|strategy)\s+manager",re.I)
HARD=re.compile(r"\bintern\b|internship|summer|co-op",re.I)
EXC=re.compile(r"\bengineers?\b|software engineer|engineering manager|developer|designer|design manager|\bproduction\b|counsel|legal|attorney|paralegal|hardware|\bplant\b|\bintern\b|internship|summer|co-op|\bstudent\b|support|excellence|enablement|recruit|scientist|architect",re.I)
def tf(t):
    t=t or ''
    if not INC.search(t) or HARD.search(t): return False
    return bool(STRONG.search(t)) or not EXC.search(t)
