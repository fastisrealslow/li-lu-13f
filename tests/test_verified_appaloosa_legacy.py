"""Pinned SEC historical reports; covers USD, tables USD thousands.
SEC CIK 1006438 accessions 0001006438-10-000003 and 0001006438-10-000004.
The SEC 2010 Q2/Q3 security lists identify 14040H139 as the warrant.
"""
from pathlib import Path
import unittest
from legacy_13f import parse_legacy

FIXTURES = Path(__file__).parent / 'fixtures'

class VerifiedAppaloosaLegacyTests(unittest.TestCase):
    def test_appaloosa_attested_legacy_reports(self):
        for quarter, count, cover, table, quantity in [
            ('q2', 56, 2872234000, 2872235000, 254979),
            ('q3', 73, 3352881000, 3352881000, 136959),
        ]:
            with self.subTest(quarter=quarter):
                raw = (FIXTURES / f'appaloosa-2010-{quarter}.txt').read_bytes()
                rows = parse_legacy(raw)
                self.assertEqual(len(rows), count)
                self.assertEqual(sum(row['value'] for row in rows), table)
                match = [row for row in rows if row['cusip'] == '14040H139']
                self.assertEqual(len(match), 1)
                self.assertEqual(match[0]['shares'], quantity)
                self.assertEqual(len([row for row in rows if row['cusip'] == '14040H105']), 1)
                verification = rows.reconciliation
                self.assertEqual(verification['reportedValue'], cover)
                self.assertEqual(verification['difference'], table - cover)
                self.assertEqual(verification['sourceCorrection']['identifierCorrections'][0]['rawCusip'], '14040H13')

    def test_appaloosa_correction_refuses_changed_source(self):
        raw = (FIXTURES / 'appaloosa-2010-q2.txt').read_bytes()
        for before, after in [
            (b'0001006438\n', b'0001006439\n'),
            (b'14040H13\t', b'14040H12\t'),
            (b'254,979', b'254,978'),
            (b'2,872,234,000', b'2,872,233,000'),
            (b'0001006438-10-000003', b'0001006438-10-000009'),
            (b'06/30/2010', b'03/31/2010'),
        ]:
            with self.subTest(before=before):
                self.assertIn(before, raw)
                with self.assertRaises(ValueError):
                    parse_legacy(raw.replace(before, after))
                if before != b'0001006438-10-000003':
                    with self.assertRaises(ValueError):
                        parse_legacy(raw.replace(before, after), retain_source_discrepancies=True)

    def test_backfill_persists_source_reconciliation(self):
        import fetch_13f_all as fetch
        from unittest.mock import patch
        filings = [
            {'accession': '000100643810000003', 'accessionDashed': '0001006438-10-000003',
             'reportDate': '2010-06-30', 'filingDate': '2010-08-13'},
            {'accession': '000100643810000004', 'accessionDashed': '0001006438-10-000004',
             'reportDate': '2010-09-30', 'filingDate': '2010-11-12'},
        ]
        originals = {f'/Archives/{row["accessionDashed"]}.txt':
                     (FIXTURES / f'appaloosa-2010-q{i+2}.txt').read_bytes()
                     for i, row in enumerate(filings)}
        d = {'history': {'quarters': ['2010 Q1', '2010 Q4'], 'values': [100, 200],
                         'holdings': {'2010 Q1': [], '2010 Q4': []}}}
        with patch.object(fetch, 'find_info_table_xml', side_effect=lambda cik, acc, dashed: f'/Archives/{dashed}.txt'), \
             patch.object(fetch, 'sec_fetch', side_effect=originals.__getitem__), \
             patch('audit_13f_history.discover_restatements', return_value={}):
            fetch.backfill_history_gaps('1006438', d, filings)
        for quarter, count, total in [('2010 Q2', 55, 2872235000), ('2010 Q3', 73, 3352881000)]:
            holdings = d['history']['holdings'][quarter]
            self.assertEqual(len(holdings), count)
            self.assertEqual(sum(row['value'] for row in holdings), total)
            self.assertIn('14040H139', [row['cusip'] for row in holdings])
            self.assertIn('14040H105', [row['cusip'] for row in holdings])
            self.assertIn('sourceCorrection', d['history']['filing_sources'][quarter]['sourceReconciliation'])
        self.assertEqual(d['history']['coverage']['missingQuarters'], [])
        self.assertEqual(d['history']['holdings']['2010 Q4'], [])

