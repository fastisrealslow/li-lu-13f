"""Regression tests for SEC Form 13F supplemental public holdings."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import fetch_13f_all as sec
from holdings_diff import attach_previous
from validate_data import validate_manager_allocations


def accession(number):
    return f'0000000001-26-{number:06d}'


def filing(number, date='2026-11-16', **kw):
    a = accession(number)
    return dict(cik='1', accession=a.replace('-', ''), accessionDashed=a,
                reportDate='2026-06-30', filingDate=date,
                url=f'https://www.sec.gov/Archives/edgar/data/1/{number}.xml', **kw)


def table(*rows):
    return ('<informationTable xmlns="' + sec.NS['ns'] + '">' + ''.join(
        f'<infoTable><nameOfIssuer>Issuer</nameOfIssuer><titleOfClass>COM</titleOfClass>'
        f'<cusip>{cusip}</cusip><value>{value}</value><shrsOrPrnAmt>'
        f'<sshPrnamt>{shares}</sshPrnamt><sshPrnamtType>SH</sshPrnamtType></shrsOrPrnAmt>'
        f'<otherManager>{managers}</otherManager></infoTable>'
        for cusip, shares, value, managers in rows) + '</informationTable>').encode()


class AdditiveFilingsTest(unittest.TestCase):
    def test_latest_restatement_keeps_only_later_additions_and_not_orphans(self):
        rows = [(7, '2026-09-30', '2026-11-17', 'NEW HOLDINGS'),
                (6, '2026-06-30', '2026-11-16', 'NEW HOLDINGS'),
                (5, '2026-06-30', '2026-11-16', 'RESTATEMENT'),
                (4, '2026-06-30', '2026-11-15', 'NEW HOLDINGS'),
                (3, '2026-06-30', '2026-08-14', 'original')]
        recent = dict(form=['13F-HR/A' if k != 'original' else '13F-HR' for _,_,_,k in rows],
                      accessionNumber=[accession(i) for i,_,_,_ in rows],
                      reportDate=[q for _,q,_,_ in rows], filingDate=[d for _,_,d,_ in rows],
                      primaryDocument=['primary.xml']*len(rows),
                      acceptanceDateTime=['2026-11-17T11:00:00Z','2026-11-16T11:00:00Z',
                                          '2026-11-16T10:00:00Z','2026-11-15T11:00:00Z',
                                          '2026-08-14T11:00:00Z'])
        def fetch(path):
            if path.startswith('submissions/'):
                return json.dumps({'filings':{'recent':recent}}).encode()
            i = int(path.split('/')[-2][-6:])
            period = '09-30-2026' if i == 7 else '06-30-2026'
            kind = next(k for j,_,_,k in rows if j == i)
            return f'<edgarSubmission><periodOfReport>{period}</periodOfReport><amendmentType>{kind}</amendmentType></edgarSubmission>'.encode()
        with patch.object(sec,'sec_fetch',side_effect=fetch):
            result=sec.get_recent_filings('1',include_restatements=True)
        self.assertEqual([r['accessionDashed'] for r in result], [accession(5)])
        self.assertEqual([r['accessionDashed'] for r in result[0]['additiveAmendments']], [accession(6)])

    def test_real_case_quantities_and_manager_source_dates(self):
        fixtures = [
          ('71531U102', 184289699, 6055759509, '3,4', 184289699, 10309165762),
          ('H1467J104', 8143530, 1695320075, '4,11', 20100000, 4542600000),
          ('H1467J104', 20100000, 4542600000, '4,11', 25923840, 6717644659),
        ]
        for cusip, shares, value, mgr, next_shares, next_value in fixtures:
            with self.subTest(cusip=cusip, shares=shares):
                add = filing(2, amendmentType='NEW HOLDINGS', declaredEntries=1, declaredValue=value)
                base = filing(1,'2026-08-14',additiveAmendments=[add,add])
                raw = {base['url']:table(('000000000',10,100,'1')),
                       add['url']:table((cusip,shares,value,mgr))}
                prev, source, proof=sec.filed_portfolio('1',base,fetcher=raw.__getitem__)
                current=sec.parse_holdings(table((cusip,next_shares,next_value,mgr)),
                                           filing_date='2026-11-16')
                attach_previous(current, prev)
                self.assertEqual(current[0]['prevShares'], shares)
                self.assertEqual(current[0]['prevValue'], value)
                self.assertEqual(sum(r['value'] for r in prev), value+100)
                self.assertEqual(len(source['additiveAmendments']),1)
                alloc=next(r for r in prev if r['cusip']==cusip)['managerAllocations'][0]
                self.assertEqual(alloc['managerIds'],mgr.split(','))
                self.assertEqual(alloc['publicFilingDate'],'2026-11-16')
                self.assertEqual(alloc['sourceAccession'],accession(2))
                self.assertEqual(sec.filed_portfolio('1',source,fetcher=raw.__getitem__)[2],proof)

    def test_reports_with_same_security_keep_different_manager_allocations(self):
        add=filing(2,amendmentType='NEW HOLDINGS',declaredEntries=1,declaredValue=200)
        base=filing(1,'2026-08-14',additiveAmendments=[add])
        raw={base['url']:table(('71531U102',10,100,'3')),
             add['url']:table(('71531U102',20,200,'4'))}
        rows, _, _=sec.filed_portfolio('1',base,fetcher=raw.__getitem__)
        self.assertEqual((rows[0]['shares'],rows[0]['value']), (30,300))
        self.assertEqual([a['managerIds'] for a in rows[0]['managerAllocations']], [['3'],['4']])
        validate_manager_allocations(rows[0])

    def test_corrupt_or_ambiguous_additions_fail_closed(self):
        raw={filing(1)['url']:table(('71531U102',10,100,'3')),
             filing(2)['url']:table(('71531U102',10,100,'3'))}
        for override,message in [({}, 'Overlapping allocations'), ({'declaredValue':999},'value differs'),
                                 ({'declaredEntries':2},'entry count differs'),
                                 ({'reportDate':'2026-09-30'},'does not bind'),
                                 ({'cik':'2'},'does not bind')]:
            with self.subTest(override=override):
                add=filing(2,amendmentType='NEW HOLDINGS',declaredEntries=1,declaredValue=100)
                add.update(override)
                base=filing(1,'2026-08-14',additiveAmendments=[add])
                with self.assertRaisesRegex(ValueError,message):
                    sec.filed_portfolio('1',base,fetcher=raw.__getitem__)

    def test_each_filing_uses_its_own_dollar_scale(self):
        add=filing(2,'2023-01-04',amendmentType='NEW HOLDINGS',declaredEntries=1,declaredValue=800)
        base=filing(1,'2022-11-10',additiveAmendments=[add])
        raw={base['url']:table(('000000000',10,150,'1')),
             add['url']:table(('71531U102',20,800,'3'))}
        rows,_,_=sec.filed_portfolio('1',base,fetcher=raw.__getitem__)
        self.assertEqual([r['value'] for r in rows], [150000,800])


    def test_normal_full_and_unit_audit_keep_the_same_composite_portfolio(self):
        from audit_13f_history import audit_investor
        add=filing(2,amendmentType='NEW HOLDINGS',declaredEntries=1,declaredValue=200)
        base=filing(1,'2026-08-14',additiveAmendments=[add])
        new=filing(3)
        new['reportDate']='2026-09-30'
        raw={base['url']:table(('000000000',10,100,'1')),
             add['url']:table(('71531U102',20,200,'3')),
             new['url']:table(('71531U102',20,250,'3'))}
        origin='https://www.sec.gov'
        for full in (False,True):
            with self.subTest(full=full), TemporaryDirectory() as d:
                path=Path(d)/'history.json'
                config=dict(cik='1', manager='test', people='', path=str(path), useRestatements=True)
                with patch.object(sec,'investor_filings',return_value=[new,base]), \
                     patch.object(sec,'sec_fetch',side_effect=lambda p:raw[origin+p]), \
                     patch.object(sec,'update_reporting_notice'):
                    sec.process_investor('test',config,full)
                before=json.loads(path.read_text())
                self.assertEqual(before['current']['prevTotalValue'],300)
                self.assertEqual(before['current']['holdings'][0]['prevShares'],20)
                self.assertEqual(before['history']['filing_sources']['2026 Q2']['additiveAmendments'][0]['url'],add['url'])
                with patch('audit_13f_history.verify_units',return_value={'status':'verified','factor':1}):
                    after=audit_investor('test',config,fetcher=raw.__getitem__)
                self.assertEqual(after['current']['prevTotalValue'],300)
                self.assertEqual(after['current']['holdings'][0]['prevShares'],20)
                self.assertEqual(after['history']['filing_sources']['2026 Q2'],before['history']['filing_sources']['2026 Q2'])

    def test_failed_historical_supplement_preserves_the_last_snapshot(self):
        add=filing(2,amendmentType='NEW HOLDINGS',declaredEntries=1,declaredValue=200)
        base=filing(1,'2026-08-14',additiveAmendments=[add])
        data={'history':{'quarters':['2026 Q2'],'holdings':{'2026 Q2':[{'shares':10}]},
                         'filing_sources':{'2026 Q2':filing(1,'2026-08-14')}}}
        with patch.object(sec,'sec_fetch',side_effect=OSError('source unavailable')):
            self.assertEqual(sec.backfill_restatements(data,[base],'1'),[])
        self.assertEqual(data['history']['holdings']['2026 Q2'],[{'shares':10}])
        self.assertIn('2026 Q2',data['history']['amendmentRefreshErrors'])
