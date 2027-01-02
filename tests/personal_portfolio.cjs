const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {rank,esc,capitalReading,earningsReading,financialAmount,valuationReading,companyCard,explanations,equations}=require('../personal_portfolio.js');
const root=path.resolve(__dirname,'..');

test('personal tab follows trials and remains a separate panel',()=>{
  const html=fs.readFileSync(path.join(root,'index.html'),'utf8');
  assert(html.indexOf("switchTab('personal')")>html.indexOf("switchTab('game')"));
  assert(html.includes('id="tab-personal"'));
  const app=fs.readFileSync(path.join(root,'app.js'),'utf8');
  assert(app.includes("'game','personal'"));assert(app.includes("name==='personal'"));
});

test('ranking uses the two unrounded ratios, preserves ties, and excludes invalid denominators',()=>{
  const rows=[{id:'a',status:'ranked',earningsYield:.1,returnOnCapital:.2},
    {id:'b',status:'ranked',earningsYield:.1,returnOnCapital:.3},
    {id:'negative',status:'not_ranked',earningsYield:1,returnOnCapital:null}];
  const result=rank(rows);assert.equal(result[0].id,'b');assert.equal(rows[0].earningsRank,1);
  assert.equal(result[2].id,'negative');assert.equal(result[2].overallRank,undefined);
});

test('all report-backed holdings and IFBH watchlist stay visible in all annual modes',()=>{
  const data=JSON.parse(fs.readFileSync(path.join(root,'personal_portfolio.json'),'utf8'));
  for(const years of ['1','3','5']){
    const rows=rank(data.companies.map(c=>({...c.results[c.listings[0].ticker][years],id:c.id})));
    assert.equal(rows.length,11);assert.equal(new Set(rows.map(r=>r.id)).size,11);
    rows.filter(r=>r.status==='ranked').forEach(r=>assert.equal(r.rankSum,r.earningsRank+r.capitalRank));
  }
});

test('financial-source evidence is safely escaped',()=>{
  assert.equal(esc('<script>"&'), '&lt;script&gt;&quot;&amp;');
});

test('negative capital distinguishes arithmetic from a usable ROC and zero never divides',()=>{
  const negative=capitalReading({ebit:12310000000,investedCapital:-3407000000,returnOnCapital:null});
  assert.equal(negative.label,'不适用');assert.equal(negative.applicable,false);
  assert(Math.abs(negative.arithmetic-(-3.6131493982976224))<1e-12);
  const zero=capitalReading({ebit:1,investedCapital:0,returnOnCapital:null});
  assert.equal(zero.arithmetic,null);assert.equal(zero.applicable,false);
  const loss=capitalReading({ebit:-1,investedCapital:10,returnOnCapital:-.1});
  assert.equal(loss.label,'-10.00%');assert.equal(loss.applicable,true);
  assert.equal(capitalReading({}).label,'待更新');
});

test('every holding explains actual EV and capital numbers in both modes with ranking scope',()=>{
  const data=JSON.parse(fs.readFileSync(path.join(root,'personal_portfolio.json'),'utf8'));
  for(const years of ['1','3']){
    const rows=rank(data.companies.map(c=>({...c.results[c.listings[0].ticker][years],id:c.id})));
    const eligible=rows.filter(r=>r.status==='ranked').length;
    for(const r of rows){
      const c=data.companies.find(c=>c.id===r.id),notes=explanations(c,r,eligible);
      if(r.status==='incomplete'){assert.equal(notes.length,0);assert.equal(equations(c,r),'');continue;}
      assert(notes.some(n=>n.title.includes('盈利收益率')));
      assert(notes.some(n=>n.title.includes('资本分母')));
      const text=notes.map(n=>n.body).join(' ');
      assert(!/NaN|Infinity|undefined/.test(text));
      if(r.status==='ranked')assert(text.includes(`只有 ${eligible} 只`));
      if(r.investedCapital<0 && r.ebit>0)assert(text.includes('不表示公司亏损'));
      const html=equations(c,r);
      assert(html.includes('ROC = EBIT ÷ (净运营资本＋有形固定资本)'));
      assert(html.includes('经营性流动资产'));
      if(r.investedCapital<0){assert(html.includes('负百分比只展示算术结果'));assert(html.includes('不等于公司净资产为负'));assert(html.includes('供应商账期、客户预付款'));assert(!html.includes('= <b>—</b>'));}
      if(years==='3')assert(html.includes('平均有形经营资本'));
    }
  }
});

test('explanations respond to new prices without changing the capital diagnosis',()=>{
  const data=JSON.parse(fs.readFileSync(path.join(root,'personal_portfolio.json'),'utf8'));
  const c=data.companies.find(c=>c.id==='lining'),r=c.results[c.listings[0].ticker]['1'];
  const higher={...r,equityValue:r.equityValue*2,enterpriseValue:r.enterpriseValue+r.equityValue};
  higher.earningsYield=r.ebit/higher.enterpriseValue;
  const old=explanations(c,r),next=explanations(c,higher);
  assert.notEqual(old[0].body,next[0].body);assert.equal(old[1].body,next[1].body);
});

test('Tencent Music other gains are identified as already included, never added twice',()=>{
  const data=JSON.parse(fs.readFileSync(path.join(root,'personal_portfolio.json'),'utf8'));
  const c=data.companies.find(c=>c.id==='tme'),r=c.results[c.listings[0].ticker]['1'];
  const notes=explanations(c,r);
  assert(notes.some(n=>n.body.includes('不再重复相加')));
});

