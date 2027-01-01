"""Evidence-bound HK cash privatisation research. No inferred successful exit."""
import argparse, copy, hashlib, io, json, math, re
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo
from price_storage import atomic

SFC='https://www.sfc.hk/en/Regulatory-functions/Corporates/Takeovers-and-mergers/'
CURRENT=SFC+'offer-periods'; PAST=SFC+'past-offer-periods'; HKEX='https://www1.hkexnews.hk'
RULE_VERSION=3
OUT=Path('hk_privatization.json'); TERMINAL={'completed','failed','withdrawn'}
RANK={'announced':0,'preconditions_met':1,'scheme_document':2,'vote_passed':3,'court_sanctioned':4,'closed_unverified':5}
KEYWORDS=('privatisation','privatization','privatise','privatize','delisting','withdrawal of listing','withdrawal of the listing','lapse of the proposal','effective date of the scheme')

def official(url):
    u=urlsplit(url);return u.scheme=='https' and u.netloc in ('www1.hkexnews.hk','www.hkexnews.hk') and bool(re.fullmatch(r'/listedco/listconews/(?:sehk|gem)/\d{4}/\d{4}/[\w.-]+\.pdf',u.path,re.I)) and not u.query and not u.fragment

def get(url,opener=None,data=None):
    req=Request(url,data=data,headers={'User-Agent':'Mozilla/5.0','Accept':'text/html,application/pdf,*/*','Referer':HKEX+'/search/titlesearch.xhtml?lang=EN','Content-Type':'application/x-www-form-urlencoded'})
    with (opener.open(req,timeout=20) if opener else urlopen(req,timeout=20)) as r:b=r.read(24*1024*1024+1)
    if len(b)>24*1024*1024:raise ValueError('Oversized document')
    return b

def norm(s):return re.sub(r'\s+',' ',s).strip()
def iso(s):return datetime.strptime(s.strip(),'%d %b %Y').date().isoformat()
def key(o):return f"HK:{o['code']}:{o['start']}"
def positive(v):return type(v) in (int,float) and math.isfinite(v) and v>0

def parse_sfc(html,past=False):
    from bs4 import BeautifulSoup
    found=False;rows=[]
    for table in BeautifulSoup(html,'html.parser').find_all('table'):
        t=norm(table.get_text(' ',strip=True));closed='Offer period closed on' in t
        if 'Offeree Company' not in t or 'Date of commencement of offer period' not in t or past and not closed:continue
        if not past and not closed:
            p=table.find_parent('div',class_='offer-periods-table')
            if p is not None and p.get('data-target')!='2':continue
        found=True
        for tr in table.find_all('tr'):
            c=[norm(x.get_text(' ',strip=True)) for x in tr.find_all('td',recursive=False)];i=2 if closed else 1
            if len(c)!=(7 if closed else 6) or not re.fullmatch(r'\d{5}',c[i]):continue
            try:rows.append(dict(code=c[i],name=c[0],offeror=c[i+1],start=iso(c[-2]),closed=iso(c[-1]) if closed else None))
            except ValueError:continue
    if not found:raise ValueError('SFC offer table missing')
    return rows

def parse_search(html):
    from bs4 import BeautifulSoup
    soup=BeautifulSoup(html,'html.parser');total=soup.select_one('.total-records');m=re.search(r'(?:Total records found:\s*|共有\s*)(\d+)',total.get_text(' ',strip=True) if total else '',re.I)
    if not m:raise ValueError('Missing HKEX count')
    rows=[]
    for tr in soup.find_all('tr'):
        c=tr.select_one('.stock-short-code');ts=tr.select_one('.release-time')
        if not c or not ts:continue
        cm=re.search(r'\b\d{5}\b',c.get_text(' ',strip=True));tm=re.search(r'\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}',ts.get_text(' ',strip=True))
        if not cm or not tm:continue
        for a in tr.find_all('a',href=True):
            u=urljoin(HKEX,a['href']);title=norm(a.get_text(' ',strip=True))
            if official(u) and len(title)>8:
                rows.append(dict(code=cm[0],date=datetime.strptime(tm[0],'%d/%m/%Y %H:%M').date().isoformat(),title=title,url=u));break
    n=int(m[1]);return n,rows