class VerifiedAppaloosa1999Q4Tests(unittest.TestCase):
    def test_exact_source_rows_and_reconciliation(self):
        raw = (FIXTURES / 'appaloosa-1999-q4.txt').read_bytes()
        rows = parse_legacy(raw)
        expected = [
            ('Beverly Enterprises Inc.', 'COM NEW', '087851309', 10019, 2290000),
            ('C.I.T. Group Inc.', 'CL A', '125577106', 66544, 3150000),
            ('CK Witco Corp.', 'COM', '12562C108', 10994, 822000),
            ('Grand Union Co.', 'COM', '386532402', 18174, 1889400),
            ('Great Atlantic & Pacific', 'COM', '390064103', 2648, 95000),
            ('Inamed Corp.', 'COM', '453235103', 191585, 5458256),
            ('Korea Telecom Corp.', 'SPONSORED ADR', '50063P103', 12281, 164300),
            ('Mentor Corp.', 'COM', '587188103', 9553, 370120),
            ('Mesabi Trust UBI', 'CFT BEN IN', '590672101', 1539, 502500),
            ('Noble Affiliates Inc.', 'COM', '654894104', 8373, 390600),
            ('Ocean Energy Inc.', 'COM NEW', '67481E106', 15829, 2042500),
            ('Pepsi Bottling Group Inc.', 'COM', '713409100', 15734, 950000),
            ('Quantum corp.-Hard Disk', 'COM HDDG', '747906303', 7527, 1085000),
            ('Republic Services Inc.', 'COM', '760759100', 6056, 425000),
            ('Snyder Communications Inc.', 'COM', '832914105', 13642, 708700),
            ('Tenet Healthcare Corp.', 'COM', '88033G100', 32783, 1395000),
            ('Ventas Inc.', 'COM', '92276F100', 9475, 2262800),
            ('Vitro SA ADR', 'SPONS ADR', '928502301', 6600, 1200000),
            ('Waste Management Inc.', 'COM', '94106L109', 86367, 5025000),
        ]
        self.assertEqual([(x['name'], x['cls'], x['cusip'], x['value'], x['shares']) for x in rows],
                         [(n, c, cusip, v * 1000, q) for n, c, cusip, v, q in expected])
        self.assertEqual(rows.reconciliation['reportedEntries'], 19)
        self.assertEqual(rows.reconciliation['reportedValue'], 525725788)
        self.assertEqual(rows.reconciliation['tableValue'], 525723000)
        self.assertEqual(rows.reconciliation['difference'], -2788)
        self.assertEqual(rows.reconciliation['status'], 'reconciled')
        self.assertEqual(rows.reconciliation['sourceCorrection']['identifierCorrections'][0]['rawCusip'], '747906204')

    def test_refuses_unattested_change_even_if_table_total_unchanged(self):
        raw = (FIXTURES / 'appaloosa-1999-q4.txt').read_bytes()
        for old, new in [
            (b'0001006438\n', b'0001006439\n'),
            (b'525,725,788', b'525,725,789'),
            (b'12/31/99', b'09/30/99'),
            (b'747906204', b'747906205'),
            (b'1,085,000', b'1,085,001'),
            (b'50063P103', b'50063P104'),
            (b'Quantum corp.-Hard Disk', b'Quantum corp.-Solid Disk'),
        ]:
            with self.subTest(old=old):
                self.assertIn(old, raw)
                with self.assertRaises(ValueError):
                    parse_legacy(raw.replace(old, new), retain_source_discrepancies=True)

    def test_backfill_retains_reported_cover_and_security_identity(self):
        import fetch_13f_all as fetch
        from unittest.mock import patch
        filing = {'accession': '000100643800000005', 'accessionDashed': '0001006438-00-000005',
                  'reportDate': '1999-12-31', 'filingDate': '2000-02-10'}
        raw = (FIXTURES / 'appaloosa-1999-q4.txt').read_bytes()
        d = {'history': {'quarters': ['1999 Q3','2000 Q1'], 'values': [100,200],
                         'holdings': {'1999 Q3': [], '2000 Q1': []}}}
        with patch.object(fetch, 'find_info_table_xml', return_value='/Archives/0001006438-00-000005.txt'), \
             patch.object(fetch, 'sec_fetch', return_value=raw), \
             patch('audit_13f_history.discover_restatements', return_value={}):
            fetch.backfill_history_gaps('1006438', d, [filing])
        q = d['history']['holdings']['1999 Q4']
        self.assertEqual(len(q), 19)
        self.assertEqual(sum(x['value'] for x in q), 525723000)
        self.assertIn('747906303', [x['cusip'] for x in q])
        self.assertNotIn('747906204', [x['cusip'] for x in q])
        rec = d['history']['filing_sources']['1999 Q4']['sourceReconciliation']
        self.assertEqual(rec['difference'], -2788)
        self.assertEqual(rec['reportedValue'], 525725788)


