"""Verified US corporate-action scopes. Raw SEC search records are retained.

Review rows bind parent/child CIKs and tickers to original filings. A dossier
projection is deterministic and does not turn a scheduled date into completion.
"""
import copy
import re

SEC = "https://www.sec.gov/Archives/edgar/data/"
# parent, parent CIK, child, child CIK, legal name, aliases, evidence source,
# filing date, status, record date, distribution date, parent shares, child shares.
REVIEWED = [
    ("KBR","1357615","TZIC","2101664","Trinzic, Inc",["Trinzic","Mission Technology Solutions"],
     "1357615/000114036126048343/ef20087755_ex99-1.htm","2026-12-16","approved","2026-12-28","2027-01-04",2,1,
     "KBR Board of Directors Approves Spin-Off of Trinzic","one share of Trinzic common stock for every two shares of KBR common stock",
     ["0001140361-26-048343"],80.1),
    ("CTVA","1755672","VYLR","2128626","Vylor Inc",["Vylor"],
     "1755672/000119312526414490/ck0001755672-20260929.htm","2026-10-05","completed","2026-09-24","2026-10-01",1,1,
     "completed its previously announced separation into two independent, publicly traded companies","one share of Vylor Common Stock for every share of Corteva common stock",
     [],100),
    ("MIDD","769520","MFP","2088281","Midera Food Processing, Inc",["Midera","Middleby Food Processing"],
     "2088281/000119312526295649/d25601d8k.htm","2026-07-06","completed","2026-06-26","2026-07-06",1,1,
     "Middleby completed the Spin-off","one share of Company common stock for every one share of Middleby common stock",[],100),
    ("HON","773840","HONA","2089271","Honeywell Aerospace Inc",["Honeywell Aerospace","Aerospace Technologies"],
     "773840/000077384026000084/hon-20260625.htm","2026-06-29","completed","2026-06-15","2026-06-29",2,1,
     "Honeywell completed the Spin-Off","one share of Aerospace Common Stock for every two shares of Honeywell Common Stock",["0000773840-26-000084"],100),
    ("FDX","1048911","FDXF","2082247","FedEx Freight Holding Company, Inc",["FedEx Freight","FedEx Freight Holding"],
     "1048911/000104891126000105/fdx-20260531.htm","2026-07-20","completed","2026-05-15","2026-06-01",2,1,
     "As a result of the Spin-Off, effective June 1, 2026","one share of FedEx Freight common stock for every two shares of FedEx common stock",["0001104659-26-011069"],80.1),
    ("ANAB","1370053","TRAX","2091349","First Tracks Biotherapeutics, Inc",["First Tracks Biotherapeutics"],
     "1370053/000119312526164330/d120122d8k.htm","2026-04-20","completed","2026-04-06","2026-04-20",1,1,
     "completed the previously announced separation","one share of First Tracks Biotherapeutics’ common stock for every one share of Company common stock",[],100),
    ("APTV","1521332","VGNT","2078008","Versigent Limited",["Versigent","Versigent PLC"],
     "1521332/000152133226000037/aptv-20260401.htm","2026-04-06","completed","2026-03-17","2026-04-01",3,1,
     "completed the previously announced separation","one ordinary share of Versigent for every three ordinary shares of the Company",[],100),
    ("HON","773840","SOLS","2064953","Solstice Advanced Materials Inc",["Solstice Advanced Materials","Solstice","Advanced Materials"],
     "773840/000077384026000013/hon-20251231.htm","2026-02-17","completed","2025-10-17","2025-10-30",4,1,
     "completed the spin-off of its Advanced Materials business","one share of Solstice common stock for every four shares of Honeywell common stock",["0000773840-24-000091"],100),
    ("SPGI","64040","MBGL","2090312","Mobility Global Inc",["Mobility Global","S&P Global Mobility"],
     "64040/000110465926080005/tm2619099d1_ex99-1.htm","2026-07-02","completed","2026-06-15","2026-07-01",1,1,
     "S&P GLOBAL INC. COMPLETES SEPARATION OF MOBILITY GLOBAL INC.","one share of Mobility Global common stock for every share of S&P Global common stock",["0000064040-26-000049"],100),
    ("REZI","1740332","ADIG","2105139","ADI Global Distribution Inc",["ADI Global Distribution","ADI"],
     "1740332/000121390026084874/ea0300189-8k_resideo.htm","2026-08-04","completed","2026-07-20","2026-08-03",2,1,
     "The Exchange and the Distribution were completed on August 3, 2026","one share of ADI common stock for every two shares of Resideo common stock",[],100),
]
# The earlier parent announcement supplied CTVA ratio; completion is independently confirmed.
RATIO_SOURCES={"CTVA":(SEC+"30554/000119312526391369/d71834d8k.htm","2026-09-15")}
NON_DISTRIBUTIONS={
    ("1782303","0001193125-26-507016"):{"kind":"merger", "url":SEC+"1782303/000119312526507016/d103009d8k.htm",
        "reason":"Boundless Bio acquired Serapha Bio and renamed itself; reverse split and merger consideration are not a share distribution to the existing issuer's holders."}
}

