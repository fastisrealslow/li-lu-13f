from pathlib import Path
import unittest
import copy
from holdings_diff import consolidate_holdings
from build_browser_assets import compact_row
from fetch_13f_all import parse_holdings


class OptionSeriesGroupsTests(unittest.TestCase):
    def test_verified_sec_2003_q4_retains_each_raw_label_without_changing_totals(self):
        path = Path(__file__).parent / 'fixtures/appaloosa-2003-q4.txt'
        rows = parse_holdings(path.read_bytes(), filing_date='2004-02-13')
        self.assertEqual((len(rows), sum(h['value'] for h in rows)), (26, 662331000))
        option = next(h for h in rows if h['cusip'] == '576206906')
        self.assertEqual((option['shares'], option['value']), (920, 148000))
        self.assertTrue(option['optionGrouped'])
        self.assertEqual([(r['name'], r['shares'], r['value']) for r in option['optionSourceRows']],
                         [('MEE Apr 20.00 Call Exp. 4/17/04', 420, 88000),
                          ('MEE Jan 20.00 Call Exp. 1/17/04', 500, 60000)])
        self.assertEqual(consolidate_holdings(rows), rows)
        self.assertEqual(compact_row(option)['optionSourceRows'], option['optionSourceRows'])

    def test_legacy_aggregate_no_reconstructed_labels_and_instruments_remain_separate(self):
        a = dict(ticker='?US Steel April 40 Calls', name='US Steel April 40 Calls',
                 cls='CALL', cusip='912909908', putCall='Call', shareType='SH', shares=1500, value=125000,
                 managerAllocations=[dict(shares=500, value=20000), dict(shares=1000, value=105000)])
        b = {**a, 'name':'US Steel July 45 Calls', 'shares':10, 'value':25,
             'managerAllocations':[dict(shares=10, value=25)]}
        before = copy.deepcopy(a)
        compact = compact_row(a)
        self.assertTrue(compact['optionGrouped'])
        self.assertNotIn('optionSourceRows', compact)
        result = consolidate_holdings([a,b,{**b,'putCall':'Put'},{**b,'putCall':''}])
        self.assertEqual(len(result), 3)
        self.assertEqual((result[0]['shares'],result[0]['value']), (1510,125025))
        self.assertNotIn('optionSourceRows', result[0])
        self.assertEqual(a,before)

    def test_two_source_labels_same_cusip_different_strikes_remain_exact(self):
        a = dict(ticker='?US Steel April 40 Calls', name='US Steel April 40 Calls',
                 cls='CALL', cusip='912909908', putCall='Call', shareType='SH', shares=500, value=20000)
        b = {**a,'name':'US Steel July 45 Calls','shares':1000,'value':105000}
        one = consolidate_holdings([a,b])[0]
        self.assertEqual((one['shares'],one['value']), (1500,125000))
        self.assertEqual([r['name'] for r in one['optionSourceRows']], [a['name'],b['name']])
        self.assertEqual(consolidate_holdings([one]),[one])
