import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import quote_coverage as quotes
import fetch_13f_all as filings
import resolve_unmapped_tickers as resolver


class QuoteCoverageTests(unittest.TestCase):
    def test_source_identity_currency_and_quote_time_are_verified(self):
        meta={'symbol':'CB','currency':'USD','regularMarketPrice':359.79,'regularMarketTime':int(time.time())}
        def response(m):return io.BytesIO(json.dumps({'chart':{'result':[{'meta':m}]}}).encode())
        with patch.object(quotes.urllib.request,'urlopen',side_effect=lambda *a,**k:response(meta)):
            self.assertEqual(quotes.yahoo_quote('CB')['c'],359.79)
        for key,value in [('symbol','CBOE'),('currency','CHF'),('regularMarketTime',time.time()+10000),('regularMarketTime',time.time()-10*86400)]:
            with self.subTest(key=key),patch.object(quotes.urllib.request,'urlopen',side_effect=lambda *a,**k:response({**meta,key:value})):
                self.assertTrue(quotes.yahoo_quote('CB')['error'])

    def test_verified_cusips_survive_names_and_symbol_changes(self):
        for name,cusip,ticker in [('CHUBB LIMITED','H1467J104','CB'),('ICON PUB LTD CO','G4705A100','ICLR'),('NU HLDGS LTD','G6683N103','NU'),('AXALTA COATING SYS LTD','G0750C108','AXTA'),('CCC INTELLIGENT SOLUTIONS HL','12510Q100','CCC')]:
            self.assertEqual(filings.resolve_ticker(name,'COM',cusip),ticker)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'sample.json';p.write_text(json.dumps({'current':{'holdings':[{'ticker':'CCCS','cusip':'12510Q100','shares':10,'value':20}]}}))
            resolver.backfill_data_files([str(p)],{'12510Q100':'CCC'})
            self.assertEqual(json.loads(p.read_text())['current']['holdings'][0],{'ticker':'CCC','cusip':'12510Q100','shares':10,'value':20})

    def test_listing_class_aliases_do_not_change_currency_or_security(self):
        self.assertEqual(quotes.symbol('BRK/B'),'BRK-B')
        self.assertEqual(quotes.symbol('00992.HK'),'0992.HK')
        self.assertFalse(quotes.valid_quote({'c':0,'t':time.time()}))

    def test_old_positive_quote_triggers_symbol_recheck_and_cannot_pass_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'investors.json').write_text(json.dumps({'investors':[{'id':'test','dataFile':'fund.json','pricesFile':'prices.json'}]}))
            (root/'fund.json').write_text(json.dumps({'current':{'holdings':[{'ticker':'IAC','name':'PEOPLE INC','cusip':'44891N208','shares':10,'value':100}]}}))
            (root/'prices.json').write_text(json.dumps({'quotes':{'IAC':{'c':36.98,'t':time.time()-20*86400}}}))
            self.assertEqual(len(quotes.coverage(root)['missing']),1)
            directory={'0':{'title':'People Inc','ticker':'PPLI'}}
            fresh={'c':38.76,'t':time.time(),'verifiedName':'People Incorporated','sourceURL':'https://finance.yahoo.com/quote/PPLI/'}
            with patch('fetch_13f_all.sec_fetch',return_value=json.dumps(directory).encode()),patch.object(quotes,'yahoo_quote',return_value=fresh):
                quotes.resolve_active(root,[{'dataFile':'fund.json','pricesFile':'prices.json'}])
            self.assertEqual(json.loads((root/'fund.json').read_text())['current']['holdings'][0]['ticker'],'PPLI')
            self.assertEqual(json.loads((root/'security_symbol_changes.json').read_text())['entries']['44891N208']['oldSymbols'],['IAC'])

    def test_hk_secondary_quote_requires_recent_hkd_and_preserves_its_actual_trade_date(self):
        fresh={'c':.285,'t':time.time()-86400,'currency':'HKD'}
        with patch.object(quotes,'yahoo_quote',return_value={'error':True}),patch('fetch_prices_all.get_hk_prices',return_value={'0125.HK':fresh}):
            self.assertEqual(quotes.market_quote('0125.HK')['t'],fresh['t'])
        for bad in [{**fresh,'currency':'USD'},{**fresh,'t':time.time()-20*86400}]:
            with patch.object(quotes,'yahoo_quote',return_value={'error':True}),patch('fetch_prices_all.get_hk_prices',return_value={'0125.HK':bad}):
                self.assertTrue(quotes.market_quote('0125.HK')['error'])

    def test_same_cusip_symbol_change_preserves_historical_cost_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);cfg={'id':'test','dataFile':'fund.json','pricesFile':'prices.json'}
            (root/'investors.json').write_text(json.dumps({'investors':[cfg]}))
            (root/'fund.json').write_text(json.dumps({'current':{'holdings':[{'ticker':'CCC','cusip':'12510Q100','shares':10,'value':100}]}}))
            cost={'recent':{'buy':8,'quarter':'2026 Q1'},'allTime':{'avg':9}}
            (root/'prices.json').write_text(json.dumps({'quotes':{'CCC':{'c':7,'t':time.time()}},'costBasis':{'CCCS':cost}}))
            (root/'security_symbol_changes.json').write_text(json.dumps({'entries':{'12510Q100':{'ticker':'CCC','oldSymbols':['CCCS']}}}))
            self.assertEqual(quotes.refresh(root)['missing'],[])
            self.assertEqual(json.loads((root/'prices.json').read_text())['costBasis']['CCC'],cost)
            self.assertEqual(json.loads((root/'fund.json').read_text())['current']['holdings'][0]['shares'],10)

    def test_share_class_correction_does_not_copy_the_other_class_cost(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);cfg={'id':'test','dataFile':'fund.json','pricesFile':'prices.json'}
            (root/'investors.json').write_text(json.dumps({'investors':[cfg]}))
            (root/'fund.json').write_text(json.dumps({'current':{'holdings':[{'ticker':'LBTYK','cusip':'G61188127','shares':10,'value':100}]}}))
            (root/'prices.json').write_text(json.dumps({'quotes':{'LBTYK':{'c':7,'t':time.time()}},'costBasis':{'LBTYA':{'recent':{'buy':8}}}}))
            (root/'security_symbol_changes.json').write_text(json.dumps({'entries':{'G61188127':{'ticker':'LBTYK','oldSymbols':['LBTYA'],'preserveCost':False}}}))
            self.assertEqual(quotes.refresh(root)['missing'],[])
            self.assertNotIn('LBTYK',json.loads((root/'prices.json').read_text())['costBasis'])
            self.assertEqual(filings.resolve_ticker('LIBERTY GLOBAL LTD','SHS CL C','G61188127'),'LBTYK')

    def test_expired_warrant_falls_back_to_dated_filing_then_recovers_live_quote(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);cfg={'id':'test','dataFile':'fund.json','pricesFile':'prices.json'}
            current={'holdings':[{'ticker':'ALVOW','name':'Synthetic issuer','cusip':'L01800116','cls':'WARRANT','shares':100,'value':25}],'periodEnd':'2026-06-30','sourceFiling':'https://www.sec.gov/Archives/edgar/data/1/1/filing-index.html'}
            (root/'investors.json').write_text(json.dumps({'investors':[cfg]}));(root/'fund.json').write_text(json.dumps({'current':current}))
            (root/'prices.json').write_text(json.dumps({'quotes':{'ALVOW':{'c':.27,'t':time.time()-9*86400}}}))
            with patch.object(quotes,'resolve_active'),patch.object(resolver,'backfill_data_files'),patch.object(quotes,'market_quote',return_value={'error':True}) as request:
                self.assertEqual(quotes.refresh(root)['missing'],[])
            request.assert_called_once_with('ALVOW')
            reference=json.loads((root/'prices.json').read_text())['quotes']['ALVOW']
            self.assertEqual(reference,quotes.warrant_reference(current['holdings'][0],current))
            self.assertNotIn('c',reference);self.assertNotIn('t',reference)
            live={'c':.3,'t':time.time(),'currency':'USD'}
            with patch.object(quotes,'resolve_active'),patch.object(resolver,'backfill_data_files'),patch.object(quotes,'market_quote',return_value=live) as request:
                self.assertEqual(quotes.refresh(root)['missing'],[])
            request.assert_called_once_with('ALVOW')
            restored=json.loads((root/'prices.json').read_text())['quotes']['ALVOW']
            self.assertEqual(restored['c'],.3);self.assertNotIn('status',restored);self.assertNotIn('filedUnitValue',restored)
            self.assertEqual(json.loads((root/'fund.json').read_text())['current'],current)

    def test_publication_warrant_reference_is_not_available_for_unverified_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);cfg={'id':'test','dataFile':'fund.json','pricesFile':'prices.json'}
            current={'holdings':[{'ticker':'WARRANT','name':'Synthetic issuer','cusip':'123456789','cls':'WARRANT','shares':100,'value':25}],'periodEnd':'2026-06-30'}
            (root/'investors.json').write_text(json.dumps({'investors':[cfg]}));(root/'fund.json').write_text(json.dumps({'current':current}))
            (root/'prices.json').write_text('{"quotes":{}}')
            quotes.prepare_publication(root)
            self.assertEqual(len(quotes.coverage(root)['missing']),1)
            current['sourceFiling']='https://www.sec.gov/Archives/edgar/data/1/1/filing-index.html'
            (root/'fund.json').write_text(json.dumps({'current':current}))
            quotes.prepare_publication(root)
            self.assertEqual(quotes.coverage(root)['missing'],[])
            (root/'prices.json').write_text(json.dumps({'quotes':{'WARRANT':{'c':0,'t':time.time()}}}))
            with self.assertRaisesRegex(ValueError,'Malformed price'):
                quotes.prepare_publication(root)


    def test_brookfield_replaced_classes_do_not_require_a_phantom_quote(self):
        from security_lifecycle import event_for
        # The successor reuses BEP, but it has a new security id.
        old_corp={'ticker':'BEPC','cusip':'11285B108','name':'BROOKFIELD RENEWABLE CORP','cls':'CL A EX SUB VTG','shares':727504,'value':20530163}
        old_lp={'ticker':'BEP','cusip':'G16258108','name':'BROOKFIELD RENEWABLE PARTNERS LP','cls':'LP UNIT','shares':20,'value':600}
        new={'ticker':'BEP','cusip':'11284G108','name':'BROOKFIELD RENEWABLE PARTNERS INC','cls':'CL A','shares':20,'value':600}
        source=Path(__file__).resolve().parents[1]
        for h in (old_corp,old_lp):
            event=event_for(h,source)
            self.assertEqual(event['status'],'ceased_trading')
            self.assertEqual(event['effectiveDate'],'2026-12-22')
            self.assertEqual(event['successorCUSIP'],'11284G108')
        self.assertIsNone(event_for(new,source))
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'investors.json').write_text(json.dumps({'investors':[{'id':'test','pricesFile':'prices.json','dataFile':'fund.json'}]}))
            (root/'security_lifecycle.json').write_bytes((source/'security_lifecycle.json').read_bytes())
            fund={'current':{'holdings':[old_corp,old_lp]}}
            (root/'fund.json').write_text(json.dumps(fund))
            (root/'prices.json').write_text(json.dumps({'quotes':{'BEPC':{'c':35.88,'t':time.time()},'BEP':{'c':36,'t':time.time()}}}))
            self.assertEqual({i['reason'] for i in quotes.coverage(root)['missing']},{'lifecycle_state_not_applied'})
            with patch.object(quotes,'save',side_effect=lambda p,v:p.write_text(json.dumps(v))):
                quotes.prepare_publication(root)
            self.assertEqual(quotes.coverage(root)['missing'],[])
            self.assertEqual(json.loads((root/'fund.json').read_text()),fund)
            for q in json.loads((root/'prices.json').read_text())['quotes'].values():
                self.assertEqual(q['status'],'ceased_trading');self.assertNotIn('c',q)

    def test_retirement_discovery_matches_exchangeable_and_lp_classes(self):
        from security_lifecycle import retirement_from_form25, lifecycle_security_kind
        cases=[('Brookfield Renewable Corp','BROOKFIELD RENEWABLE CORP','Class A Exchangeable Subordinate Voting Shares','CL A EX SUB VTG','11285B108','BEPC','1791863'),('Brookfield Renewable Partners L.P.','BROOKFIELD RENEWABLE PARTNERS LP','Limited Partnership Units','LP UNIT','G16258108','BEP','1533232')]
        for legal,issuer,title,share_class,cusip,ticker,cik in cases:
            candidate={'cik':cik,'filingDate':'2026-12-28','url':'https://www.sec.gov/Archives/edgar/data/'+cik+'/1/primary_doc.xml'}
            filing=f'<notificationOfRemoval><issuer><entityName>{legal}</entityName><cik>{cik}</cik></issuer><descriptionClassSecurity>{title}</descriptionClassSecurity><ruleProvision>17 CFR 240.12d2-2(a)(3)</ruleProvision><signatureData><signatureDate>2026-12-28</signatureDate></signatureData></notificationOfRemoval>'.encode()
            h={'name':issuer,'cls':share_class,'ticker':ticker,'cusip':cusip}
            self.assertEqual(retirement_from_form25(filing,h,candidate)['status'],'ceased_trading')
            for wrong in ('COM','CL B EX SUB VTG','PREFERRED','WARRANT','UNIT'):
                with self.subTest(share_class=share_class,wrong=wrong),self.assertRaises(ValueError):
                    retirement_from_form25(filing,{**h,'cls':wrong},candidate)
        self.assertIsNone(lifecycle_security_kind('PREFERRED LIMITED PARTNERSHIP UNITS'))

if __name__=='__main__':unittest.main()
