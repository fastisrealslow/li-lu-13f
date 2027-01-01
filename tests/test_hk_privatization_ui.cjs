const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');const c=vm.createContext({console,Date,URL,lang:'zh'});vm.runInContext(fs.readFileSync('hk_privatization_ui.js','utf8'),c);
const now=Date.parse('2026-12-31T08:00:00Z'),e={listedCurrent:true,status:'announced',terms:{value:2.5,currency:'HKD'},quote:{price:2,currency:'HKD',time:now/1000}};
test('price spread needs active verified current event; unknown dates not annualized',()=>{assert.equal(c.privatizationMetrics(e,now).spread,25);assert.equal(c.privatizationMetrics(e,now).annual,null);assert.equal(c.privatizationMetrics({...e,status:'completed'},now).spread,null);assert.equal(c.privatizationMetrics(e,now+5*86400000).spread,null);assert.equal(c.privatizationMetrics({...e,termsConflict:true},now).spread,null);});
test('known payment timing can estimate annualized return; safe links only',()=>{assert.ok(c.privatizationMetrics({...e,payment:{date:'2027-01-31'}},now).annual>25);assert.doesNotMatch(c.prLink('javascript:alert(1)','source'),/href/);});
test('history stage filters distinguish failed, effective and unknown; search Chinese or code',()=>{
 const all=[{...e,code:'01086',zhName:'好孩子国际',name:'Goodbaby',start:'2026-09-27',status:'failed',listedCurrent:false},{...e,code:'00626',name:'Public Financial',start:'2026-09-08',status:'completed',listedCurrent:false},{...e,code:'06929',name:'OrbusNeich',start:'2026-12-17'},{...e,code:'00001',name:'Unknown',start:'2026-02-01',status:'closed_unverified',listedCurrent:false}];
 assert.equal(c.privFiltered(all,'all','好孩子','latest')[0].code,'01086');
 assert.equal(c.privFiltered(all,'failed','','latest').length,1);
 assert.equal(c.privFiltered(all,'completed','','latest').length,1);
 assert.equal(c.privFiltered(all,'unverified','','latest').length,1);
 assert.equal(c.privFiltered(all,'history','','latest').length,3);
 assert.equal(c.privFiltered(all,'active','','latest').length,1);
});
test('responsive dossier exposes economics, official evidence and history without table',()=>{
 const html=c.prCard({...e,code:'01086',zhName:'好孩子国际',start:'2026-09-27',status:'failed',listedCurrent:false,documents:[]});
 assert.match(html,/pr-dossier/);assert.match(html,/好孩子国际/);assert.match(html,/失败/);assert.doesNotMatch(html,/<table/);
 const css=fs.readFileSync('hk_privatization_ui.css','utf8');
 assert.match(css,/@media\(max-width:650px\)/);assert.match(css,/grid-template-columns:repeat\(3,minmax\(0,1fr\)\)/);
});
test('latest official progress is separate from original state date and sorts by newest filing',()=>{
 const old={...e,code:'01168',statusDate:'2026-07-21',start:'2026-07-21',documents:[{date:'2026-12-31',url:'https://www1.hkexnews.hk/listedco/listconews/sehk/2026/1231/2026123100293.pdf',title:'Extension of Long Stop Date and Further Delay in Despatch of Scheme Document'}]};
 const newer={...e,code:'00002',statusDate:'2026-12-15',start:'2026-12-15',documents:[]};
 assert.equal(c.privFiltered([newer,old],'all','','latest')[0].code,'01168');
 assert.match(c.prCard(old),/状态：2026-07-21/);assert.match(c.prCard(old),/最新公告：2026-12-31 · 延期/);
 assert.match(c.prCard({...old,status:'completed',listedCurrent:false,payment:{date:'2027-01-15'}}),/最迟付款 \/ 寄票/);
});
