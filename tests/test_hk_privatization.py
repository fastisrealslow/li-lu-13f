import unittest
from hk_privatization import terms, stage, verify, merge, validate_dataset, payment, parse_search, quotes
BASE='https://www1.hkexnews.hk/listedco/listconews/sehk/2026/1109/'
O=dict(code='01521',name='Frontage',offeror='SanRex',start='2026-11-09',closed=None)
TEXT='Stock Code: 1521. Proposed privatisation by scheme of arrangement. Cancellation Price of HK$2.370 per Scheme Share, which shall be paid in cash.'
R=dict(code='01521',date='2026-11-09',title='Proposed privatisation by scheme of arrangement and withdrawal of listing',url=BASE+'x.pdf')
READ=lambda text: lambda u:(text,'a'*64)
class TestHKPrivatisation(unittest.TestCase):
 def test_price_and_alternative(self):
  self.assertEqual(terms(TEXT)['value'],2.37);self.assertEqual(terms('Cash Alternative: cash of HK$7.00 for every Scheme Share')['value'],7)
  self.assertIsNone(terms(TEXT+' Cancellation Price of HK$3.00 per Scheme Share in cash'))
 def test_wrong_code_partial(self):
  self.assertIsNone(verify(R,READ(TEXT.replace('1521','3347'))));self.assertIsNone(verify({**R,'title':'partial cash offer privatisation by scheme of arrangement'},READ(TEXT)))
 def test_vote_and_terminal(self):
  self.assertNotEqual(stage('expected effective date of the scheme',TEXT),'completed');self.assertEqual(stage('scheme privatisation lapse of the proposal',TEXT),'failed')
 def test_merge_history_not_assumed_complete(self):
  es,_=merge([{**O,'closed':'2026-12-20'}],[R],{},READ(TEXT));self.assertEqual(es[0]['status'],'closed_unverified');self.assertFalse(es[0]['listedCurrent']);validate_dataset({'version':1,'events':es,'sourceStatus':{}})
 def test_after_close_actual_effectiveness(self):
  o={**O,'closed':'2026-12-20'};es,_=merge([o],[R],{},READ(TEXT));r={**R,'date':'2026-12-21','url':BASE+'done.pdf','title':'Privatisation: effective date of the scheme'};es,_=merge([o],[r],{'events':es},READ(TEXT+' The Scheme became effective and binding.'));self.assertEqual(es[0]['status'],'completed');self.assertEqual(len(es[0]['documents']),2)
 def test_distinct_attempts(self):
  a={**O,'closed':'2026-11-11'};b={**O,'start':'2026-11-12'};es,_=merge([a,b],[R,{**R,'date':'2026-11-13','url':BASE+'new.pdf'}],{},READ(TEXT));self.assertEqual(len(es),2)
 def test_quote_history_missing(self):
  es,_=merge([O],[R],{},READ(TEXT));quotes(es,lambda _: {'01521.HK':{'currency':'HKD','c':2.21,'t':1798690000,'source':'sina'}});quotes(es,lambda _: {});self.assertEqual(es[0]['quote']['time'],1798690000);self.assertEqual(len(es[0]['quoteHistory']),1)
 def test_date_reference(self):
  self.assertEqual(payment('Latest date for despatch of cheques for the payment of the Cancellation Price on or before Thursday, February 11, 2027')['date'],'2027-02-11');self.assertIsNone(payment('Record date February 11, 2027'))
 def test_search_fail_closed(self):
  with self.assertRaises(ValueError):parse_search('<html>blocked</html>')
  self.assertEqual(parse_search('<div class="total-records">Total records found: 0</div>'),(0,[]))
 def test_joint_filing_rebinds_offeree_not_bidder(self):
  bank={**O,'code':'00011','name':'Hang Seng Bank Limited'}
  r={**R,'code':'00005','title':'Proposal for the Privatisation of Hang Seng Bank Limited by HSBC by way of a Scheme of Arrangement'}
  from hk_privatization import bind_offeree_rows
  self.assertEqual(bind_offeree_rows([bank],[r])[0]['code'],'00011')
  good=TEXT.replace('1521','11')
  es,_=merge([bank],[r],{},READ(good));self.assertEqual(es[0]['code'],'00011')
  self.assertEqual(merge([bank],[r],{},READ(TEXT.replace('1521','5')))[0],[])
