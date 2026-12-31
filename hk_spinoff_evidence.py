"""Audited HKEX evidence repairs. Raw issuer archive is retained; projection only.

New documents continue to flow through existing parsing. Explicit parent
relationships and earlier legal-name variants below are bounded to the
original verified filings, not fuzzy issuer matching.
"""
import re
from urllib.parse import urlparse

def extract_hk_ratio(text, target, aliases=()):
    """Read only an explicit, target-bound ratio, not payout estimates."""
    from spinoff_events import filing_text,target_key
    text=filing_text(text)
    token=r'(?:[0-9]+(?:,[0-9]{3})*(?:\.[0-9]+)?|[一二三四五六七八九十])'
    mapping=dict(zip('一二三四五六七八九十',range(1,11)))
    def number(v):return mapping[v] if v in mapping else float(v.replace(',',''))
    pattern=r'每(?:持有|持有之)('+token+r')股[^。；]{0,40}?(?:獲發|获发|可獲|可获|獲分派|获分派)('+token+r')(?:股|個|个|份)[^。；]{0,50}'
    names=[target_key(n) for n in [target,*aliases] if n and len(n)>=3 and n not in ('本公司','本集團','公司','集團','分拆公司')]
    matches=[]
    for m in re.finditer(pattern,text):
        q=m.group()
        if not any(n in target_key(q) for n in names):continue
        if re.search('不合資格|不合资格|假設|假设|舉例|举例|上限',q):continue
        a,b=number(m[1]),number(m[2])
        if 0<a<10**9 and 0<b<10**9:matches.append((a,b,q))
    if len({(a,b) for a,b,q in matches})!=1:return None
    a,b,q=matches[0]
    return dict(parentShares=a,targetShares=b,quote=q)

def source(path):
    return 'https://www1.hkexnews.hk/listedco/listconews/sehk/'+path+'.pdf'

def proof(path,date,title,name,quote,*,ticker='',status='announced',kind='entity',identity_quote=None,dates=None,ratio=None,listing=None):
    from spinoff_events import classify_hk_type, RULE_VERSION
    from spinoff_identity import IDENTITY_VERSION
    p=dict(url=source(path),date=date,title=title,targetName=name,targetTicker=ticker,
           targetAliases=[],identityQuote=identity_quote or quote,identityKind=kind,
           status=status,quote=quote,method='verified_hkex',ruleVersion=RULE_VERSION,
           identityVersion=IDENTITY_VERSION,dates=dates or {})
    if ratio:p['distributionRatio']=ratio
    if listing:p.update(listingType=classify_hk_type([listing]),typeQuote=listing)
    return p

def dated(date,quote,kind='actual'):
    return dict(date=date,quote=quote,kind=kind)