def merger_only(text):
    """A closed acquisition/stock conversion is not a spin-off by keyword coincidence.
    Do not reject filings describing an explicit distribution or a concurrent spin-off.
    """
    text=re.sub(r'\s+',' ',text or '')
    acquisition=bool(re.search(r'\b(?:consummated|completed|closed)\s+(?:the\s+)?(?:previously announced\s+)?(?:acquisition|merger)\b',text,re.I))
    conversion=bool(re.search(r'converted into the right to receive|reverse (?:stock )?split|exchange ratio.{0,60}merger agreement',text,re.I))
    affirmative_spin=bool(re.search(r'\b(?:completed|approved|declared|will effect|effected)\b[^.;]{0,90}\b(?:spin[- ]off|pro rata (?:dividend|distribution))\b|\bdistribut(?:e|ed|ion)\b[^.;]{0,120}\bshares\b[^.;]{0,100}\b(?:shareholders|stockholders|holders of record)\b',text,re.I))
    return acquisition and conversion and not affirmative_spin


def _key(s):
    s=re.sub(r'\([^)]*\)','',s or '').lower()
    s=re.sub(r'\b(?:incorporated|corporation|company|limited|inc|corp|co|ltd|plc)\b','',s)
    return re.sub(r'[^a-z0-9]','',s)

def _original(url):
    return bool(re.fullmatch(r'https://www\.sec\.gov/Archives/edgar/data/\d+/\d{18}/[\w.-]+',url or ''))

def _parent_mention(child_proofs, parent):
    # Only explicit holder/distributor references, not generic names or cross-
    # mention in a press release, are sufficient to auto-reassign an issuer.
    names=[parent.get("ticker",""),parent.get("name","").split("  (")[0]]
    names=[re.escape(n.strip()) for n in names if len(n.strip())>=3]
    if not names:return False
    pattern=r'\b(?:distribut\w*|spin[- ]off|separat\w*)\b[^.;]{0,150}(?:\b(?:by|from|of|to)\s+(?:the\s+)?(?:'+ '|'.join(names)+r')\b|\b(?:'+ '|'.join(names)+r')\s+(?:common stock|shareholders|stockholders))'
    return any(_original(p.get("url")) and re.search(pattern,(p.get("quote","")+" "+p.get("identityQuote","")),re.I)
               for p in child_proofs)

def _moving(c,predicate):
    selected=[p for p in c.get("filingEvidence",[]) if predicate(p)]
    ids={p.get("accession") for p in selected if p.get("accession")}
    urls={p.get("url") for p in selected if p.get("url")}
    anns=[a for a in c.get("announcements",[]) if a.get("adsh") in ids or a.get("url") in urls]
    c["filingEvidence"]=[p for p in c.get("filingEvidence",[]) if p not in selected]
    c["announcements"]=[a for a in c.get("announcements",[]) if a not in anns]
    return selected, anns

def _add_child_sources(parent,proofs,anns,name,ticker,old_events,child):
    from spinoff_events import merge_evidence, target_key
    for p in proofs:
        p.update(targetName=name,targetTicker=ticker,issuerIsTarget=True)
    parent["filingEvidence"]=merge_evidence(parent.get("filingEvidence",[]),proofs)
    # A source URL from a child CIK must never be rebuilt using the parent CIK.
    seen={a.get("url") for a in parent.get("announcements",[])}
    for a in anns:
        if a.get("url") and a["url"] not in seen:
            parent.setdefault("announcements",[]).append({k:v for k,v in a.items() if k not in ("adsh","primaryDocument")})
            seen.add(a["url"])
    evidence_urls={p.get("url") for p in proofs}
    for ev in old_events.values():
        if ev.get("parentTicker")==child.get("ticker") and (_key(ev.get("targetName"))==_key(name)
          or (ev.get("evidence") or {}).get("url") in evidence_urls
          or any(a.get("url") in evidence_urls for a in ev.get("announcements",[]))):
            parent.setdefault("_linkedEventIds",{}).setdefault(target_key(name),[]).extend([ev["id"],*ev.get("mergedIds",[])])

