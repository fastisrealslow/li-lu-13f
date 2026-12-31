import copy,unittest
from spinoff_events import normalize,validate_events
from hk_spinoff_evidence import audited_documents

class AuditedHKProjectionTests(unittest.TestCase):
 def setUp(self):
  self.docs=audited_documents()
 def company(self,ticker,name,key):
  p=copy.deepcopy(self.docs[key])
  return dict(ticker=ticker,stockCode=ticker[:5],stockName=name,announcements=[dict(url=p['url'],date=p['date'],title=p['title'])],filingEvidence=[p])
 def test_distribution_is_single_dossier_with_source_bound_ratio(self):
  parent=self.company('00123.HK','越秀地產','y1')
  child=self.company('00405.HK','越秀房產信託基金','y2')
  x=dict(updatedAt='2026-12-31T00:00:00Z',companies=[parent,child])
  y=normalize(copy.deepcopy(x),'hk');validate_events(y)
  self.assertEqual(len(y['events']),1)
  e=y['events'][0]
  self.assertEqual((e['parentTicker'],e['targetTicker'],e['status']),('00123.HK','00405.HK','completed'))
  self.assertEqual(e['distributionRatio']['targetShares'],122)
  self.assertEqual(e['dates']['distributionDate']['date'],'2026-12-18')
  self.assertEqual(len(y['companies']),2) # source archive intact
  z=normalize(copy.deepcopy(y),'hk',previous=y);self.assertEqual(z['events'][0]['fingerprint'],e['fingerprint'])
 def test_unrelated_or_historical_source_not_reclassified(self):
  x=dict(updatedAt='2026-11-20T00:00:00Z',companies=[self.company('00123.HK','越秀地產','y1')])
  e=normalize(x,'hk')['events'][0];self.assertNotEqual(e['status'],'completed')
  p=self.company('00123.HK','越秀地產','y1')
  p['filingEvidence'][0]['url']='https://www1.hkexnews.hk/listedco/other.pdf';p['announcements'][0]['url']=p['filingEvidence'][0]['url']
  e=normalize(dict(updatedAt='2026-12-31T00:00:00Z',companies=[p]),'hk')['events'][0]
  self.assertNotEqual(e['status'],'completed')
 def test_fund_title_extracts_fund_not_manager(self):
  from spinoff_identity import resolve_identity
  p=resolve_identity('本公司（股份代號：00123）','以越秀房地產投資信託基金的基金單位的實物分派方式派付特別股息')
  self.assertEqual(p['name'],'越秀房地產投資信託基金')
  self.assertEqual(p['kind'],'instrument')

 def test_ratio_requires_target_and_unambiguous_amount(self):
  from hk_spinoff_evidence import extract_hk_ratio
  self.assertEqual(extract_hk_ratio('每持有四股股份獲發一股港澳文旅股份。','港澳文旅')['parentShares'],4)
  self.assertIsNone(extract_hk_ratio('每持有四股股份獲發一股其他公司股份。','港澳文旅'))
  self.assertIsNone(extract_hk_ratio('每持有四股股份獲發一股港澳文旅股份。每持有八股股份獲發一股港澳文旅股份。','港澳文旅'))
