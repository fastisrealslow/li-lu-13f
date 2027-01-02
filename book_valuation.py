"""Source-backed conventional P/E and tangible book inputs, independent of ROC/EV."""
import re
from datetime import datetime, timezone
from hashlib import sha256
from urllib.parse import urlsplit
from magic_formula import OFFICIAL_HOSTS, number

LABELS = {
    'netProfit': '归母净利润',
    'priorNetProfit': '上年同期归母净利润',
    'parentEquity': '归母权益',
    'intangibles': '商誉及其他无形资产账面值（合并口径）',
    'nonordinaryEquity': '归母权益内非普通股资本',
}

def validate_book_valuation(company):
    v = company.get('bookValuation')
    if not v:
        return
    for kind, p in v.items():
        if kind not in ('annual', 'interim'):
            raise ValueError('Unknown book valuation period')
        if not re.fullmatch(r'\d{4}-(?:12-31|06-30|09-30)', p.get('end', '')):
            raise ValueError('Invalid valuation period end')
        if kind == 'annual' and not p['end'].endswith('12-31') or kind == 'interim' and not p['end'].endswith(('06-30','09-30')):
            raise ValueError('Mismatched valuation period')
        source=company['sources'].get(p.get('sourceId')) or company.get('bookValuationSources',{}).get(p.get('sourceId'))
        if not source:
            raise ValueError('Missing original book valuation report')
        u=urlsplit(source['url'])
        if u.scheme!='https' or u.hostname not in OFFICIAL_HOSTS:
            raise ValueError('Book valuation requires original issuer/SEC/HKEX report')
        if not re.fullmatch(r'[a-f0-9]{64}', p.get('sourceSha256', '')):
            raise ValueError('Missing original book valuation digest')
        needed = {'netProfit','parentEquity','intangibles'}
        if kind == 'interim': needed.add('priorNetProfit')
        if not needed <= p['facts'].keys() or set(p['facts']) - LABELS.keys():
            raise ValueError('Incomplete valuation facts')
        for k, fact in p['facts'].items():
            val=number(fact['value'])
            if k in ('intangibles','nonordinaryEquity') and val < 0:
                raise ValueError('Negative asset deduction')
            if fact.get('sourceId')!=p['sourceId'] or not fact.get('evidence') or not fact.get('label'):
                raise ValueError('Missing valuation row evidence')

def read_book_period(report, sid, end, selectors):
    from personal_reports import extract_recipe
    facts={k:dict(extract_recipe(report,sel,int(end[:4])),sourceId=sid,label=LABELS[k]) for k,sel in selectors.items()}
    return dict(end=end,sourceId=sid,sourceSha256=report.digest,facts=facts)

def refresh_book_valuation(company, profile, cache, original_report, retarget, verify=False, discovery=False):
    """Only refresh on a newly verified annual or explicit report replay.
    A valuation extraction failure does not roll back independently verified
    Greenblatt accounting, nor overwrite trustworthy dated valuation data.
    """
    spec=profile.get('bookValuation')
    if not spec:return False
    latest=max(profile['annuals'],key=lambda p:p['year'])
    if latest.get('months',12)!=12:return False
    v=company.get('bookValuation',{})
    end=latest.get('end',str(latest['year'])+'-12-31')
    sid=latest['sourceId']
    annual_current=v.get('annual',{}).get('end')==end and v['annual'].get('sourceId')==sid
    if annual_current and not verify and not discovery:return False
    # retarget the valuation-specific row expressions without modifying
    # the formula profile / original financial statement inputs.
    tmp=dict(year=spec['year'],sourceId=spec['sourceId'],selectors=spec['selectors'],cashLike={})
    new=retarget(tmp,latest['year'],sid)
    if not annual_current or verify:
        report=original_report(company['sources'][sid]['url'],cache)
        a=read_book_period(report,sid,end,new['selectors'])
        replacement=dict(v,annual=a)
    else:
        replacement=dict(v)
    if replacement.get('interim',{}).get('end','')<=end:replacement.pop('interim',None)
    elif verify and spec.get('interim'):
        inter=spec['interim']; si=inter['sourceId']
        sources=company.get('bookValuationSources',{})
        source=company['sources'].get(si) or sources.get(si)
        if source:
            r=original_report(source['url'],cache)
            replacement['interim']=read_book_period(r,si,inter['end'],inter['selectors'])
    new_source=None; new_interim=None
    # A separate official HKEX lookup only becomes necessary in the reporting
    # season for the next comparable period. Do not query on every weekend
    # when the latest dated interim is already present.
    template=spec.get('interim')
    target_year=latest['year']+1
    if discovery and template:
        suffix=template['end'][4:]
        target_end=str(target_year)+suffix
        release_month=8 if suffix=='-06-30' else 11
        today=datetime.now(timezone.utc).date()
        if replacement.get('interim',{}).get('end','')<target_end and (today.year,today.month)>=(target_year,release_month):
            filing=discover_book_interim(company,target_year,suffix,template.get('sourceTitle',''))
            if filing:
                url=filing['url'];si=company['id']+'-book-'+target_end+'-'+sha256(url.encode()).hexdigest()[:8]
                tmpi=dict(year=int(template['end'][:4]),sourceId=template['sourceId'],selectors=template['selectors'],cashLike={})
                si_spec=retarget(tmpi,target_year,si);r=original_report(url,cache)
                replacement['interim']=read_book_period(r,si,target_end,si_spec['selectors'])
                new_source={si:dict(url=url,kind='financial_results',title=filing['title'],sha256=r.digest)}
                new_interim=dict(sourceId=si,end=target_end,selectors=si_spec['selectors'],sourceTitle=filing['title'])
    candidate=dict(company,bookValuation=replacement)
    if new_source:candidate['bookValuationSources']={**company.get('bookValuationSources',{}),**new_source}
    validate_book_valuation(candidate)
    company['bookValuation']=replacement
    if new_source:
        company['bookValuationSources']=candidate['bookValuationSources'];spec['interim']=new_interim
    spec.update(year=latest['year'],sourceId=sid,selectors=new['selectors'])
    return True


def discover_book_interim(company, year, suffix, prior_title=''):
    """Find the issuer's comparable interim/quarterly statement, never a forecast."""
    hk=next((l['ticker'] for l in company['listings'] if l['ticker'].endswith('.HK')),None)
    if not hk:return None
    from fetch_spinoff import get_opener
    from hk_listing_completion import issuer_lookup, issuer_filings
    op=get_opener();code=hk.split('.')[0].zfill(5)
    issuer=next((x for x in issuer_lookup(code,op,'EN') if x['code']==code),None)
    if not issuer:return None
    found=[]
    for r in issuer_filings(issuer,op,'EN'):
        title=r.get('title','')
        if str(year) not in title or not r.get('date','').startswith(str(year)):
            continue
        if re.search(r'Notice|Board meeting|Trading update|Forecast|Summary|Cancellation',title,re.I):
            continue
        if suffix=='-06-30':
            if not re.search(r'Interim (?:Results|Report)|Half.Year Results',title,re.I):continue
        elif suffix=='-09-30':
            if not re.search(r'Third Quarter.*(?:Result|Financial)|Nine Months.*September 30',title,re.I):continue
        else:continue
        if not r.get('url','').startswith('https://www1.hkexnews.hk/'):continue
        found.append(r)
    # Favor the same document type used by the verified selector, and a
    # later official amendment among same-type filings.
    prefer_report='report' in prior_title.lower() and 'results' not in prior_title.lower()
    return max(found,key=lambda r:(('report' in r['title'].lower() and 'results' not in r['title'].lower())==prefer_report,r.get('date','')),default=None)