def query(op,kw,start,end,category=0):
    fields={'lang':'EN','category':str(category),'market':'SEHK','searchType':'1','documentType':'-1','t1code':'10000','t2Gcode':'-2','t2code':'-2','stockId':'-1','from':start.strftime('%Y%m%d'),'to':end.strftime('%Y%m%d'),'MB-Daterange':'0','title':kw}
    n,r=parse_search(get(HKEX+'/search/titlesearch.xhtml?lang=EN',op,urlencode(fields).encode()))
    if n>len(r) and n>=100:
        if start>=end:raise ValueError('HKEX result cap')
        mid=start+(end-start)//2;return query(op,kw,start,mid,category)+query(op,kw,mid+timedelta(days=1),end,category)
    if n and not r:raise ValueError('HKEX count without parseable PDF rows')
    return r

def relevant(title):
    t=title.casefold()
    return not re.search(r'investor presentation|investment presentation|form of proxy|partial (?:cash )?offer',t) and (bool(re.search(r'lapse of (?:the )?(?:proposal|scheme)|effective date of (?:the )?scheme|termination of (?:the )?(?:proposal|scheme)',t)) or bool(re.search(r'privati[sz](?:ation|e)|de-?listing|withdrawal of (?:the )?listing',t) and re.search(r'scheme of arrangement|scheme document|scheme\b|privati[sz](?:ation|e)|take .{1,120} private',t)))

def stage(title,text):
    t=title.casefold();b=norm(text)
    if re.search(r'lapse of (?:the )?(?:proposal|scheme)|(?:proposal|scheme) (?:has )?lapsed',t):return 'failed'
    if re.search(r'termination of (?:the )?(?:scheme|proposal)|(?:scheme|proposal) (?:has been|is) (?:withdrawn|terminated)',t):return 'withdrawn'
    if re.search(r'(?:effective date of (?:the )?scheme|scheme (?:has become|became) effective)',t) and not re.search(r'(?:expected|proposed|indicative)\s+effective date of (?:the )?scheme',t) and re.search(r'scheme\s+(?:has become|became|is now)\s+(?:binding and )?effective',b,re.I):return 'completed'
    if 'sanction of the scheme by the court' in t or 'court sanction' in t:return 'court_sanctioned'
    if re.search(r'fulfil[l]?ment of all (?:of )?the pre-conditions',t):return 'preconditions_met'
    if re.search(r'results? of (?:the )?court meeting',t):
        if re.search(r'(?:scheme|resolution).{0,100}(?:was|were|has been) (?:not approved|not passed)',b,re.I):return 'failed'
        if re.search(r'(?:scheme|resolution).{0,100}(?:was|were|has been) (?:duly )?(?:approved|passed)',b,re.I):return 'vote_passed'
    if 'scheme document' in t and not re.search(r'delay|extension|expected despatch|fulfilment|monthly update|progress',t):return 'scheme_document'
    return 'announced'

def terms(text):
    t=norm(text);hits=[]
    split=list(re.finditer(r'cancellation price of HK\$\s*([\d,.]+) in cash for each scheme share.{0,80}?special dividend of HK\$\s*([\d,.]+) in cash for each share',t,re.I))
    if split:
        values={(float(m[1].replace(',','').rstrip('.')),float(m[2].replace(',','').rstrip('.'))) for m in split}
        if len(values)==1:
            v,div=next(iter(values))
            if positive(v) and positive(div):
                return dict(value=v,currency='HKD',excerpt=split[0][0],cashAlternative=False,specialDividend=div)

    patterns=[r'for (?:each|every)\s+(?:scheme\s+)?share\s+(?:cancelled\s*)?(?:\.\s*){2,}HK\$\s*([\d,.]+)\s+in cash',r'scheme consideration(?: price)?\s+of\s+HK\$\s*([\d,.]+)\s+(?:in cash\s*)?(?:\([^)]{0,100}\)\s*)?(?:for every|for each|per)\s+scheme share',r'cancellation price\s+(?:of\s+)?HK\$\s*([\d,.]+)\s+(?:in cash\s+)?per\s+(?:scheme\s+)?share\b',r'for each\s+(?:scheme\s+)?share\s+(?:cancelled\s*)?[:：.]?\s*HK\$\s*([\d,.]+)\s+in cash',r'HK\$\s*([\d,.]+)\s+in cash\s+(?:for every|for each|per)\s+(?:scheme\s+)?share\b',r'cancellation price(?:\s+of)?\s*[:：]?\s*HK\$\s*([\d,.]+)\s+in cash',r'cash alternative\s*[:：]?\s*cash of HK\$\s*([\d,.]+)\s+for every scheme share',r'cash consideration of HK\$\s*([\d,.]+)\s*(?:\([^)]{0,100}\))?\s*,?\s*as consideration for the transfer of each scheme share',r'scheme consideration of HK\$\s*([\d,.]+)\s*(?:\([^)]{0,100}\))?\s+in cash per scheme share']
    for pat in patterns:
        for m in re.finditer(pat,t,re.I):
            if not re.search(r'\bcash\b',t[max(0,m.start()-100):m.end()+180],re.I):continue
            try:v=float(m[1].replace(',','').rstrip('.'))
            except ValueError:continue
            if positive(v):hits.append((v,m[0]))
    if len({v for v,_ in hits})!=1:return None
    return dict(value=hits[0][0],currency='HKD',excerpt=hits[0][1],cashAlternative='cash alternative' in hits[0][1].casefold(),adjustment='dividend adjustment' in hits[0][1].casefold())

