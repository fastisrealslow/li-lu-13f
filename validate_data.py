"""Validate the same explicit file set that is committed and deployed."""
from price_storage import load_prices, referenced_shards
import argparse
import json
import math
import re
from pathlib import Path
import subprocess
import sys
from spinoff_events import validate_events


EXTRA_FILES = (
    "metadata_cache.json", "alerts_hk_persons.json", "spinoff.json", "spinoff_us.json",
    "run_status.json", "homework_summary.json", "value_screen.json",
)
OPTIONAL_FILES = ("resolved_cusip_map.json", "ai_supplement.json", "personal_portfolio.json", "security_symbol_changes.json", "security_lifecycle.json", "hk_privatization.json")


def read_json(path):
    def invalid_constant(value):
        raise ValueError(f"Non-finite JSON number: {value}")
    value = json.loads(path.read_text(encoding="utf-8"), parse_constant=invalid_constant)
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value



def validate_manager_allocations(holding,allow_fractional=False):
    allocations=holding.get('managerAllocations')
    if allocations is None:return
    if not isinstance(allocations,list) or not allocations:raise ValueError('Empty manager allocation breakdown')
    for row in allocations:
        if not isinstance(row,dict):raise ValueError('Invalid manager allocation row')
        ids=row.get('managerIds')
        # Column 7 is legitimately blank where no other included manager is
        # identified. Such a row cannot prove predecessor-manager continuity.
        if not isinstance(ids,list) or any(not isinstance(i,str) or not i.isdigit() for i in ids) or len(set(ids))!=len(ids):raise ValueError('Invalid manager identifiers')
        valid_shares=(type(row.get('shares')) in (int,float) and math.isfinite(row['shares']) and row['shares']>=0) if allow_fractional else type(row.get('shares')) is int and row['shares']>=0
        if not valid_shares or type(row.get('value')) is not int or row['value']<0:raise ValueError('Invalid manager quantities')
    if any(sum(row[k] for row in allocations)!=holding.get(k) for k in ['shares','value']):raise ValueError('Manager allocations disagree with consolidated holding')


def validate_history(history):
    if history is None:
        return
    quarters, values = history.get("quarters", []), history.get("values", [])
    if len(quarters) != len(values) or len(set(quarters)) != len(quarters):
        raise ValueError("History quarters/values must align without duplicate quarters")
    if any(not isinstance(q, str) or not re.fullmatch(r"\d{4} Q[1-4]", q) for q in quarters):
        raise ValueError("Invalid history quarter")
    for q, value in zip(quarters, values):
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or value < 0:
            raise ValueError(f"Invalid history value: {q}")
        holdings = history.get("holdings", {}).get(q)
        if holdings:
            source=history.get('filing_sources',{}).get(q,{})
            fractional_legacy=source.get('format')=='legacy_13f' and source.get('url','').startswith('https://www.sec.gov/Archives/') and source['url'].endswith('.txt')
            for holding in holdings:validate_manager_allocations(holding,allow_fractional=fractional_legacy)
            amounts = [h.get("value") for h in holdings]
            if any(not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or v < 0 for v in amounts):
                raise ValueError(f"Invalid historical holding value: {q}")
            # Legacy files rounded to whole millions. Reject larger discrepancies.
            if abs(sum(amounts) / 1_000_000 - value) > .500001:
                raise ValueError(f"History total disagrees with holdings: {q}")

    from audit_13f_history import VERSION,digest
    from urllib.parse import urlparse
    for q,proof in history.get('valueAudit',{}).items():
        if proof.get('version') != VERSION or proof.get('status') != 'verified':continue
        if proof.get('normalizedHash') != digest(history.get('holdings',{}).get(q,[])):
            raise ValueError(f'Historical values no longer match verified primary source: {q}')
        url=urlparse(proof.get('source',''))
        if url.scheme!='https' or url.hostname!='www.sec.gov' or not url.path.startswith('/Archives/'):
            raise ValueError(f'Value audit lacks primary SEC filing: {q}')
        anchors=proof.get('anchors',[])
        if len({a.get('ticker') for a in anchors})<3 or proof.get('factor') not in (1,1000,.001):
            raise ValueError(f'Value audit lacks independent unit proofs: {q}')
        agreeing=[a for a in anchors if a.get('candidates')==[proof['factor']]]
        if (any(a.get('currency')!='USD' or any(f!=proof['factor'] for f in a.get('candidates',[])) for a in anchors)
                or len({a.get('ticker') for a in anchors})!=len(anchors)
                or len(agreeing)<3 or len(agreeing)/len(anchors)<.8):
            raise ValueError(f'Value audit contains conflicting unit proofs: {q}')


