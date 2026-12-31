"""Build small, immutable browser snapshots from the validated source files.

The original financial datasets remain the source of truth. History is a
separate download; the first screen never needs the complete filing archive.
"""
from price_storage import load_prices
import argparse
import copy
import gzip
import hashlib
import json
import math
from pathlib import Path

import ai_supplement as ai
from portfolio_review import category, review
from holdings_diff import option_grouped
from reporting_scope import notice_covers
from security_identity import project as project_identities, project_prices
from trade_price_history import equity, key as trade_key

ROOT = Path(__file__).resolve().parent
ROW_FIELDS = ('ticker', 'cusip', 'name', 'cnName', 'cls', 'shares', 'value',
              'shareType', 'putCall', 'sector', 'shareAdjustment', 'reportedIdentity', 'identityEvidence', 'priceIdentityEvidence', 'displayName', 'sectorEn', 'optionGrouped', 'optionSourceRows')


def encoded(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode()


def read(path):
    return json.loads(path.read_text())


def browser_entry(entry):
    fields = ('source', 'sourceHash', 'facts', 'briefing', 'selection',
              'renderVersion', 'summary', 'mode', 'model')
    return copy.deepcopy({key: entry[key] for key in fields if key in entry})


def compact_row(row, managers=False):
    fields = (*ROW_FIELDS, 'prevShares', 'prevValue',
              *(('managerAllocations',) if managers else ()))
    result = {key: value for key, value in row.items() if key in fields}
    if option_grouped(row):
        result['optionGrouped'] = True
    return result


def display_data(data, limit=None):
    if not limit or len(data.get('current', {}).get('holdings', [])) <= limit:
        return data
    result = copy.deepcopy(data)
    current, history = result['current'], result.setdefault('history', {})
    original = current['holdings']
    current['holdings'] = sorted(original, key=lambda h: -h['value'])[:limit]
    key = lambda h: (h.get('cusip') or h.get('ticker'), h.get('shareType', 'SH'), h.get('putCall', ''))
    selected = {key(h) for h in current['holdings']}
    current['previousHoldings'] = [h for h in current.get('previousHoldings', history.get('holdings', {}).get(current.get('prevQuarter'), [])) if key(h) in selected]
    values = [sum(h['value'] for h in history['holdings'][q])/1e6 if history.get('holdings', {}).get(q) else history['values'][i]
              for i, q in enumerate(history.get('quarters', []))]
    history['portfolioValues'] = values
    history['holdings'] = {q: [h for h in rows if key(h) in selected] for q, rows in history.get('holdings', {}).items()}
    result.setdefault('meta', {})['browserScope'] = {'limit':limit, 'reportedHoldings':len(original), 'shownValue':sum(h['value'] for h in current['holdings'])}
    return result


def current_data(data, prices):
    result = copy.deepcopy(data)
    history = result.setdefault('history', {})
    all_rows = history.pop('holdings', {})
    history['values'] = history.get('portfolioValues') or [sum(row['value'] for row in all_rows[q]) / 1e6
        if all_rows.get(q) and all(type(row.get('value')) in (int, float)
            and math.isfinite(row['value']) and row['value'] >= 0 for row in all_rows[q])
        else history['values'][index] for index, q in enumerate(history.get('quarters', []))]
    history.pop('valueAudit', None)
    history['holdings'] = {}
    transition = result.get('meta', {}).get('reportingTransition', {})
    current = result['current']
    managers = bool(transition or current.get('reportingScope'))
    if 'previousHoldings' not in current and isinstance(all_rows.get(current.get('prevQuarter')), list):
        current['previousHoldings'] = all_rows[current['prevQuarter']]
    for key in ('holdings', 'previousHoldings'):
        if key in current:
            current[key] = [dict(row) for row in current[key]]
            if not managers:
                for row in current[key]:
                    if option_grouped(row):
                        row['optionGrouped'] = True
                    row.pop('managerAllocations', None)
    bridge = transition.get('fromQuarter')
    if bridge and bridge != current.get('quarter') and bridge in all_rows:
        history['holdings'][bridge] = all_rows[bridge]
    # Preserve exactly the evidence the existing security-class cost check uses,
    # without shipping thousands of unrelated rows for each reference quarter.
    needed = {}
    for row in current['holdings']:
        cost = prices.get('costBasis', {}).get(row['ticker'], {})
        for quarter in ((cost.get('recent') or {}).get('quarter'),
                        (cost.get('allTime') or {}).get('first')):
            if quarter:
                needed.setdefault(quarter, set()).add((row['ticker'], row.get('cusip')))
    history['costReferenceProofs'] = {
        quarter: [list(key) for key in sorted({(row['ticker'], row.get('cusip'))
            for row in all_rows.get(quarter, [])
            if row.get('shareType') == 'SH' and row.get('putCall') == ''
            and row.get('shares', 0) > 0
            and (row['ticker'], row.get('cusip')) in wanted}, key=str)]
        for quarter, wanted in needed.items()}
    return result


def current_prices(prices, tickers=None):
    result = copy.deepcopy(prices)
    result.pop('exitPerf', None)
    result.pop('sourceHistoryFingerprint', None)
    if result.get('tradePrices'):
        result['tradePrices'].pop('quoteRefresh',None)
        result['tradePrices']['entries'] = {k: {field: value for field, value in e.items() if field not in ('candles','priceBasis','checkedAt')} for k,e in result['tradePrices'].get('entries', {}).items() if tickers is None or e.get('ticker') in tickers}
        for e in result['tradePrices']['entries'].values():
            e['quarters'] = e.get('quarters', [])[-1:]
            e.pop('historicalSegments', None)
            e.pop('historicalSegmentGaps', None)
    if tickers is not None:
        result['quotes'] = {k:v for k,v in result.get('quotes', {}).items() if k in tickers}
        result['costBasis'] = {k:v for k,v in result.get('costBasis', {}).items() if k in tickers}
    for quote in result.get('quotes', {}).values():
        for key in ('shareActions', 'shareActionsSince', 'fetchedAt', 'verifiedName', 'symbol'):
            quote.pop(key, None)
    for cost in result.get('costBasis', {}).values():
        cost.pop('historyFingerprint', None)
    return result


def history_data(data, prices):
    history = copy.deepcopy(data.get('history', {}))
    history.pop('valueAudit', None)
    managers = bool(data.get('meta', {}).get('reportingTransition'))
    history['holdings'] = {quarter: [compact_row(row, managers) for row in rows]
        for quarter, rows in history.get('holdings', {}).items()}
    tickers = {h['ticker'] for rows in history.get('holdings', {}).values() for h in rows}
    trade = {'version': 1, 'entries': {k: {field: value for field,value in e.items() if field not in ('candles','priceBasis','checkedAt')} for k,e in prices.get('tradePrices', {}).get('entries', {}).items() if e.get('ticker') in tickers}}
    return {'version': 1, 'history': history, 'exitPerf': prices.get('exitPerf', {}),
            'tradePrices': trade, 'quotes': {k:v for k,v in prices.get('quotes', {}).items() if k in tickers}}


def quarterly_changes(data, prices, investor):
    current, meta = data['current'], data.get('meta', {})
    quarter, previous = current.get('quarter'), current.get('prevQuarter')
    result = review(data)
    if meta.get('portfolioMode') == 'public_projects':
        result = {'state': 'public_projects', 'complete': False, 'stats': {}, 'rows': []}
    elif result['state'] not in ('comparable', 'partial', 'scope_partial'):
        result['rows'] = []
    values_verified = not current.get('valueQuality') and previous not in data.get('history', {}).get('excludedValueQuarters', [])
    entries = prices.get('tradePrices', {}).get('entries', {})
    rows = []
    for holding in result['rows']:
        row = compact_row(holding)
        row.update(category=category(holding), sharesDelta=None, sharesChangePct=None)
        old = row.get('prevShares')
        if old is not None:
            row['sharesDelta'] = row['shares'] - old
            if old > 0:
                row['sharesChangePct'] = round(row['sharesDelta'] / old * 100, 8)
        if holding.get('scopeEntry'):
            row['scopeEntry'] = True
        if not values_verified:
            row['prevValue'] = row['value'] = None
        entry = entries.get(trade_key(holding))
        if (equity(holding) and not holding.get('scopeEntry') and row['category'] != 'unknown'
                and entry and entry.get('ticker') == row['ticker']
                and (not row.get('cusip') or entry.get('cusip') == row['cusip'])):
            trade = next((item for item in entry.get('quarters', []) if item['quarter'] == quarter), None)
            if trade:
                row['priceEstimate'] = {k: trade[k] for k in
                    ('quarter', 'action', 'buy', 'sell', 'averageCost', 'costBeforeSale', 'priceEvidence')
                    if k in trade}
        rows.append(row)
    sources = data.get('history', {}).get('filing_sources', {})
    notice = meta.get('reportingNotice') or {}
    verified_notice = notice if notice and notice_covers(data, notice.get('periodEnd')) else None
    return {'version': 1, 'investor': investor, 'quarter': quarter, 'previousQuarter': previous,
            'periodEnd': current.get('periodEnd'), 'filingDate': current.get('filingDate'),
            'filingSource': current.get('sourceFiling') or sources.get(quarter),
            'reportingNotice': verified_notice,
            'previousFilingSource': sources.get(previous), 'comparisonState': result['state'],
            'comparisonComplete': result['complete'], 'displayScope': meta.get('browserScope'),
            'valueCurrency': 'USD' if values_verified and result['state'] in ('comparable', 'partial', 'scope_partial') else None,
            'stats': result['stats'] if rows else None, 'rows': rows}


def build(root=ROOT, output=None):
    root = Path(root)
    output = Path(output) if output else root / 'browser'
    output.mkdir(parents=True, exist_ok=True)
    people = read(root / 'investors.json')['investors']
    cached = read(root / 'ai_supplement.json') if (root / 'ai_supplement.json').exists() else {}
    tasks = {task['id']: task for task in ai.tasks(root)}
    manifest = {'version': 1, 'investors': {}}
    def asset(ident, kind, value):
        body = encoded(value)
        digest = hashlib.sha256(body).hexdigest()
        name = f'{ident}-{kind}-{digest[:24]}.json'
        (output / name).write_bytes(body)
        compressed = gzip.compress(body, mtime=0)
        (output / (name + '.gz')).write_bytes(compressed)
        return {'file': 'browser/' + name, 'bytes': len(body), 'sha256': digest,
                'gzipFile': 'browser/' + name + '.gz', 'gzipBytes': len(compressed)}
    for person in people:
        ident = person['id']
        data, prices = read(root / person['dataFile']), load_prices(root / person['pricesFile'])
        prices = project_prices(data, prices)
        from security_lifecycle import events
        ids = {h.get('cusip') for rows in data.get('history', {}).get('holdings', {}).values() for h in rows}
        ids.update(h.get('cusip') for h in data.get('current', {}).get('holdings', []))
        prices['securityEvents'] = {k:v for k,v in events(root).items() if k in ids}
        data = display_data(project_identities(data), person.get('browserHoldingLimit'))
        from historical_labels import apply as apply_historical_labels
        apply_historical_labels(data)
        tickers = {h['ticker'] for h in data['current']['holdings']} if data.get('meta', {}).get('browserScope') else None
        overview = current_data(data, prices)
        entries, source_keys = {}, {}
        for kind in ('investor', 'holdings', 'history'):
            key = kind + ':' + ident
            task = tasks.get(key)
            if not task:
                continue
            entry = cached.get('entries', {}).get(key)
            if not ai.valid_entry(entry, task):
                entry = ai.make_entry(task, ai.fallback_selection(task['facts']))
            entry = browser_entry(entry)
            digest = hashlib.sha256(encoded(task['source'])).hexdigest()
            entry['source'] = {'browserSource': digest}
            entries[key] = entry
            source_keys[kind] = digest
        value = tasks.get('value')
        if value:
            entry = cached.get('entries', {}).get('value')
            entries['value'] = browser_entry(entry if ai.valid_entry(entry, value) else ai.make_entry(value, ai.fallback_selection(value['facts'])))
        overview['browserProjection'] = {'version': 1, 'sources': source_keys}
        history = asset(ident, 'history', {**history_data(data, prices), 'investor': ident})
        hk = read(root / person['hkFile']) if person.get('hkFile') and (root / person['hkFile']).exists() else None
        snapshot = asset(ident, 'current', {'version': 1, 'investor': ident,
            'data': overview, 'prices': current_prices(prices, {h['ticker'] for h in [*data['current']['holdings'], *data['current'].get('previousHoldings',data.get('history',{}).get('holdings',{}).get(data['current'].get('prevQuarter'),[]))]}), 'hk': hk,
            'insights': {'schemaVersion': 2, 'entries': entries}, 'history': history})
        manifest['investors'][ident] = {'snapshot': snapshot, 'history': history}
        if person.get('source13F'):
            manifest['investors'][ident]['quarterlyChanges'] = asset(ident, 'quarterly-changes', quarterly_changes(data, prices, ident))
    (output / 'manifest.json').write_bytes(encoded(manifest))
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', default=str(ROOT))
    parser.add_argument('--output')
    args = parser.parse_args()
    result = build(args.root, args.output)
    print('Browser snapshots:', len(result['investors']))
    for ident, entry in result['investors'].items():
        print(ident, entry['snapshot']['bytes'], 'bytes; history loaded on demand')