def payment(text):
    """Explicit cash/shareholder despatch deadlines, never inferred receipt dates."""
    t=norm(text)
    amount=r'(?:cancellation price|scheme consideration|cash consideration|cash payment under the scheme|total price under the scheme|cash alternative)'
    action=r'(?:cheques?|payments?|despatch(?:ed|ing)?|dispatch(?:ed|ing)?|electronic bank transfer)'
    boundary=r'(?:on or before|no later than|i\.e\.|latest date (?:for|to))'
    date_rx=r'(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)?[,]?\s*((?:\d{1,2}\s+[A-Za-z]+\s+20\d{2})|(?:[A-Za-z]+\s+\d{1,2},\s+20\d{2}))'
    hits={}
    for m in re.finditer(date_rx,t,re.I):
        # A single bounded sentence/row: do not bridge unrelated payment/record
        # dates or subsequent employee option, trustee and weather provisions.
        prefix=t[max(0,m.start()-500):m.start()]
        prior_dates=list(re.finditer(date_rx,prefix,re.I))
        if prior_dates:prefix=prefix[prior_dates[-1].end():]
        prefix=re.split(r'(?<!\bi)(?<!\bi\.e)\.(?=\s+[A-Z])|;|\f',prefix)[-1]
        anchors=list(re.finditer(amount,prefix,re.I))
        if not anchors:continue
        anchor=anchors[-1];before=prefix[max(0,anchor.start()-170):];tail=prefix[anchor.end():]
        if not re.search(action,before,re.I) or not re.search(boundary,tail,re.I) and not re.search(r'latest date (?:for|to)',before,re.I):continue
        if re.search(r'option cancellation price|share option holders|option proposal|(?:award|rsu|eip|scheme) trustee|weather|rainstorm|cyclone',before,re.I):continue
        if re.search(r'\b(?:record date|board lot|OP closing date|share award|RSU holder)\b',tail,re.I):continue
        for fmt in ('%d %B %Y','%d %b %Y','%B %d, %Y','%b %d, %Y'):
            try:parsed=datetime.strptime(m[1],fmt).date().isoformat()
            except ValueError:continue
            hits[parsed]=dict(date=parsed,excerpt=before+m[0]);break
    return next(iter(hits.values())) if len(hits)==1 else None

def voting(text):
    t=norm(text);a=re.search(r'(?:at least|not less than)\s*75%\s*(?:of the)?\s*(?:votes|voting rights).{0,180}(?:independent|disinterested)',t,re.I);b=re.search(r'(?:not more than|no more than|not exceed|does not exceed|not exceeding)\s*10%\s*(?:of the)?\s*(?:votes|voting rights).{0,160}(?:independent|disinterested)',t,re.I)
    return dict(excerpt=a[0]+' / '+b[0]) if a and b else None