def project_us_companies(companies,old_events):
    from spinoff_events import merge_evidence, RULE_VERSION, TYPE_RULE_VERSION
    from datetime import date as dt_date
    from spinoff_identity import IDENTITY_VERSION
    rows=copy.deepcopy(companies)
    by_ticker={c.get("ticker"):c for c in rows}
    excluded=[]
    for c in rows:
        cik=str(c.get("cik","")).lstrip("0")
        keys={a for (i,a),_ in NON_DISTRIBUTIONS.items() if i==cik}
        keys.update(p.get("accession") for p in c.get("filingEvidence",[]) if p.get("accession") and p.get("usTransactionType")=="merger" and _original(p.get("url")))
        if not keys:continue
        c["filingEvidence"]=[p for p in c.get("filingEvidence",[]) if p.get("accession") not in keys]
        c["announcements"]=[a for a in c.get("announcements",[]) if a.get("adsh") not in keys]
        if not c["filingEvidence"] and not c["announcements"]:excluded.append(c)
    for row in REVIEWED:
        pt,pc,ct,cc,name,aliases,path,date,status,rd,dd,ps,cs,quote,rquote,extra,pct=row
        parent,child=by_ticker.get(pt),by_ticker.get(ct)
        if not parent or str(parent.get("cik","")).lstrip("0")!=pc:continue
        keys={_key(n) for n in [name,*aliases]}
        matching=lambda p: _original(p.get("url")) and (_key(p.get("targetName")) in keys or p.get("accession") in extra)
        for p in parent.get("filingEvidence",[]):
            if matching(p):
                p.update(targetName=name,targetTicker=ct,targetAliases=aliases,usTransactionType="spinoff")
        if child and str(child.get("cik","")).lstrip("0")==cc:
            selected,anns=_moving(child,matching)
            _add_child_sources(parent,selected,anns,name,ct,old_events,child)
            if selected and not child.get("filingEvidence") and not child.get("announcements"):excluded.append(child)
        url=SEC+path
        kind="actual" if status=="completed" else "scheduled"
        date_text=lambda d: dt_date.fromisoformat(d).strftime("%B %d, %Y").replace(" 0"," ")
        ratio_url,ratio_date=RATIO_SOURCES.get(pt,(url,date))
        anchor={"status":status,"quote":quote,"url":url,"date":date,
                "title":f"SEC verified {pt} / {ct} spin-off",
                "targetName":name,"targetTicker":ct,"targetAliases":aliases,"identityQuote":name,
                "identityKind":"entity","identityVersion":IDENTITY_VERSION,"identityReason":"reviewed_corporate_action",
                "distributedEntity":True,"separatedEntity":True,"issuerIsTarget":False,
                "dates":{"recordDate":{"date":rd,"quote":date_text(rd),"kind":kind},
                         "distributionDate":{"date":dd,"quote":date_text(dd),"kind":kind}},
                "ruleVersion":RULE_VERSION,"typeVersion":TYPE_RULE_VERSION,"method":"reviewed",
                "usTransactionType":"spinoff",
                "distributionRatio":{"parentShares":ps,"targetShares":cs,"quote":rquote,"url":ratio_url,"sourceDate":ratio_date},
                "distributionPercent":pct}
        parent["filingEvidence"]=merge_evidence(parent.get("filingEvidence",[]),[anchor])
    # Future issuer filings can be attributed without a new review row only when
    # the actual child identity and explicit parent distribution agree uniquely.
    for child in rows:
        if child in excluded:continue
        self_key=_key(child.get("name"))
        proofs=[p for p in child.get("filingEvidence",[]) if _original(p.get("url")) and self_key
                and _key(p.get("targetName"))==self_key and p.get("identityQuote")]
        if not proofs:continue
        parents=[p for p in rows if p is not child and p not in excluded and p.get("cik") and child.get("cik") and str(p["cik"]).lstrip("0")!=str(child["cik"]).lstrip("0")
                 and _parent_mention(proofs,p) and any(_original(x.get("url")) and x.get("identityQuote")
                     and _key(x.get("targetName"))==self_key and not x.get("issuerIsTarget")
                     and (not x.get("targetTicker") or x["targetTicker"]==child.get("ticker")) for x in p.get("filingEvidence",[]))]
        if len(parents)!=1:continue
        parent=parents[0];name=proofs[0]["targetName"];ticker=child["ticker"]
        for p in parent.get("filingEvidence",[]):
            if _key(p.get("targetName"))==self_key and _original(p.get("url")):
                p["targetTicker"]=ticker
        selected,anns=_moving(child,lambda p:p in proofs)
        _add_child_sources(parent,selected,anns,name,ticker,old_events,child)
        if not child.get("filingEvidence") and not child.get("announcements"):excluded.append(child)
    return [c for c in rows if c not in excluded]