def audited_documents():
    fund='越秀房地產投資信託基金'
    f='越秀房產基金'
    ratio={'parentShares':1000,'targetShares':122,'quote':'每名合資格股東於記錄日期每持有1,000股股份可獲122個基金單位'}
    y1=proof('2026/1123/2026112301662_c','2026-11-23','以越秀房地產投資信託基金的基金單位實物分派',fund,
             ratio['quote'],ticker='00405.HK',kind='instrument',status='record_set',
             identity_quote='「越秀房產基金」指越秀房地產投資信託基金，其基金單位於聯交所主板上市（股份代號：00405）',
             dates={'recordDate':dated('2026-12-10','記錄日期 二〇二六年十二月十日（星期四）','scheduled')},ratio=ratio,listing='實物分派')
    y1['targetAliases']=[f]
    q='越秀地產於二○二六年十二月十八日根據實物分派分派合共491,097,935個基金單位'
    y2=proof('2026/1218/2026121801596_c','2026-12-18','重大基金單位持有人作出實物分派的更新',fund,q,
             ticker='00405.HK',kind='instrument',status='completed',
             identity_quote='越秀地產股份有限公司（股份代號：00123）實物分派越秀房產基金的基金單位',
             dates={'distributionDate':dated('2026-12-18',q)},listing='實物分派')
    y2.update(identitySourceUrl=y1['url'],identitySourceDate=y1['date'],identityQuote=y1['identityQuote'],targetAliases=[f])
    y3=proof('2026/1218/2026121801119_c','2026-12-18','以越秀房地產投資信託基金的基金單位的實物分派方式派付特別股息',fund,
             '有關向合資格股東作出分派的越秀房產基金相關基金單位證書已於二〇二六年十二月十八日寄發',
             ticker='00405.HK',kind='instrument',listing='實物分派')
    y3.update(identitySourceUrl=y1['url'],identitySourceDate=y1['date'],identityQuote=y1['identityQuote'],targetAliases=[f])
    s='青島上實中心之若干商業物業權益'
    q='本集團建議透過商業不動產投資信託架構（「REIT」）將位於中華人民共和國（「中國」）之青島上實中心之若干商業物業權益進行分拆'
    sh=proof('2026/1222/2026122200281_c','2026-12-22','有關青島物業之商業不動產投資信託之建議分拆及單獨上市',s,q,kind='business',
             listing='REIT 公開募集之封閉式不動產證券投資基金之基金份額於上海證券交易所獨立上市')
    q='建議資產置換將導致置出附屬公司之業務獨立上市，並根據PN15之適用條文構成分拆'
    dairy=proof('2026/1109/2026110901104_c','2026-11-09','有關資產置換交易及建議分拆的須予披露交易','賽科星及其附屬公司（置換後）',q,
                kind='business',identity_quote='「分拆集團」指於建議分拆完成後，賽科星及其附屬公司（不包括置入附屬公司，但包括置出附屬公司）',
                listing='建議分拆：資產置換、業務獨立上市')
    # Existing NEEQ trading code refers to Saikexing itself, not a newly
    # listed Hong Kong target. Do not represent it as a new target ticker.
    fz=proof('2026/0626/2026062601537_c','2026-06-26','建議分拆子公司並於香港聯合交易所有限公司主板獨立上市的進展公告',
             '复星安特金（成都）生物制药股份有限公司','2026年6月26日，本公司接獲通知，復星安特金已於當日通過其聯席保薦人向香港聯交所提呈上市申請',
             status='approved',identity_quote='关于分拆所属子公司复星安特金（成都）生物制药股份有限公司（以下简称“复星安特金”）至香港联合交易所有限公司',
             listing='香港聯合交易所有限公司主板獨立上市')
    fz['targetAliases']=['复星安特金','复星安特金（成都）生物制药有限公司']
    zj=proof('2026/0322/2026032200148_c','2026-03-22','截至2025年12月31日止年度業績公告','紫金黃金國際有限公司',
             '紫金黃金國際有限公司（「本公司」）股份於2025年9月30日成功於香港聯合交易所有限公司主板上市',ticker='02259.HK',status='completed',
             dates={'listingDate':dated('2025-09-30','股份於2025年9月30日成功於香港聯合交易所有限公司主板上市')},
             listing='香港聯合交易所有限公司主板上市')
    d=proof('2026/0212/2026021200100_c','2026-02-12','東風汽車集團股份有限公司分派嵐圖股份之建議','嵐圖汽車科技股份有限公司',
            '東風汽車集團股份有限公司分派嵐圖股份之建議',ticker='07489.HK',
            listing='以介紹方式於香港聯合交易所主板上市 實物分派')
    d['targetAliases']=['嵐圖']
    dr=proof('2026/0212/2026021201387_c','2026-02-12','嵐圖汽車股份以介紹方式上市','嵐圖汽車科技股份有限公司',
             '持有一股東風集團股份H股的持有人將獲得0.3552608股本公司H股',ticker='07489.HK',
             ratio={'parentShares':1,'targetShares':0.3552608,'quote':'持有一股東風集團股份H股的持有人將獲得0.3552608股本公司H股'},
             listing='以介紹方式於香港聯合交易所有限公司主板上市')
    dr['issuerIsTarget']=True
    ct=proof('2026/1026/2026102601288_c','2026-10-26','港澳文旅股份之建議分拆及以介紹方式上市','中旅港澳文旅控股有限公司',
             '合資格股東將有權就於記錄日期每持有四股股份獲發一股港澳文旅股份',ticker='01821.HK',status='record_set',
             dates={'recordDate':dated('2026-11-20','確定享有分派權利的記錄日期將為二零二六年十一月二十日','scheduled'),
                    'listingDate':dated('2026-11-26','預期港澳文旅股份於聯交所開始買賣 二零二六年十一月二十六日','scheduled')},
             ratio={'parentShares':4,'targetShares':1,'quote':'每持有四股股份獲發一股港澳文旅股份'},listing='以介紹方式於聯交所主板獨立上市')
    ctc=proof('2026/1202/2026120200507','2026-12-02','Monthly Return of Equity Issuer on Movements in Securities for November 2026','中旅港澳文旅控股有限公司',
             'Stock code (if listed) 01821 — Listed on the exchange Yes',ticker='01821.HK',status='completed',
             identity_quote='CTG Hongkong and Macao Culture and Tourism Holding Limited 中旅港澳文旅控股有限公司 Stock code: 01821',listing='以介紹方式於聯交所主板獨立上市')
    # Monthly return confirms actual listed status, not the exact trading date.
    ctc['typeQuote']=ct['typeQuote'];ctc['typeSourceUrl']=ct['url']
    tiger=proof('2026/1109/2026110901108_c','2026-11-09','有關方達控股公司私有化及分拆交易之須予披露及關連交易','方達控股公司（私有化後資產重組）',
             '財團成員同意真誠合作並盡合理最大努力以實施分拆交易（包括資產重組、所有權調整及股權轉讓）',
             kind='business',identity_quote='中國境外的非目標資產及非目標負債（Acme Bioscience, Inc. 除外）將由 Frontage Research 或其子公司持有')
    tiger['listingType']=dict(code='private_restructuring',exchange_zh='不适用',exchange_en='N/A',label_zh='私有化资产重组·非上市分派',label_en='Private restructuring',is_reit=False)
    tiger['typeQuote']=tiger['quote']
    jx=proof('2026/0430/2026043004591_c','2026-04-30','關於擬籌劃控股子公司分拆上市的提示性公告','江西省江銅銅箔科技股份有限公司',
             '本公司擬籌劃分拆江銅銅箔至聯交所上市',identity_quote='控股子公司江西省江銅銅箔科技股份有限公司（「江銅銅箔」）',listing='分拆江銅銅箔至聯交所上市')
    jx['targetAliases']=['江銅銅箔']
    leo=proof('2026/0401/2026040104407_c','2026-04-01','有關建議分拆及建議分派之最新消息','Leoch Energy Inc',
              '經諮詢其建議分拆的顧問，分拆公司於考慮現時市場及監管狀況等多項因素後，決定於現階段不進行建議分拆及建議於美國證券交易所上市',
              status='paused',identity_quote='‘‘SpinCo’’ Leoch Energy Inc, an exempted limited liability company',listing='建議分拆及建議於美國證券交易所上市')
    leo.update(identitySourceUrl=source('2025/1212/2025121200388'),identitySourceDate='2025-12-15',
               identityReferences=['2025-02-12','2025-12-15','2025-12-31','2026-01-13','2026-02-02','2026-02-27','2026-03-10'])
    return dict(leo=leo,jx=jx,ct=ct,ctc=ctc,tiger=tiger,y1=y1,y2=y2,y3=y3,sh=sh,dairy=dairy,fz=fz,zj=zj,d=d,dr=dr)