def stake(text):
    m=re.search(r'(?:offeror and (?:the )?parties acting in concert with (?:it|the offeror)|offeror and its concert parties).{0,90}(?:hold|held|control|own)[^.;]{0,150}?(?:representing|approximately|equivalent to)\s*(?:approximately\s*)?(\d{1,2}(?:\.\d+)?)%\s*of (?:the )?(?:total )?(?:issued shares|issued share capital|shares in issue)',norm(text),re.I)
    return dict(value=float(m[1]),excerpt=m[0]) if m else None

def read_pdf(url):
    from pdfminer.high_level import extract_text
    if not official(url):raise ValueError('Invalid HKEX PDF')
    b=get(url)
    if not b.startswith(b'%PDF'):raise ValueError('Not PDF')
    return extract_text(io.BytesIO(b),page_numbers=list(range(12))),hashlib.sha256(b).hexdigest()

def verify(row,reader=read_pdf):
    if not relevant(row['title']):return None
    text,digest=reader(row['url'])
    if not re.search(r'(?:stock|share)\s*codes?\s*[:：]?\s*0*'+str(int(row['code']))+r'\b',text,re.I):
        # A logo may contain the code rather than text. Require exact issuer
        # from HKEX's direct code plus explicit target in both title and PDF.
        target=row.get('offereeName')
        if not target or row.get('sourceIssuerCode')!=row['code'] or not target_named(row['title'],target) or not target_named(norm(text)[:2500],target):return None
    if not re.search(r'privati[sz](?:ation|e)|de-?listing|withdrawal of (?:the )?listing',text,re.I):return None
    p=payment(text)
    if p and p['date']<row['date']:p=None
    return {**row,'sha256':digest,'ruleVersion':RULE_VERSION,'status':stage(row['title'],text),'terms':terms(text),'payment':p,'vote':voting(text),'ownerStake':stake(text)}

def validate_dataset(p):
    if p.get('version')!=1 or not isinstance(p.get('events'),list) or not isinstance(p.get('sourceStatus'),dict):raise ValueError('Invalid dataset')
    seen=set()
    for e in p['events']:
        if e.get('id')!=key(e) or e['id'] in seen or not re.fullmatch(r'\d{5}',e['code']):raise ValueError('Invalid event identity')
        seen.add(e['id']);date.fromisoformat(e['start'])
        if e['status'] not in TERMINAL|set(RANK):raise ValueError('Invalid status')
        t=e.get('terms') or {};docs=e.get('documents',[])
        if t.get('currency')!='HKD' or not positive(t.get('value')) or not t.get('excerpt') or not official(t.get('url','')) or not any(d.get('url')==t['url'] for d in docs):raise ValueError('Terms lack source')
        for d in docs:
            if not official(d['url']) or not (re.fullmatch(r'[0-9a-f]{64}',d.get('sha256') or '') or d.get('verification')=='official_document_review'):raise ValueError('Invalid source')
        for field in ('payment','vote','ownerStake'):
            if e.get(field) and not official(e[field]['url']):raise ValueError('Invalid field source')
        if e.get('payment'):date.fromisoformat(e['payment']['date'])
        for q in [e.get('quote'),*e.get('quoteHistory',[])]:
            if q and (q['currency']!='HKD' or not positive(q['price']) or type(q['time']) is not int or not q.get('source')):raise ValueError('Invalid quote')
    return p

def canonical(v):
    v=re.sub(r'[^a-z0-9]+',' ',v.casefold()).strip()
    return re.sub(r'\s+(?:limited|ltd|inc|plc|corp|corporation)$','',v).strip()

def target_named(text,name):
    target=canonical(name);title=canonical(text)
    return len(target)>=5 and bool(re.search(r'(?:privati[sz]ation of|privati[sz]e|delisting of|withdrawal of listing of) (?:the )?'+re.escape(target)+r'\b',title))

def bind_offeree_rows(offers,rows):
    """A joint filing can be returned under the offeror code only (e.g. HSBC).
    Match explicit privatisation target by SFC legal issuer name, then require
    the target stock code in the PDF in verify(). Never equate a bidder with target.
    """
    out=[]
    for r in rows:
        title=canonical(r['title'])
        targets=[]
        for o in offers:
            if not (o['start']<=r['date'] and (not o.get('closed') or r['date']<=(date.fromisoformat(o['closed'])+timedelta(days=7)).isoformat())): continue
            if target_named(r['title'],o['name']):
                targets.append((o['code'],o['name']))
        targets=sorted(set(targets))
        if len(targets)==1:
            out.append({**r,'code':targets[0][0],'offereeName':targets[0][1],'sourceIssuerCode':r.get('sourceIssuerCode',r['code'])})
        elif not targets:out.append(r)
    return list({(r['code'],r['url']):r for r in out}.values())

