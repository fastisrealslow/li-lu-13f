import copy,unittest
from spinoff_events import merge_evidence,parse_evidence,normalize,validate_events
from hk_spinoff_evidence import audited_documents,source

class HKReferenceRecoveryTests(unittest.TestCase):
 def test_upgrade_preserves_prior_explicit_reference_when_same_document_is_read_partially(self):
  url=source('2026/0401/2026040104407_c')
  old={'url':url,'identityVersion':5,'identityReferences':['2025-12-15'],'targetName':'Leoch Energy Inc','identityReason':'dated_reference'}
  new={'url':url,'identityVersion':6,'targetName':'','status':'paused'}
  self.assertEqual(merge_evidence([old],[new])[0]['identityReferences'],['2025-12-15'])
  new['identityReferences']=['2026-01-13']
  self.assertEqual(merge_evidence([old],[new])[0]['identityReferences'],['2026-01-13'])
 def test_hk_parser_collects_explicit_dated_references_not_arbitrary_dates(self):
  proof=parse_evidence('茲提述本公司日期為二零二五年十二月十五日之通函，內容有關建議分拆。董事會於二零二六年四月一日決定暫不進行建議分拆。',{'url':source('2026/0401/2026040104407_c'),'date':'2026-04-01'})
  self.assertEqual(proof['identityReferences'],['2025-12-15'])
 def test_actual_paused_leoch_dossier_consolidates_and_preserves_raw_file(self):
  p=copy.deepcopy(audited_documents()['leo'])
  unbound=dict(p,targetName='',identityQuote='',identityReason='not_identified',identityReferences=[])
  old=dict(p,url=p['identitySourceUrl'],date='2025-12-15',status='announced',identityReason='not_identified')
  x=dict(updatedAt='2026-12-31T00:00:00Z',companies=[dict(ticker='00842.HK',stockCode='00842',stockName='理士國際',filingEvidence=[unbound,old],announcements=[dict(url=p['url'],date=p['date'],title=p['title'])])])
  y=normalize(copy.deepcopy(x),'hk');validate_events(y)
  self.assertEqual(len(y['events']),1)
  e=y['events'][0];self.assertEqual((e['targetName'],e['status']),('Leoch Energy Inc','paused'))
  self.assertEqual(len(y['companies'][0]['filingEvidence']),2)

if __name__=='__main__':unittest.main()
