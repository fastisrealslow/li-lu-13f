import json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
import enrich_metadata as e

class ValueScreenSources(unittest.TestCase):
    def test_shared_quote_references_and_directions_stay_bound_to_their_holder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);people=[]
            for ident,buy,price,stamp,prev,shares in [('a',120,85,20,10,12),('b',100,80,10,10,10),('c',85,90,30,None,10)]:
                data=root/(ident+'.json');quotes=root/(ident+'-prices.json')
                data.write_text(json.dumps({'meta':{},'current':{'quarter':'2026 Q2','totalValue':1000,'holdings':[{'ticker':'TEST','name':'Test','cusip':'123456789','shares':shares,'prevShares':prev,'value':500,'shareType':'SH'}]}}))
                quotes.write_text(json.dumps({'quotes':{'TEST':{'c':price,'t':time.time()-100+stamp,'currency':'USD'}},'costBasis':{'TEST':{'recent':{'buy':buy,'quarter':'2025 Q4','source':'yahoo'},'allTime':{'avg':buy,'buy_quarters':2}}}}))
                people.append({'id':ident,'name':ident,'nameEn':ident,'dataFile':str(data),'pricesFile':str(quotes),'inValueScreen':True})
            with patch.object(e,'load_investors',return_value=people):
                screen=e._build_value_screen();prompt,notes,candidates,_=e._build_homework_prompt()
            c=screen['candidates'][0]
            self.assertEqual(c['price'],90);self.assertEqual(c['buy'],100);self.assertEqual(c['mos'],10)
            self.assertEqual(c['referenceInvestorId'],'b');self.assertEqual(c['referenceQuarter'],'2025 Q4')
            self.assertEqual([(h['id'],h['chg']) for h in c['investors']],[('a','added'),('b','hold')])
            self.assertEqual(c['otherHolders'][0]['chg'],'unknown');self.assertIsNone(c['otherHolders'][0]['previousShares'])
            self.assertEqual([n['ticker'] for n in notes],[x['ticker'] for x in screen['candidates']])
            self.assertEqual(candidates['TEST']['price'],90);self.assertEqual(notes[0]['buy'],100)

    def test_veto_covers_other_holders_and_tracked_non_nominating_manager(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);people=[]
            def add(ident,rows,eligible=True,price_data=True,history=None,meta=None):
                data=root/(ident+'.json');quotes=root/(ident+'-prices.json')
                current={'quarter':'2026 Q3','prevQuarter':'2026 Q2','totalValue':10000,'holdings':rows,'sourceFiling':'https://www.sec.gov/filing'}
                data.write_text(json.dumps({'meta':meta or {},'current':current,'history':history or {}}))
                if price_data:quotes.write_text(json.dumps({'quotes':{x['ticker']:{'c':80,'t':time.time()-30,'currency':'USD'} for x in rows},'costBasis':{x['ticker']:{'recent':{'buy':120 if ident=='a' else 70,'quarter':'2025 Q4'}} for x in rows}}))
                people.append({'id':ident,'name':ident,'nameEn':ident,'dataFile':str(data),'pricesFile':str(quotes),'inValueScreen':eligible,'source13F':True})
            def h(t,c,n,p,**kw):return {'ticker':t,'cusip':c,'name':t,'shares':n,'prevShares':p,'value':800,'shareType':'SH',**kw}
            rows=[h(t,str(i).zfill(9),12,10) for i,t in enumerate(['LOW','OUT','UNKNOWN','SOLD','OPTS','GAP','SCOPE','KEEP','CUSIP'],1)]
            add('a',rows)
            add('b',[{**rows[0],'shares':4,'prevShares':10}]) # price gap below threshold, still veto
            add('c',[{**rows[1],'shares':4,'prevShares':10},{**rows[2],'prevShares':None},{**rows[4],'putCall':'PUT','shares':4,'prevShares':10}],False,False)
            history={'filing_sources':{q:{'form':'13F-HR','accession':q} for q in ['2026 Q2','2026 Q3']},'holdings':{'2026 Q2':[rows[3]]}}
            add('d',[],False,False,history)
            bad_history={'filing_sources':{'2026 Q3':{'form':'13F-HR','accession':'current'}},'holdings':{'2026 Q2':[rows[5]]}}
            add('e',[],False,False,bad_history) # no sourced prior table: cannot infer exit
            add('g',[{**rows[8],'ticker':'?123456789','shares':4,'prevShares':10}],False,False) # unmapped ticker, identical CUSIP
            add('f',[{**rows[6],'shares':4,'prevShares':10}],False,False,meta={'reportingTransition':{'fromQuarter':'2026 Q3','comparisonScopeChanged':True}})
            with patch.object(e,'load_investors',return_value=people): 
                screen=e._build_value_screen();_,notes,_,_=e._build_homework_prompt()
            self.assertEqual(screen['rule'],'exclude_any_confirmed_reduction_or_exit_min_qualified_weight_1pct_signal_v1')
            self.assertEqual(screen['excludedReductionCount'],4)
            self.assertEqual({c['ticker'] for c in screen['candidates']},{'UNKNOWN','OPTS','GAP','SCOPE','KEEP'})
            self.assertEqual({n['ticker'] for n in notes},{'UNKNOWN','OPTS','GAP','SCOPE','KEEP'})
            self.assertTrue(all(c['referenceInvestorId']=='a' for c in screen['candidates']))
            self.assertNotIn('LOW',screen['nearMissMap'])

    def test_exact_weight_gate_and_priority_same_price_gap_qualified_holder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);people=[]
            def add(ident,values,buys):
                rows=[{'ticker':t,'name':t,'cusip':str(i).zfill(9),'shares':10,'prevShares':10,'value':v,'shareType':'SH'} for i,(t,v) in enumerate(values.items(),1)]
                path=root/(ident+'.json');quotes=root/(ident+'-prices.json')
                path.write_text(json.dumps({'meta':{},'current':{'quarter':'2026 Q3','prevQuarter':'2026 Q2','totalValue':100000,'holdings':rows}}))
                quotes.write_text(json.dumps({'quotes':{t:{'c':80,'t':time.time()-30,'currency':'USD'} for t in values},'costBasis':{t:{'recent':{'buy':b,'quarter':'2025 Q4'}} for t,b in buys.items()}}))
                people.append({'id':ident,'name':ident,'nameEn':ident,'dataFile':str(path),'pricesFile':str(quotes),'inValueScreen':True,'source13F':True})
            add('a',{'ROUND1':996,'AT1':1000,'ROUND2':1996,'AT2':2000,'SPLIT':500,'OTHERBIG':1000},dict.fromkeys(['ROUND1','AT1','ROUND2','AT2','SPLIT','OTHERBIG'],120))
            add('b',{'ROUND1':1000,'AT1':500,'ROUND2':0,'AT2':500,'SPLIT':2000,'OTHERBIG':9000},{'ROUND1':70,'AT1':120,'ROUND2':120,'AT2':120,'SPLIT':70,'OTHERBIG':70})
            with patch.object(e,'load_investors',return_value=people):
                screen=e._build_value_screen();_,notes,_,_=e._build_homework_prompt()
            c={row['ticker']:row for row in screen['candidates']}
            self.assertEqual(set(c),{'AT1','ROUND2','AT2','OTHERBIG'})
            self.assertEqual(screen['excludedWeightCount'],2)
            self.assertEqual(screen['priorityCount'],1)
            self.assertEqual(c['ROUND2']['investors'][0]['weight'],2.0) # displayed 2.00%, true 1.996%
            self.assertFalse(c['ROUND2']['priority'])
            self.assertFalse(c['OTHERBIG']['priority']) # large non-price-qualified holder doesn't mark priority
            self.assertTrue(c['AT2']['priority'])
            self.assertFalse(c['AT1']['priority'])
            self.assertEqual(next(n for n in notes if n['ticker']=='AT2')['priority'],True)
            self.assertEqual(c['AT1']['investors'][0]['chg'],'hold') # no new add required
            self.assertEqual(c['AT1']['referenceInvestorId'],'a') # prior reference unchanged
    def test_estimated_addition_uses_unrounded_filed_weight_and_dynamic_disclosure_quarter(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);people=[]
            def add(manager,quarter,prior,items):
                data=root/(manager+'.json');prices=root/(manager+'-prices.json')
                rows=[{'ticker':t,'name':t,'cusip':str(i).zfill(9),'shares':n,'prevShares':p,'value':v,'shareType':'SH'} for i,(t,n,p,v) in enumerate(items,1)]
                data.write_text(json.dumps({'meta':{},'current':{'quarter':quarter,'prevQuarter':prior,'totalValue':100000,'holdings':rows}}))
                prices.write_text(json.dumps({'quotes':{t:{'c':80,'t':time.time()-30,'currency':'USD'} for t,*_ in items},'costBasis':{t:{'recent':{'buy':120,'quarter':'2026 Q1'}} for t,*_ in items}}))
                people.append({'id':manager,'name':manager,'nameEn':manager,'dataFile':str(data),'pricesFile':str(prices),'inValueScreen':True,'source13F':True})
            add('a','2026 Q4','2026 Q3',[('NEW',10,0,1500),('ADD',100,70,2000),('EDGE',1000,501,1000),('HOLD',10,10,2000),('UNKNOWN',10,None,1200)])
            add('b','2026 Q3','2026 Q2',[('OLDER',10,5,1200)])
            with patch.object(e,'load_investors',return_value=people):
                screen=e._build_value_screen();_,notes,_,_=e._build_homework_prompt()
            rows={c['ticker']:c for c in screen['candidates']}
            self.assertEqual(set(rows),{'NEW','ADD','EDGE','HOLD','UNKNOWN','OLDER'})
            self.assertEqual(screen['latestDisclosureQuarter'],'2026 Q4')
            self.assertEqual(screen['strongSignalCount'],3)
            for name,value in [('NEW',1.5),('ADD',.6),('EDGE',.499),('HOLD',0),('OLDER',.6)]:
                self.assertAlmostEqual(rows[name]['investors'][0]['estimatedIncreaseWeightPct'],value)
                self.assertAlmostEqual(rows[name]['maxEstimatedIncreaseWeightPct'],value)
            self.assertIsNone(rows['UNKNOWN']['investors'][0]['estimatedIncreaseWeightPct'])
            self.assertIsNone(rows['UNKNOWN']['maxEstimatedIncreaseWeightPct'])
            self.assertFalse(rows['EDGE']['strongSignal']);self.assertFalse(rows['HOLD']['strongSignal'])
            self.assertTrue(rows['NEW']['strongSignal']);self.assertTrue(rows['ADD']['strongSignal'])
            self.assertTrue(rows['OLDER']['investors'][0]['olderDisclosure']);self.assertFalse(rows['ADD']['investors'][0]['olderDisclosure'])
            self.assertEqual(next(n for n in notes if n['ticker']=='OLDER')['strongSignal'],True)
if __name__=='__main__':unittest.main()
