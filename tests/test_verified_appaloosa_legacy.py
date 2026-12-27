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
