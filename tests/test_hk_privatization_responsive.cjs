const test=require('node:test');
const assert=require('node:assert/strict');
const http=require('node:http');
const fs=require('node:fs');
const path=require('node:path');
const os=require('node:os');
const {spawn,spawnSync}=require('node:child_process');
const root=process.cwd();
const browsers=[process.env.CHROME_BIN,'google-chrome','google-chrome-stable','chromium','chromium-browser'].filter(Boolean);
const executable=browsers.find(x=>spawnSync(x,['--version'],{encoding:'utf8',timeout:5000}).status===0);
const qa=`<!doctype html><meta charset="utf-8"><body data-qa="pending"><script>
(async()=>{
const nap=ms=>new Promise(r=>setTimeout(r,ms));
const until=async(fn,label)=>{for(let i=0;i<300;i++){let v=fn();if(v)return v;await nap(100)}throw Error('Timed out: '+label)};
const results=[];
for(const w of [320,390,1200]){
 const frame=document.createElement('iframe');frame.style.cssText='border:0;width:'+w+'px;height:900px';frame.src='/index.html';document.body.append(frame);
 await until(()=>frame.contentDocument?.readyState==='complete'&&frame.contentDocument?.querySelector('#tab-privatization')&&frame.contentWindow?.switchTab,'page scripts '+w);
 const d=frame.contentDocument,win=frame.contentWindow;
 await until(()=>d.querySelector('#investorSelectorBar button')&&d.querySelector('#metaRow')&&!d.querySelector('#metaRow').textContent.includes('加载中'),'investor startup '+w);
 const button=[...d.querySelectorAll('.tab-btn')].find(n=>n.getAttribute('onclick')==="switchTab('privatization')");button.click();
 // Wait for the actual fetch/render, not a fixed sleep after an early click.
 await until(()=>d.querySelectorAll('.pr-card').length>0&&!d.querySelector('#tab-privatization').classList.contains('d-none'),'privatisation data '+w+' · '+d.querySelector('#privatizationContent')?.textContent.slice(0,120));
 const list=d.querySelector('.pr-results');const row=d.querySelector('.pr-card summary');const grid=d.querySelector('.pr-metrics');
 const check=()=>({width:win.innerWidth,docWidth:d.documentElement.scrollWidth,results:list.clientWidth,resultsScroll:list.scrollWidth,row:row.getBoundingClientRect().width,metricColumns:win.getComputedStyle(grid).gridTemplateColumns.split(' ').length,mobile:win.matchMedia('(max-width:650px)').matches});
 const item=check();if(item.width!==w||item.resultsScroll>item.results+2||item.docWidth>w+2||item.mobile!==(w<=650)||(w<=650&&item.metricColumns!==3&&!(w<=330&&item.metricColumns===2)))throw Error(JSON.stringify(item));
 const search=d.querySelector('[data-pr-search]');search.value='好孩子';search.dispatchEvent(new win.Event('input',{bubbles:true}));
 await until(()=>d.querySelectorAll('.pr-card').length===1,'Goodbaby search '+w);
 const card=d.querySelector('.pr-card');if(!card.textContent.includes('好孩子国际')||!card.textContent.includes('失败'))throw Error('history lookup missing');
 card.querySelector('summary').click();
 if(!card.querySelector('details').open||!card.querySelector('a[href*="2026122200848.pdf"]'))throw Error('history evidence cannot expand');
 if(d.querySelector('.pr-results').scrollWidth>d.querySelector('.pr-results').clientWidth+2)throw Error('expanded view overflows '+w);
 results.push(item);frame.remove();
}
document.body.dataset.qa='passed';document.body.textContent=JSON.stringify(results);
})().catch(e=>{document.body.dataset.qa='failed';document.body.textContent=String(e.stack||e)});
</script>`;
test('privatisation dashboard renders searchable history at phone and desktop widths in a real browser',{skip:!executable,timeout:95000},async()=>{
 const server=http.createServer((req,res)=>{
  const url=new URL(req.url,'http://localhost');
  if(url.pathname==='/__priv_qa'){res.setHeader('Content-Type','text/html; charset=utf-8');res.end(qa);return;}
  const file=path.resolve(root,'.'+(url.pathname==='/'?'/index.html':url.pathname));
  if(!file.startsWith(root+path.sep)||!fs.existsSync(file)||!fs.statSync(file).isFile()){res.writeHead(404);res.end();return;}
  const type={'.js':'text/javascript','.css':'text/css','.html':'text/html','.json':'application/json'}[path.extname(file)]||'application/octet-stream';
  res.setHeader('Content-Type',type+'; charset=utf-8');fs.createReadStream(file).pipe(res);
 });
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const profile=fs.mkdtempSync(path.join(os.tmpdir(),'13f-priv-qa-'));
 try{
  const args=['--headless','--no-sandbox','--disable-dev-shm-usage','--disable-background-networking','--no-first-run','--no-default-browser-check','--user-data-dir='+profile,'--virtual-time-budget=75000','--dump-dom','http://127.0.0.1:'+server.address().port+'/__priv_qa'];
  const output=await new Promise((resolve,reject)=>{
   const proc=spawn(executable,args);let out='',err='';const timer=setTimeout(()=>{proc.kill('SIGKILL');reject(Error('Chrome exceeded QA budget'))},85000);
   proc.stdout.on('data',b=>out+=b);proc.stderr.on('data',b=>err+=b);proc.on('error',reject);
   proc.on('close',code=>{clearTimeout(timer);if(code!==0)reject(Error(err));else resolve(out)});
  });
  assert.match(output,/data-qa="passed"/,output.slice(-3500));
  console.log(output.match(/<body data-qa="passed">(.*?)<\/body>/s)?.[1]||'Responsive browser smoke passed');
 }finally{server.closeAllConnections?.();await new Promise(resolve=>server.close(resolve));fs.rmSync(profile,{recursive:true,force:true});}
});