def merge(offers,rows,prior,reader=read_pdf):
    by={key(o):o for o in offers};es={e['id']:copy.deepcopy(e) for e in prior.get('events',[])};errors=[]
    for row in sorted(bind_offeree_rows(offers,rows),key=lambda r:(r['date'],r['url'])):
        c=[o for o in offers if o['code']==row['code'] and o['start']<=row['date'] and (not o['closed'] or row['date']<=(date.fromisoformat(o['closed'])+timedelta(days=7)).isoformat())]
        if not c or not relevant(row['title']):continue
        o=max(c,key=lambda x:x['start']);k=key(o);e=es.get(k)
        if e and any(d['url']==row['url'] and d.get('sha256') and d.get('ruleVersion')==RULE_VERSION for d in e['documents']):continue
        try:d=verify(row,reader)
        except Exception as ex:errors.append(f"{row['code']} {row['date']}: {type(ex).__name__}");continue
        if not d or o.get('closed') and row['date']>o['closed'] and d['status'] not in TERMINAL:continue
        if not e:
            if not d['terms']:continue
            e=es[k]={**o,'id':k,'status':'announced','statusDate':d['date'],'statusUrl':d['url'],'documents':[],'quote':None,'quoteHistory':[]}
        e['documents']=[x for x in e['documents'] if x['url']!=d['url']]+[d]
        if d['terms'] and (not e.get('terms') or d['date']>=e['terms']['date']):
            if e.get('terms') and d['date']==e['terms']['date'] and d['terms']['value']!=e['terms']['value']:e['termsConflict']=True
            else:
                first=(e.get('terms') or {}).get('firstAnnouncedDate') or (e.get('terms') or {}).get('date') or d['date']
                e['terms']={**d['terms'],'url':d['url'],'date':d['date'],'firstAnnouncedDate':min(first,d['date'])};e.pop('termsConflict',None)
        for f in ('payment','vote','ownerStake'):
            if d.get(f) and (not e.get(f) or d['date']>=e[f]['sourceDate']):e[f]={**d[f],'url':d['url'],'sourceDate':d['date']}
        if e['status'] not in TERMINAL and (d['status'] in TERMINAL or RANK.get(d['status'],0)>RANK.get(e['status'],0)):
            e.update(status=d['status'],statusDate=d['date'],statusUrl=d['url'])
    for k,e in es.items():
        if k in by:e.update({f:by[k][f] for f in ('name','offeror','closed')})
        if e.get('closed') and e['status'] not in TERMINAL:e.update(status='closed_unverified',statusDate=e['closed'],statusUrl=PAST)
        e['listedCurrent']=k in by and not e.get('closed') and e['status'] not in TERMINAL|{'closed_unverified'}
        e['documents'].sort(key=lambda d:(d['date'],d['url']),reverse=True)
    return sorted(es.values(),key=lambda e:e['start'],reverse=True),errors

def replay_completed_payments(es,reader=read_pdf):
    """Read missing historical deadlines from the original effective filings.
    Do not reopen an event, change its terms, or replace evidence on failure.
    """
    errors=[]
    for e in es:
        if e['status']!='completed' or e.get('payment'):continue
        docs=[d for d in e.get('documents',[]) if d['url']==e.get('statusUrl')]
        for d in docs:
            if d.get('paymentCheckedVersion')==RULE_VERSION:continue
            try:
                text,digest=reader(d['url'])
                if d.get('sha256') and d['sha256']!=digest:raise ValueError('Official document digest changed')
                res=payment(text)
            except Exception as ex:errors.append(f"{e['code']} payment: {type(ex).__name__}");continue
            if res and res['date']>=d['date']:
                d['payment']=res
                e['payment']={**res,'url':d['url'],'sourceDate':d['date'],'basis':'effective_filing_deadline'}
            d['paymentCheckedVersion']=RULE_VERSION
    return errors

