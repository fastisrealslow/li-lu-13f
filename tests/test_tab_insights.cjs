const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const root = path.join(__dirname, '..');
const read = name => JSON.parse(fs.readFileSync(path.join(root, name), 'utf8'));
function app() {
  const nodes = new Map();
  const el = id => {
    if (!nodes.has(id)) nodes.set(id, {innerHTML:'', style:{}});
    return nodes.get(id);
  };
  const context = vm.createContext({console, Date, localStorage:{getItem:()=>null}, window:{innerWidth:1440},
    document:{readyState:'loading', addEventListener(){}, getElementById:el}});
  vm.runInContext(fs.readFileSync(path.join(root, 'app.js'), 'utf8'), context);
  context.config = read('investors.json').investors;
  context.artifact = read('ai_supplement.json');
  const run = code => vm.runInContext(code, context);
  run('INVESTOR_CFG_BY_ID=Object.fromEntries(config.map(c=>[c.id,c]));_aiSupplement=artifact');
  return {context, el, run};
}
test('published summaries match each investor and each independent tab source in both languages', () => {
  const a = app();
  for (const cfg of a.context.config) {
    a.context.snapshot = read(cfg.dataFile);
    a.context.id = cfg.id;
    a.run('investor=id;data=snapshot');
    for (const kind of ['holdings','history']) {
      a.context.kind = kind;
      if (!a.context.artifact.entries[kind+':'+cfg.id]) continue;
      for (const language of ['zh','en']) {
        a.context.language = language;
        assert.equal(a.run('lang=language;!!scopedSummaryEntry(kind,data)'), true, `${kind}/${cfg.id}/${language}`);
        a.run('renderScopedInsight(kind)');
        const html=a.el(kind==='holdings'?'holdingsInsight':'historyInsight').innerHTML;
        assert.ok(html.includes('briefing-headline'),`${kind}/${cfg.id}/${language}`);
        assert.ok(html.includes('briefing-lead'),`${kind}/${cfg.id}/${language}`);
        assert.ok(!html.includes('scope-lens'));
        assert.ok(!html.includes('重点（非完整名单）'));
      }
    }
    a.run("lang='zh';renderInsights()");
    const contents=['holdingsInsight','changesAISummary','historyInsight'].map(id=>a.el(id).innerHTML);
    assert.equal(new Set(contents).size, 3, cfg.id);
  }
});
test('historical corrections invalidate history alone; current corrections invalidate both tab summaries', () => {
  const a=app();a.context.snapshot=read('data.json');
  a.run("investor='lilu';data=snapshot");
  assert.ok(a.run("scopedSummaryEntry('holdings',data)"));
  assert.ok(a.run("scopedSummaryEntry('history',data)"));
  a.run('data.history.holdings[Object.keys(data.history.holdings)[0]][0].value+=1');
  assert.ok(a.run("scopedSummaryEntry('holdings',data)"));
  assert.equal(a.run("scopedSummaryEntry('history',data)"),null);
  a.run('data.current.holdings[0].shares+=1');
  assert.equal(a.run("scopedSummaryEntry('holdings',data)"),null);
});
test('invalid selected text and omission of a mandatory option limitation cannot display as AI', () => {
  const a=app();
  const cfg=a.context.config.find(c=>a.context.artifact.entries['holdings:'+c.id]?.facts.requiredIds.length);
  assert.ok(cfg);
  a.context.id=cfg.id;a.context.snapshot=read(cfg.dataFile);
  a.run("investor=id;data=snapshot;_aiSupplement.entries['holdings:'+id].summary+='错误数字 999'");
  assert.equal(a.run("scopedSummaryEntry('holdings',data)"),null);
  a.context.artifact=read('ai_supplement.json');a.run('_aiSupplement=artifact');
  a.run("_aiSupplement.entries['holdings:'+id].selection.factIds=['f0']");
  assert.equal(a.run("scopedSummaryEntry('holdings',data)"),null);
});
test('value overview excludes opposing directions and explains stock-level veto', () => {
  const a=app();a.context.rows=[
    {ticker:'MIX',mos:25,totalHolders:3,investors:[{chg:'added',weightGatePass:true},{chg:'trimmed',weightGatePass:true}]},
    {ticker:'SOLO',mos:10,totalHolders:4,investors:[{chg:'new',weightGatePass:true}]},
    {ticker:'HOLD',mos:30,investors:[{chg:'hold',weightGatePass:true}]}
  ];
  const zh=a.run('valueScreenOverview(rows,false)');
  assert.match(zh,/本轮 2 只/);assert.match(zh,/其中 1 只价格/);assert.match(zh,/0 只同时有至少两位/);
  assert.match(zh,/任一追踪投资人确认减持或清仓，整只股票排除/);assert.doesNotMatch(zh,/MIX/);
  assert.match(a.run('valueScreenOverview(rows,true)'),/excludes the entire security/);
});
test('narrative headings and evidence are escaped and generic advice does not replace the figures',()=>{
  const a=app();a.context.b={version:1,headline:['<img src=x>','<img src=x>'],lead:['90% 与 10%','90% and 10%'],details:[{label:['重点','Evidence'],text:['<script>bad</script>','<script>bad</script>']}],notes:[]};
  const html=a.run('briefingHTML(b)');
  assert.match(html,/&lt;img/);assert.match(html,/&lt;script/);assert.ok(!html.includes('<script>'));
  assert.match(html,/90% 与 10%/);
  assert.ok(!html.includes('scope-lens'));
});
test('holdings stay concise before AI loads and old instructional briefings cannot return',()=>{
  const a=app();a.context.snapshot=read('data.json');a.run("investor='lilu';data=snapshot;_aiSupplement={entries:{}}");
  a.run("renderScopedInsight('holdings')");
  assert.doesNotMatch(a.el('holdingsInsight').innerHTML,/怎么用这页|先研究|未分类证券|行业重心|briefing-takeaway/);
  assert.match(a.el('holdingsInsight').innerHTML,/前三项占/);
  a.run("data.current.valueQuality='unverified'");
  assert.match(a.run("scopePanelHTML('holdings',['数字待核实'])"),/申报金额待核实/);
  a.context.entry={briefing:{version:1,headline:['旧标题','Old title'],lead:['旧的冗长说明','Old instructions'],readerGuide:['怎么用这页','How to use'],details:[],notes:[]}};
  assert.doesNotMatch(a.run("scopePanelHTML('holdings',['数字待核实'],entry)"),/旧的冗长说明|briefing-takeaway|怎么用这页/);
  assert.doesNotMatch(a.run('briefingHTML(entry.briefing)'),/怎么用这页|How to use/);
  assert.equal(a.context.entry.briefing.readerGuide[0],'怎么用这页');
});
test('option rows explain the long right, exact notional denominator and unavailable strike',()=>{
  const a=app();a.context.snapshot=read('tests/fixtures/appaloosa-2026-q2.json');a.run("investor='tepper';data=snapshot;lang='zh'");
  a.context.option=a.context.snapshot.current.holdings.find(h=>h.ticker==='BRK/B');
  const html=a.run('optionPositionHTML(option,data.current)');
  assert.match(html,/买入／持有看跌期权/);assert.match(html,/25,000 股，不是合约张数/);
  assert.match(html,/12,509,750 ÷ \$7,725,383,349 = 0.16%/);
  assert.match(html,/卖出标的的权利/);assert.ok(html.length<1100);
  assert.match(html,/未披露行权价、到期日和权利金/);
  assert.match(html,/0001656456-26-000003-index.html/);
  assert.doesNotMatch(html,/250 张|行权价.*500\.39/);
  a.run('data.current.valueQuality=true');
  assert.doesNotMatch(a.run('optionPositionHTML(option,data.current)'),/= 0.16%/);
  a.run("option.putCall='Call';lang='en'");
  assert.match(a.run('optionPositionHTML(option,data.current)'),/right to buy/);
  a.run("lang='zh';option.name='<img src=x>';option.cnName='<img src=x>'");
  assert.doesNotMatch(a.run('optionPositionHTML(option,data.current)'),/<img/);
});
test('the legend uses the actual badge renderers and only current table categories',()=>{
  const a=app();a.run("data={current:{quarter:'2026 Q2',prevQuarter:'2026 Q1',previousHoldings:[]}};lang='zh'");
  a.context.rows=[{shares:100,prevShares:100},{shares:90,prevShares:100}];
  const html=a.run('holdingsLegendHTML(rows,[20,10,-1])');
  assert.match(html,/股数不变/);assert.match(html,/position-change trimmed/);
  assert.match(html,/legend-swatch deep/);assert.match(html,/legend-swatch watch/);assert.match(html,/legend-swatch negative/);
  assert.doesNotMatch(html,/position-change new|position-change exited|🟢|⚡/);
  assert.equal(a.run("costGapTone(20)"),'deep');assert.equal(a.run("costGapTone(10)"),'watch');assert.equal(a.run("costGapTone(9.99)"),'positive');
  a.run("data.current.prevQuarter='2025 Q4'");
  assert.doesNotMatch(a.run('holdingsLegendHTML(rows,[])'),/股数不变|减仓/);
});
test('fallback holdings conclusions stay current and expose actual option coverage',()=>{
  const a=app();a.context.snapshot=read('tests/fixtures/appaloosa-2026-q2.json');a.run("investor='tepper';data=snapshot;lang='zh';_aiSupplement={entries:{}}");
  a.run("renderScopedInsight('holdings')");
  const html=a.el('holdingsInsight').innerHTML;
  assert.match(html,/BRK\/B PUT 覆盖标的 25,000 股、名义占比 0.16%/);
  assert.doesNotMatch(html,/怎么用|行业|先看|先研究/);
});
test('model topic ordering preserves the whole narrative and rejects foreign topics',()=>{
  const a=app();a.context.b={version:1,headline:['主线','Main point'],lead:['50%','50%'],details:[{label:['第一','First'],text:['10%','10%']},{label:['第二','Second'],text:['20%','20%']},{label:['第三','Third'],text:['30%','30%']}],notes:[]};
  const ordered=JSON.parse(a.run("JSON.stringify(orderedBriefing(b,['t2','t0']))"));
  assert.deepEqual(ordered.details.map(d=>d.text[0]),['30%','10%','20%']);
  assert.deepEqual(ordered.headline,a.context.b.headline);assert.equal(ordered.lead[0],'50%');
  assert.equal(a.run("orderedBriefing(b,['t0','t0'])"),null);
  assert.equal(a.run("orderedBriefing(b,['t999'])"),null);
});
test('reporting scope changes break chart lines and never produce a cross-scope growth claim', () => {
  const a=app();a.run("data={current:{quarter:'2026 Q2'},meta:{reportingTransition:{comparisonScopeChanged:true,fromQuarter:'2026 Q2'}}}");
  assert.equal(a.run("historySegments(['2026 Q1','2026 Q2']).length"),2);
  const text=a.run("generateHistoryInsight(['2026 Q1','2026 Q2'],[10,1000])");
  assert.ok(!text.includes('9900'));assert.match(text,/申报范围/);
});
test('an older empty value response cannot replace a newer language result', async () => {
  const a=app();let release;let requests=0;
  a.context.fetch=()=>++requests===1?new Promise(resolve=>release=resolve):Promise.resolve({ok:true,json:async()=>({rule:"exclude_any_confirmed_reduction_or_exit_min_qualified_weight_1pct_signal_v1",candidates:[]})});
  const older=a.run("lang='zh';renderHomework()");
  await a.run("lang='en';renderHomework()");
  release({ok:true,json:async()=>({rule:"exclude_any_confirmed_reduction_or_exit_min_qualified_weight_1pct_signal_v1",candidates:[]})});await older;
  assert.match(a.el('homeworkContent').innerHTML,/No candidates/);
  assert.ok(!a.el('homeworkContent').innerHTML.includes('暂无'));
});
test('a value cache hit cancels older requests and caches never cross languages', async () => {
  const a=app();let release;
  a.context.fetch=()=>new Promise(resolve=>release=resolve);
  const older=a.run("lang='zh';renderHomework()");
  a.run("_homeworkCache='newer cached result';_homeworkCachedAt=Date.now();_homeworkCachedLanguage='zh'");
  await a.run('renderHomework()');
  release({ok:true,json:async()=>({rule:"exclude_any_confirmed_reduction_or_exit_min_qualified_weight_1pct_signal_v1",candidates:[]})});await older;
  assert.equal(a.el('homeworkContent').innerHTML,'newer cached result');
  a.context.fetch=async()=>({ok:true,json:async()=>({rule:"exclude_any_confirmed_reduction_or_exit_min_qualified_weight_1pct_signal_v1",candidates:[]})});
  await a.run("lang='en';renderHomework()");
  assert.match(a.el('homeworkContent').innerHTML,/No candidates/);
});

test('spin-off parent price cannot be compared with the old combined company cost',()=>{
  const a=app();a.context.snapshot={current:{periodEnd:'2026-06-30',quarter:'2026 Q2',holdings:[]}};
  a.context.h={ticker:'NEW',cusip:'123456789',shares:10,value:400,shareType:'SH'};
  a.context.p={corporateActions:{'123456789':{preserveCost:false,effectiveDate:'2026-10-27'}},costBasis:{NEW:{recent:{buy:40,quarter:'2026 Q2'}}}};
  assert.equal(a.run('holdingCostState(h,snapshot,p).reason'),'corporate_action');
});