class VerifiedAppaloosa1999Q2Tests(unittest.TestCase):
    def test_cover_unit_and_exact_source_rows(self):
        raw = (FIXTURES / 'appaloosa-1999-q2.txt').read_bytes()
        rows = parse_legacy(raw)
        self.assertEqual(len(rows), 28)
        self.assertEqual(sum(row['value'] for row in rows), 369519000)
        self.assertEqual(rows.reconciliation['reportedValue'], 369519039)
        self.assertEqual(rows.reconciliation['difference'], -39)
        self.assertEqual(rows.reconciliation['status'], 'reconciled')
        self.assertEqual(rows.reconciliation['sourceCorrection']['identifierCorrections'][0]['rawCusip'], '674812201')
        ocean = [x for x in rows if x['cusip'] == '67481E106']
        self.assertEqual([(x['shares'], x['value']) for x in ocean], [(1700000, 16363000)])
        self.assertNotIn('674812201', [x['cusip'] for x in rows])
        sun = next(x for x in rows if x['cusip'] == '866933AA2')
        self.assertEqual(sun['name'], 'Sun Healthcare Group Inc. Conv 6% 3/1/04 144A')
        self.assertEqual((sun['shares'], sun['value']), (6277000, 314000))
        prior = next(x for x in rows if x['cusip'] == '790289102')
        self.assertEqual(prior['name'], "St. John's Knits Inc")

    def test_changed_source_rejected(self):
        raw = (FIXTURES / 'appaloosa-1999-q2.txt').read_bytes()
        for old, new in [
            (b'369,519,039', b'369,519,040'),
            (b'674812201', b'674812202'),
            (b'6/30/99', b'3/31/99'),
        ]:
            self.assertIn(old, raw)
            with self.assertRaises(ValueError):
                parse_legacy(raw.replace(old, new), retain_source_discrepancies=True)

    def test_refresh_existing_restatement_without_global_version_bump(self):
        import fetch_13f_all as fetch
        from legacy_13f import VERSION, needs_verified_legacy_refresh
        from unittest.mock import patch
        raw = (FIXTURES / 'appaloosa-1999-q2.txt').read_bytes()
        src = {'cik': '1006438', 'accession': '000100643899000040',
               'accessionDashed': '0001006438-99-000040', 'form': '13F-HR/A',
               'filingDate': '1999-08-19', 'reportDate': '1999-06-30',
               'amendmentType': 'RESTATEMENT', 'url': 'https://www.sec.gov/Archives/q2.txt',
               'parserVersion': VERSION, 'sourceReconciliation': {'reportedValue': 369519039000}}
        self.assertTrue(needs_verified_legacy_refresh(src))
        self.assertFalse(needs_verified_legacy_refresh({**src, 'accessionDashed': '0001006438-99-000039'}))
        data = {'history': {'quarters': ['1999 Q2'], 'values': [369.519],
                            'holdings': {'1999 Q2': []}, 'filing_sources': {'1999 Q2': src}}}
        with patch.object(fetch, 'find_info_table_xml', return_value='/Archives/q2.txt'), \
             patch.object(fetch, 'sec_fetch', return_value=raw), \
             patch('audit_13f_history.discover_restatements', return_value={}):
            fetch.backfill_history_gaps('1006438', data, [src])
        history = data['history']
        self.assertEqual(len(history['holdings']['1999 Q2']), 28)
        self.assertEqual(history['values'], [369.519])
        self.assertEqual(history['filing_sources']['1999 Q2']['sourceReconciliation']['difference'], -39)
        self.assertFalse(needs_verified_legacy_refresh(history['filing_sources']['1999 Q2']))
        self.assertEqual(history['coverage']['pendingRefreshQuarters'], [])

    def test_attested_refresh_is_not_starved_by_four_restatement_gaps(self):
        import fetch_13f_all as fetch
        from legacy_13f import VERSION, needs_verified_legacy_refresh
        from unittest.mock import patch
        raw = (FIXTURES / 'appaloosa-1999-q2.txt').read_bytes()
        src = {'cik': '1006438', 'accession': '000100643899000040',
               'accessionDashed': '0001006438-99-000040', 'form': '13F-HR/A',
               'filingDate': '1999-08-19', 'reportDate': '1999-06-30',
               'amendmentType': 'RESTATEMENT', 'url': 'https://www.sec.gov/Archives/q2.txt',
               'parserVersion': VERSION, 'sourceReconciliation': {'reportedValue': 369519039000}}
        gaps = {}
        for i, (quarter, day) in enumerate([
            ('1999 Q3', '1999-09-30'), ('1999 Q4', '1999-12-31'),
            ('2000 Q1', '2000-03-31'), ('2000 Q2', '2000-06-30')
        ]):
            gaps[quarter] = {'cik': '1006438', 'accession': f'gap{i}', 'accessionDashed': f'gap-{i}',
                             'reportDate': day, 'filingDate': '2000-08-14', 'amendmentType': 'RESTATEMENT'}
        d = {'history': {'quarters': ['1999 Q2'], 'values': [369.519],
                         'holdings': {'1999 Q2': []}, 'filing_sources': {'1999 Q2': src}}}
        def read(path):
            if path == '/Archives/q2.txt':
                return raw
            raise ValueError('Unreconciled source')
        with patch.object(fetch, 'find_info_table_xml',
                          side_effect=lambda cik, acc, dashed: '/Archives/q2.txt' if dashed == src['accessionDashed'] else '/Archives/' + dashed), \
             patch.object(fetch, 'sec_fetch', side_effect=read) as request, \
             patch('audit_13f_history.discover_restatements', return_value=gaps):
            fetch.backfill_history_gaps('1006438', d, [src, *gaps.values()], limit=4)
        self.assertEqual(request.call_count, 4)
        self.assertEqual(len(d['history']['holdings']['1999 Q2']), 28)
        self.assertEqual(d['history']['coverage']['repairedThisRun'], ['1999 Q2'])
        self.assertEqual(d['history']['coverage']['missingQuarters'], list(gaps))
        self.assertEqual(len(d['history']['coverage']['attempts']), 3)
        self.assertFalse(needs_verified_legacy_refresh(d['history']['filing_sources']['1999 Q2']))