def quotes(es,fetch=None):
    if fetch is None:
        from fetch_prices_all import get_hk_prices
        fetch=get_hk_prices
    active=[e for e in es if e['listedCurrent']];q=fetch(sorted({e['code']+'.HK' for e in active})) if active else {}
    for e in active:
        x=q.get(e['code']+'.HK',{});old=e.get('quote') or {}
        if x.get('currency')=='HKD' and positive(x.get('c')) and type(x.get('t')) is int and x['t']>=old.get('time',0):
            r=dict(price=x['c'],currency='HKD',time=x['t'],source=x.get('source',''),url=x.get('sourceURL'))
            e['quote']=r;h={datetime.fromtimestamp(y['time'],ZoneInfo('Asia/Hong_Kong')).date().isoformat():y for y in e.get('quoteHistory',[])};h[datetime.fromtimestamp(r['time'],ZoneInfo('Asia/Hong_Kong')).date().isoformat()]=r;e['quoteHistory']=[h[k] for k in sorted(h)]

# Known documents supplement discovery, not manual prices/status overrides.
BOOTSTRAP=[('00626','2026-09-08','Proposed privatisation of Public Financial Holdings by scheme of arrangement','2026/0908/2026090800612.pdf'),('00626','2026-12-08','Privatisation of Public Financial Holdings: effective date of the scheme and payment of cancellation price','2026/1208/2026120800117.pdf'),('01086','2026-09-27','Proposed privatisation of Goodbaby International Holdings by scheme of arrangement','2026/0927/2026092700021.pdf'),('01086','2026-12-22','Privatisation of Goodbaby International Holdings: lapse of the proposal, the scheme and share option offer','2026/1222/2026122200848.pdf')]

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--days',type=int);a=ap.parse_args();prior=json.loads(OUT.read_text()) if OUT.exists() else {'events':[]}
    now=datetime.now(ZoneInfo('Asia/Hong_Kong'));day=now.date();full=not prior.get('lastFullAttempt') or (day-date.fromisoformat(prior['lastFullAttempt'])).days>=7;history_start=day-timedelta(days=365);start=day-timedelta(days=a.days if a.days is not None else 730 if full else 30)
    current=parse_sfc(get(CURRENT));past=parse_sfc(get(PAST),True)
    by={key(o):o for o in past if o['closed'] and o['closed']>=history_start.isoformat()};by.update({key(o):o for o in current})
    for e in prior['events']:
        by.setdefault(e['id'],{f:e.get(f) for f in ('code','name','offeror','start','closed')})
    from fetch_spinoff import get_opener
    opener=get_opener();rows=[];errs=[]
    for category in (0,1):
        for kw in KEYWORDS:
            try:rows+=query(opener,kw,start,day,category)
            except Exception as ex:errs.append(f'{category} {kw}: {type(ex).__name__}')
    if errs and not rows:raise RuntimeError('HKEX search unavailable; keep prior snapshot')
    rows+=[dict(code=c,date=d,title=t,url=HKEX+'/listedco/listconews/sehk/'+u) for c,d,t,u in BOOTSTRAP]
    es,errors=merge(list(by.values()),list({(r['code'],r['url']):r for r in rows}.values()),prior);errs+=errors;errs+=replay_completed_payments(es)
    live={key(o) for o in current if not o['closed']}
    for e in es:e['listedCurrent']=e['id'] in live and e['status'] not in TERMINAL|{'closed_unverified'}
    try:quotes(es)
    except Exception as ex:errs.append('quotes: '+type(ex).__name__)
    result=dict(version=1,updatedAt=now.isoformat(),sourceStatus=dict(sfc='ok',hkex='partial' if errs else 'ok',warnings=errs,lookbackStart=start.isoformat(),historyLookbackStart=history_start.isoformat() if (day-start).days>=365 else prior.get('sourceStatus',{}).get('historyLookbackStart',history_start.isoformat()),offersChecked=len(by),documentsFound=len(rows)),events=es)
    result['lastFullAttempt']=day.isoformat() if (day-start).days>=365 else prior.get('lastFullAttempt')
    validate_dataset(result);atomic(OUT,(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode());print(f'HK privatisation: {len(es)} verified priced events, {len(rows)} search documents, {len(errs)} warnings');return 1 if errs else 0

if __name__=='__main__':raise SystemExit(main())