def apply_hk_evidence(projected, old_events, as_of):
    from spinoff_events import merge_evidence, source_url, target_key
    # Archived and fixture snapshots must not receive evidence dated after
    # their source-collection time. Match exact known original filing URLs.
    if not as_of or as_of[:10]<'2026-12-22':return projected
    docs=audited_documents()
    by={c.get('ticker'):c for c in projected}
    def has_source(c,p):
        return any(source_url(a)==p['url'] for a in c.get('announcements',[])) or any(q.get('url')==p['url'] for q in c.get('filingEvidence',[]))
    def attach(c,p):
        c['filingEvidence']=merge_evidence(c.get('filingEvidence',[]),[p])
        if not any(source_url(a)==p['url'] for a in c.get('announcements',[])):
            c.setdefault('announcements',[]).append(dict(url=p['url'],title=p.get('title') or '公司公告（档案依据）',date=p['date']))
    def move(child,parent,proofs):
        if not child:return
        for p in proofs:attach(parent,p)
        # Keep historical watch IDs from the corrected child dossier.
        name=target_key(proofs[0]['targetName'])
        ids=parent.setdefault('_linkedEventIds',{}).setdefault(name,[])
        for e in old_events.values():
            if e.get('parentTicker')==child.get('ticker'):ids.extend([e['id'],*e.get('mergedIds',[])])
        projected.remove(child)
    # Parent and target from the linked two issuer filings. Both sources
    # remain attached to the correct parent; no raw data is deleted.
    if '00123.HK' in by and has_source(by['00123.HK'],docs['y1']):
        c=by['00123.HK']
        for key in ('y1','y2','y3'):attach(c,docs[key])
        child=by.get('00405.HK')
        if child:
            child_urls={source_url(a) for a in child.get('announcements',[])}
            # Only merge if ALL discovered child headlines identify this same
            # distribution (otherwise preserve its independent transactions).
            if all(re.search('重大基金單位持有人.*實物分派',a.get('title','')) for a in child.get('announcements',[])):
                c['announcements'].extend(a for a in child['announcements'] if source_url(a) not in {source_url(b) for b in c['announcements']})
                move(child,c,[docs['y2']])
                # The initial child notice corroborates the parent terms; attach
                # to this project without manufacturing a new identity.
                for p in child.get('filingEvidence',[]):
                    if p.get('url')==source('2026/1123/2026112301696_c'):
                        attach(c,{**p,**{k:docs['y1'][k] for k in ('targetName','targetTicker','targetAliases','identityKind','identityQuote')},
                                  'identitySourceUrl':docs['y1']['url'],'identitySourceDate':docs['y1']['date']})
    for ticker,key in [('00363.HK','sh'),('09858.HK','dairy'),('02196.HK','fz'),('02899.HK','zj'),('00308.HK','ct'),('00308.HK','ctc'),('03347.HK','tiger'),('00358.HK','jx'),('00842.HK','leo')]:
        if ticker in by and (has_source(by[ticker],docs[key]) or key=='ctc' and has_source(by[ticker],docs['ct']) or key=='zj' and any(q.get('url')==source('2025/1008/2025100802075_c') for q in by[ticker].get('filingEvidence',[]))):attach(by[ticker],docs[key])
    # Former name is explicitly linked in the same company's prior resolution
    # and new HKEX filing. Carry only source-backed variants into one group.
    if '03347.HK' in by and has_source(by['03347.HK'],docs['tiger']):
        for p in by['03347.HK'].get('filingEvidence',[]):
            if re.search('方達控股公司私有化及分拆交易',p.get('title','')):
                p.update(targetName=docs['tiger']['targetName'],identityKind='business',
                         identityQuote=docs['tiger']['identityQuote'],identitySourceUrl=docs['tiger']['url'],identitySourceDate=docs['tiger']['date'])
    if '02196.HK' in by and has_source(by['02196.HK'],docs['fz']):
        c=by['02196.HK']; p=docs['fz']; names={target_key(n) for n in [p['targetName'],*p['targetAliases']]}
        for q in c['filingEvidence']:
            if target_key(q.get('targetName')) in names:
                q['targetName']=p['targetName'];q['targetAliases']=list(set(q.get('targetAliases',[])+p['targetAliases']))
                q.update(identitySourceUrl=p['url'],identitySourceDate=p['date'],identityQuote=p['identityQuote'])
    if '07489.HK' in by and has_source(by['07489.HK'],docs['dr']):
        c=by.get('00489.HK')
        if c is None:
            c=dict(ticker='00489.HK',stockCode='00489',stockName='東風汽車集團股份有限公司',announcements=[],filingEvidence=[])
            projected.append(c)
        child=by['07489.HK']
        # Exact self-listing files proved in original child and parent documents.
        completion=[p for p in child.get('filingEvidence',[]) if p.get('listingCompletionVersion') and p.get('targetTicker')=='07489.HK' and target_key(p.get('targetName'))==target_key(docs['d']['targetName'])]
        if completion and all(source_url(a)==docs['dr']['url'] for a in child.get('announcements',[])):
            attach(c,docs['d']); move(child,c,[docs['dr'],*completion])
    return projected