def validate_hk_evidence(value):
    from datetime import date
    from urllib.parse import urlsplit
    if not isinstance(value.get("holdings"), list):
        raise ValueError("Missing HK disclosure holdings")
    for holding in value["holdings"]:
        if not re.fullmatch(r"\d{5}\.HK", holding.get("ticker", "")):
            raise ValueError("Invalid HK disclosure ticker")
        for record in holding.get("verified_disclosures", []):
            date.fromisoformat(record.get("event_date", ""))
            if not record.get("filing_ref"):
                raise ValueError("Missing HK filing reference")
            for key in ("source_url", "form_url"):
                if key == "form_url" and key not in record:
                    continue
                url = urlsplit(record.get(key, ""))
                if url.scheme != "https" or url.netloc != "di.hkex.com.hk":
                    raise ValueError("HK evidence must link to HKEX")
            shares, pct = record.get("shares"), record.get("pct")
            if type(shares) is not int or shares < 0 or type(pct) not in (int,float) or not math.isfinite(pct) or not 0 <= pct <= 100:
                raise ValueError("Invalid HK post-event position")
            issued = record.get('issued_shares')
            if issued is not None and (type(issued) is not int or issued <= 0):
                raise ValueError('Invalid HK issued share count')
            derivatives = record.get('derivative_interests')
            if derivatives is not None:
                if not isinstance(derivatives, list) or any(
                    not isinstance(d, dict) or not isinstance(d.get('code'), str) or
                    type(d.get('shares')) is not int or d['shares'] < 0 for d in derivatives
                ):
                    raise ValueError('Invalid HK derivative interest quantity')
            if 'short_shares' in record or 'short_pct' in record:
                short, short_pct = record.get('short_shares'), record.get('short_pct')
                if type(short) is not int or short < 0 or type(short_pct) not in (int,float) or not math.isfinite(short_pct) or not 0 <= short_pct <= 100:
                    raise ValueError('Invalid HK short interest')
        for record in holding.get('financial_disclosures', []):
            date.fromisoformat(record.get('as_of', ''))
            url = urlsplit(record.get('source_url', ''))
            if url.scheme != 'https' or url.netloc != 'www.sec.gov' or not url.path.startswith('/Archives/edgar/data/'):
                raise ValueError('Financial evidence must link to SEC EDGAR')
            amount, precision = record.get('reported_value_usd'), record.get('precision_usd')
            if type(amount) is not int or amount < 0 or type(precision) is not int or precision <= 0 or record.get('shares') is not None:
                raise ValueError('Investment value cannot be converted into HK shares')


def validate_holdings_snapshot(value):
    validate_history(value.get("history"))
    current = value.get("current", {})
    if not isinstance(current.get("holdings"), list) or not current.get("quarter"):
        raise ValueError("Missing current holdings or quarter")
    if "totalValue" in current and (type(current["totalValue"]) not in (int,float) or not math.isfinite(current["totalValue"]) or current["totalValue"]<0):
        raise ValueError("Invalid current total value")
    if "totalValue" in current and abs(current["totalValue"] - sum(h["value"] for h in current["holdings"])) > .01:
        raise ValueError("Current total disagrees with holdings")
    for h in current["holdings"] + current.get("previousHoldings", []):
        validate_manager_allocations(h)
        if not h.get("ticker"):
            raise ValueError("Missing holding ticker")
        for field in ("shares", "value"):
            number = h.get(field)
            if not isinstance(number, (int, float)) or isinstance(number, bool) or not math.isfinite(number) or number < 0:
                raise ValueError(f"Invalid {field} for {h['ticker']}")


def validate(root):
    root = Path(root)
    config = read_json(root / "investors.json")
    investors = config.get("investors")
    if not isinstance(investors, list) or not investors:
        raise ValueError("investors.json: missing investor list")
    roles = {name: "extra" for name in EXTRA_FILES}
    for inv in investors:
        for key in ("dataFile", "pricesFile", "hkFile"):
            name = inv.get(key)
            if name:
                if Path(name).name != name or not name.endswith(".json"):
                    raise ValueError(f"Invalid data path: {name}")
                roles[name] = key
    for name in OPTIONAL_FILES:
        if (root / name).exists():
            roles[name] = "extra"
    from security_lifecycle import events
    events(root)
    errors = []
    shard_files = set()
    for name, role in roles.items():
        try:
            value = load_prices(root / name) if role == 'pricesFile' else read_json(root / name)
            if name == "hk_privatization.json":
                from hk_privatization import validate_dataset
                validate_dataset(value)
            if name == 'personal_portfolio.json':
                from magic_formula import validate_dataset
                validate_dataset(value)
            if name == 'ai_supplement.json':
                from ai_supplement import tasks, valid_entry
                for task in tasks(root):
                    if not valid_entry(value.get('entries', {}).get(task['id']), task):
                        raise ValueError('AI summary does not match current source facts: '+task['id'])
            if name in ("spinoff.json", "spinoff_us.json"):
                validate_events(value)
            if role == "dataFile":
                validate_holdings_snapshot(value)
            if role == "hkFile":
                validate_hk_evidence(value)
            if role == "pricesFile":
                if not isinstance(value.get("quotes"), dict):
                    raise ValueError("Missing price quotes")
                shard_files.update(path.relative_to(root).as_posix() for path in referenced_shards(root / name))
            if name == "run_status.json" and not isinstance(value.get("runs"), list):
                raise ValueError("Missing run status list")
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            errors.append(f"{name}: {exc}")
    if errors:
        raise ValueError("\n".join(errors))
    return sorted(set(roles) | shard_files)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", action="store_true", help="Stage only after every file passes validation")
    args = parser.parse_args()
    try:
        files = validate(Path.cwd())
        if args.stage:
            subprocess.run(["git", "add", "--", *files], check=True)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(f"Data validation failed:\n{exc}", file=sys.stderr)
        return 1
    print(f"Validated {len(files)} data files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