class VerifiedAppaloosa2003NTLTests(unittest.TestCase):
    reports = (
        ('q3', '0001006438-03-000005', '2003-09-30', '2003-11-17', 12, 683157000, 388000),
        ('q4', '0001006438-04-000001', '2003-12-31', '2004-02-11', 27, 662331000, 2991000),
    )

    def test_pinned_original_rows_and_warrant_identity(self):
        import re
        for quarter, accession, _, _, count, total, warrant_value in self.reports:
            with self.subTest(quarter=quarter):
                raw = (FIXTURES / f'appaloosa-2003-{quarter}.txt').read_bytes()
                rows = parse_legacy(raw)
                # Nine-character CUSIP and subsequent value and quantity,
                # independently extracted at the end of the raw table class.
                expected = re.findall(
                    rb'([A-Z0-9]{9})[ \t]+([\d,]+)[ \t]+([\d,]+)[ \t]+x\b',
                    raw,
                )
                expected = [(c.decode(), int(v.replace(b',', b'')) * 1000,
                             int(q.replace(b',', b''))) for c, v, q in expected]
                self.assertEqual(len(expected), count)
                self.assertEqual([(r['cusip'], r['value'], r['shares']) for r in rows], expected)
                self.assertEqual(len(rows), count)
                self.assertEqual(sum(r['value'] for r in rows), total)
                warrant = [r for r in rows if r['cusip'] == '62940M138']
                self.assertEqual([(r['value'], r['shares'], r['putCall']) for r in warrant],
                                 [(warrant_value, 323322, '')])
                self.assertEqual(warrant[0]['cls'], '*W EXP 01/13/201')
                self.assertEqual(warrant[0]['name'],
                                 'NTL Inc. Ser A Wts $309.88 01/14/08' if quarter == 'q3'
                                 else 'NTL Inc. A Wts $262.93 1.1785sh/wt 1/14/08')
                self.assertEqual(len([r for r in rows if r['cusip'] == '62940M104']), 1)
                self.assertEqual(sum(r['putCall'] == 'Call' for r in rows), 1 if quarter == 'q3' else 4)
                if quarter == 'q4':
                    ispat = next(r for r in rows if r['cusip'] == '464899103')
                    self.assertEqual((ispat['name'], ispat['cls']), ('Ispat Intl N V', 'NY REG SH CL A'))
                rec = rows.reconciliation
                self.assertEqual((rec['reportedValue'], rec['tableValue'], rec['difference'], rec['status']),
                                 (total, total, 0, 'reconciled'))
                self.assertEqual(rec['sourceCorrection']['accession'], accession)
                self.assertEqual(rec['sourceCorrection']['rowNormalizations'][0]['rawClassAndCusip'],
                                 '*W EXP 01/13/20162940M138')

    def test_changed_original_never_receives_attested_repair(self):
        for quarter, *_ in self.reports:
            raw = (FIXTURES / f'appaloosa-2003-{quarter}.txt').read_bytes()
            for old, new in [(b'62940M138', b'62940M139'),
                             (b'323,322', b'323,323'),
                             (b'028-05908', b'028-05909'),
                             (b'NTL Inc.', b'NTL Incx')]:
                with self.subTest(quarter=quarter, old=old):
                    self.assertIn(old, raw)
                    with self.assertRaises(ValueError):
                        parse_legacy(raw.replace(old, new), retain_source_discrepancies=True)

    def test_real_backfill_preserves_raw_reconciliation(self):
        import fetch_13f_all as fetch
        from unittest.mock import patch
        filings = [
            {'accession': accession.replace('-', ''), 'accessionDashed': accession,
             'reportDate': day, 'filingDate': filed}
            for _, accession, day, filed, *_ in self.reports
        ]
        originals = {f'/Archives/{a}.txt': (FIXTURES / f'appaloosa-2003-{q}.txt').read_bytes()
                     for q, a, *_ in self.reports}
        data = {'history': {'quarters': ['2003 Q2', '2004 Q1'], 'values': [100, 200],
                            'holdings': {'2003 Q2': [], '2004 Q1': []}}}
        with patch.object(fetch, 'find_info_table_xml',
                          side_effect=lambda cik, acc, dashed: f'/Archives/{dashed}.txt'), \
             patch.object(fetch, 'sec_fetch', side_effect=originals.__getitem__), \
             patch('audit_13f_history.discover_restatements', return_value={}):
            fetch.backfill_history_gaps('1006438', data, filings)
        for quarter, accession, _, _, raw_count, total, warrant_value in self.reports:
            key = f'2003 {quarter.upper()}'
            holdings = data['history']['holdings'][key]
            self.assertEqual(sum(r['value'] for r in holdings), total)
            self.assertEqual([(r['shares'], r['value']) for r in holdings if r['cusip'] == '62940M138'],
                             [(323322, warrant_value)])
            self.assertIn('62940M104', [r['cusip'] for r in holdings])
            rec = data['history']['filing_sources'][key]['sourceReconciliation']
            self.assertEqual((rec['reportedEntries'], rec['parsedEntries'], rec['difference']),
                             (raw_count, raw_count, 0))
        self.assertEqual(data['history']['coverage']['missingQuarters'], [])