test('5-year mode exists and IFBH is not ranked without complete periods',()=>{
  const data=JSON.parse(fs.readFileSync(path.join(root,'personal_portfolio.json'),'utf8'));
  const c=data.companies.find(c=>c.id==='ifbh');assert.equal(c.watchlist,true);assert.equal(c.results['6603.HK']['5'].status,'incomplete');
  assert(fs.readFileSync(path.join(root,'personal_portfolio.js'),'utf8').includes('data-years=\"5\"'));
});

test('IFBH summary displays both negative denominators and EBIT; arithmetic only in detail',()=>{
  const data=JSON.parse(fs.readFileSync(path.join(root,'personal_portfolio.json'),'utf8'));
  const c=data.companies.find(c=>c.id==='ifbh'),r=c.results['6603.HK']['1'];
  const card=companyCard(c,r,0),summary=card.split('</summary>')[0],detail=card.slice(summary.length);
  assert(summary.includes('EV '+financialAmount(r.enterpriseValue/r.quote.fxToReportCurrency,'HKD')));
  assert(summary.includes('有形经营资本 '+financialAmount(r.investedCapital/r.quote.fxToReportCurrency,'HKD')));
  assert(summary.includes('EBIT '+financialAmount(r.ebit/r.quote.fxToReportCurrency,'HKD')));
  assert(summary.includes('收盘价 '+new Intl.NumberFormat('zh-CN',{maximumFractionDigits:6}).format(r.quote.price)+' HKD'));
  assert(summary.includes('不参与'));assert.equal((summary.match(/不适用/g)||[]).length,2);
  assert(!summary.includes('-30.82%'));assert(!summary.includes('-1702.02%'));
  assert(detail.includes('仅为算术结果'));assert(detail.includes((r.ebit/r.enterpriseValue*100).toFixed(2)+'%'));
  assert(detail.includes((r.ebit/r.investedCapital*100).toFixed(2)+'%'));
});
test('zero denominator is undefined; negative EBIT with positive denominator stays numeric',()=>{
  const zero=earningsReading({ebit:10,enterpriseValue:0,earningsYield:null});
  assert.equal(zero.arithmetic,null);assert.equal(zero.label,'不适用');
  const loss=earningsReading({ebit:-5,enterpriseValue:50,earningsYield:-.1});
  assert.equal(loss.label,'-10.00%');assert.equal(loss.applicable,true);
});
test('insufficient history is explicitly different from a nonpositive denominator',()=>{
  const data=JSON.parse(fs.readFileSync(path.join(root,'personal_portfolio.json'),'utf8'));
  const c=data.companies.find(c=>c.id==='ifbh');
  for(const years of [3,5]){
    const html=companyCard(c,c.results['6603.HK'][years],0),summary=html.split('</summary>')[0];
    assert(summary.includes('财报不足'));assert(summary.includes('完整年度 2/'+years));
    assert(!summary.includes('EV 为负'));assert(!summary.includes('不适用'));
    assert(!/NaN|Infinity|undefined/.test(html));
  }
});

test('market-native valuation is available independently of 1/3/5 history and ADS units',()=>{
 const data=JSON.parse(fs.readFileSync(path.join(root,'personal_portfolio.json'),'utf8'));
 for(const c of data.companies)for(const l of c.listings){
   for(const years of ['1','3','5']){
     const r=c.results[l.ticker][years],v=valuationReading(c,r);
     const latest=c.latestBalance||[...c.annuals].sort((a,b)=>b.end.localeCompare(a.end))[0];
     assert(Math.abs(v.marketCap-r.quote.price*latest.facts.ordinaryShares.value/l.ordinarySharesPerQuoteUnit)<.01);
     assert(Number.isFinite(v.profit));assert(Number.isFinite(v.equity));
     if(v.profit>0)assert(Math.abs(v.pe-v.marketCap/v.profit)<1e-10);
     if(v.equity>0)assert(Math.abs(v.pb-v.marketCap/v.equity)<1e-10);
     const card=companyCard(c,r,0).split('</summary>')[0];assert(card.includes('总市值'));assert(card.includes('有形市净率'));
     assert(card.includes(financialAmount(v.marketCap,l.currency)));assert(!/NaN|Infinity|undefined/.test(card));
   }
 }
});
test('IFBH uses reported TTM profit and tangible parent equity, shown in HKD',()=>{
 const c=JSON.parse(fs.readFileSync(path.join(root,'personal_portfolio.json'),'utf8')).companies.find(c=>c.id==='ifbh');
 const r=c.results['6603.HK']['1'],v=valuationReading(c,r);
 if(c.bookValuation.annual.end!=='2025-12-31' || c.bookValuation.interim?.end!=='2026-06-30')return;
 assert.equal(v.profitPeriod,'2026-06-30');assert.equal(v.balanceDate,'2026-06-30');assert(v.ttm);
 assert(Math.abs(v.profit-(22768000+4582000-14976000)/r.quote.fxToReportCurrency)<.001);
 assert(Math.abs(v.equity-(164657000-7311000)/r.quote.fxToReportCurrency)<.001);
 assert(Math.abs(v.marketCap-264778000*r.quote.price)<.001);
});
test('non-positive book and profit are distinguished from missing evidence',()=>{
 const data=JSON.parse(fs.readFileSync(path.join(root,'personal_portfolio.json'),'utf8'));
 const c=structuredClone(data.companies.find(c=>c.id==='ifbh')),r=c.results['6603.HK']['1'];
 c.bookValuation.interim.facts.netProfit.value=-100000000;
 c.bookValuation.interim.facts.parentEquity.value=0;
 const v=valuationReading(c,r);assert.equal(v.pe,null);assert.equal(v.pb,null);
 const summary=companyCard(c,r,0).split('</summary>')[0];assert(summary.includes('亏损/零'));assert(summary.includes('不适用'));
 delete c.bookValuation;assert(companyCard(c,r,0).split('</summary>')[0].includes('待核'));
});
