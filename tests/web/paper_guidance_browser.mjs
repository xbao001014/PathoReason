// Component/browser integration with synthetic HTTP receipts. No model or research service.
import {spawn,execFileSync} from 'node:child_process';
import {createServer} from 'node:http';
import {mkdtempSync,readFileSync,writeFileSync,existsSync,mkdirSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {tmpdir} from 'node:os';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';

const root=resolve('.'),out=process.argv[2]||'/tmp/pathoreason-paper-browser';mkdirSync(out,{recursive:true});
execFileSync(join(root,'apps/web/node_modules/.bin/esbuild'),['--bundle','--jsx=automatic','--loader=tsx','--outfile='+join(out,'preview.js')],{cwd:join(root,'apps/web'),input:`import {useState} from '${root}/apps/web/node_modules/react';import {createRoot} from '${root}/apps/web/node_modules/react-dom/client';import {ProjectCreationDialog} from '${root}/apps/web/src/CreationDialogs';import {PaperGuidancePanel} from '${root}/apps/web/src/PaperGuidance';import '${root}/apps/web/src/tokens.css';import '${root}/apps/web/src/style.css';import '${root}/apps/web/src/status.css';function Harness(){const [open,setOpen]=useState(false),[pid,setPid]=useState(''),[draft,setDraft]=useState('');return <main style={{maxWidth:960,margin:'auto',padding:16}}><button id="new" onClick={()=>setOpen(true)}>新建项目</button><div id="created">{pid}</div>{open&&<ProjectCreationDialog server close={()=>setOpen(false)} onCreated={async p=>{setPid(p);setOpen(false);}}/>}<PaperGuidancePanel pid="prj_paper" canEdit onDiscuss={text=>setDraft(text)}/><textarea id="draft" value={draft} readOnly aria-label="合成草稿"/></main>;}createRoot(document.getElementById('root')).render(<Harness/>);`,stdio:['pipe','pipe','pipe']});
const aspects=['question','cohort','eligibility','unit','modalities','endpoint','steps','methods','comparators','split','validation','interpretation','limitations'];
let view,writes,created,unknownCreate,unknownDecision;
function reset(){
 writes=[];created=new Map();unknownCreate=false;unknownDecision=false;
 const facts=aspects.map((aspect,i)=>({id:'fact_'+aspect,aspect,status:i?'unknown':'reported',statement:i?'原文未说明这个参数':'原文研究问题。'.repeat(12),citations:i?[]:[{document_id:'paperdoc_fixture',page:2,section:'Methods',quote:'Synthetic exact original source quote.'}]}));
 view={schema_version:'pathoreason.paper-guidance/1',project_id:'prj_paper',revision:2,digest:'a'.repeat(64),origin:{mode:'paper_guided',target:'合成目标对象与长文本可读性检查',borrow:'研究路线',reference:{kind:'link',locator:'https://example.test/source'}},phase:'awaiting_adoption',documents:[{id:'paperdoc_fixture',role:'main',format:'pdf',status:'extracted',coverage:'full_text',integrity:'verified',page_count:12,sha256:'b'.repeat(64),source_url:'https://example.test/source'}],packages:[{id:'paperpkg_fixture',origin_revision:2,current:true,stale:false,created_at:'2026-12-01T01:00:00Z',pattern:{title:'合成参考论文',core_question:'合成研究问题',reading_coverage:'full_text',facts,limitations:['合成材料，仅验证工程交互']},adaptation:{goal:'transfer',objective:'新对象的独立科学问题',items:facts.map(f=>({fact_id:f.id,decision:f.status==='reported'?'adjust':'pending',new_design:'重新定义终点并核对新对象的数据条件。'.repeat(4),reason:'对象变化需要独立证据。'})),data_gaps:[{description:'缺少外部验证队列',blocking:true}],minimum_validation:['先核对患者分组'],costs:'尚未授权计算',supported_conclusions:['不能直接比较跨病种指标'],unsupported_steps:['尚无该环节执行器'],comparability_limits:'迁移结果与原文分开报告'},artifacts:{pattern:'art_pattern',adaptation:'art_adaptation'}}],decisions:[],history:[],next_action:'核对原设计与新设计，采用方案或提出修改。',execution_authority:false};
}
reset();
const server=createServer((req,res)=>{let chunks=[];req.on('data',c=>chunks.push(c));req.on('end',()=>{
 const url=new URL(req.url,'http://localhost'),path=url.pathname,raw=Buffer.concat(chunks);
 const json=(value,status=200)=>{res.writeHead(status,{'Content-Type':'application/json'});res.end(JSON.stringify(value));};
 if(!path.startsWith('/api/')){if(path==='/preview.js'||path==='/preview.css'){res.setHeader('Content-Type',path.endsWith('js')?'text/javascript':'text/css');res.end(readFileSync(join(out,path.slice(1))));}else{res.setHeader('Content-Type','text/html');res.end('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/preview.css"><div id="root"></div><script src="/preview.js"></script>');}return;}
 const body=raw.length&&req.headers['content-type']!=='application/pdf'?JSON.parse(raw):null;
 if(req.method!=='GET')writes.push({path,method:req.method,body,bytes:raw.length,key:url.searchParams.get('request_key')});
 if(path==='/api/v2/formal-studies'){
  if(!created.has(body.request_key))created.set(body.request_key,'prj_created_'+created.size);
  if(unknownCreate){unknownCreate=false;res.writeHead(200,{'Content-Type':'application/json'});res.end('{');return;}
  json({project_id:created.get(body.request_key),budget:body.budget});return;
 }
 if(path.endsWith('/paper-guidance/pdf')){json({...view,revision:2});return;}
 if(path.endsWith('/paper-guidance/decision')){
  if(body.expected_revision!==view.revision||body.package_id!==view.packages[0]?.id){json({detail:'paper_package_changed'},409);return;}
  view.phase=body.action==='adopt'?'adopted':'revision_requested';view.decisions=[{package_id:body.package_id,action:body.action,feedback:body.feedback}];
  if(unknownDecision){unknownDecision=false;res.writeHead(200,{'Content-Type':'application/json'});res.end('{');return;}json(view);return;
 }
 if(path.endsWith('/paper-guidance')&&req.method==='PUT'){view={...view,revision:view.revision+1,origin:body.origin,phase:'preparing',packages:view.packages.map(p=>({...p,current:false,stale:true}))};json(view);return;}
 if(path.endsWith('/paper-guidance')){json(view);return;}
 json({detail:'unhandled_fixture_request'},404);
 });});
await new Promise(r=>server.listen(0,'127.0.0.1',r));
const profile=mkdtempSync(join(tmpdir(),'paper-browser-')),chrome=spawn(process.env.CHROMIUM_PATH||'/home/bbbxn/.local/bin/chromium',['--headless','--no-sandbox','--disable-gpu','--remote-debugging-port=0','--user-data-dir='+profile,'about:blank'],{stdio:'ignore'});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));let ws,sid,id=0;const pending=new Map(),errors=[],results=[];
function call(method,params={},session=sid){return new Promise((resolve,reject)=>{const n=++id,timer=setTimeout(()=>{pending.delete(n);reject(new Error('CDP timeout '+method));},15000);pending.set(n,{resolve:v=>{clearTimeout(timer);resolve(v);},reject:e=>{clearTimeout(timer);reject(e);}});ws.send(JSON.stringify({id:n,method,params,...(session?{sessionId:session}:{})}));});}
async function evaluate(expression){const r=await call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});if(r.exceptionDetails)throw Error(JSON.stringify(r.exceptionDetails));return r.result.value;}
async function until(expression){for(let n=0;n<120;n++){if(await evaluate(`Boolean(${expression})`))return;await sleep(50);}throw Error('UI condition not reached: '+expression);}
async function click(selector){await evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`);}
async function textButton(text,within='document'){await evaluate(`Array.from(${within}.querySelectorAll('button')).find(b=>b.textContent===${JSON.stringify(text)}).click()`);}
async function fill(selector,value){await evaluate(`(()=>{const e=document.querySelector(${JSON.stringify(selector)});Object.getOwnPropertyDescriptor(e.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:HTMLInputElement.prototype,'value').set.call(e,${JSON.stringify(value)});e.dispatchEvent(new Event('input',{bubbles:true}));})()`);}
async function reload(width){await call('Emulation.setDeviceMetricsOverride',{width,height:900,deviceScaleFactor:1,mobile:false});await call('Page.navigate',{url:`http://127.0.0.1:${server.address().port}/?t=${Date.now()}`});await until('document.querySelector(".paper-panel table")');}
try{
 for(let n=0;n<100&&!existsSync(join(profile,'DevToolsActivePort'));n++)await sleep(100);
 const [port,path]=readFileSync(join(profile,'DevToolsActivePort'),'utf8').trim().split('\n');ws=new WebSocket('ws://127.0.0.1:'+port+path);await new Promise(r=>ws.addEventListener('open',r,{once:true}));
 ws.addEventListener('message',event=>{const r=JSON.parse(String(event.data));if(r.id){const p=pending.get(r.id);if(p){pending.delete(r.id);r.error?p.reject(r.error):p.resolve(r.result);}}else if(r.method==='Runtime.exceptionThrown')errors.push(r.params.exceptionDetails);});
 const target=await call('Target.createTarget',{url:'about:blank'},null);sid=(await call('Target.attachToTarget',{targetId:target.targetId,flatten:true},null)).sessionId;await call('Page.enable');await call('Runtime.enable');
 for(const width of [1440,1024,390,320]){
  reset();await reload(width);
  assert.equal(await evaluate('document.querySelectorAll(".paper-panel tbody tr").length'),13);
  if(await evaluate('document.documentElement.scrollWidth>innerWidth+1')) console.log(await evaluate('JSON.stringify({width:innerWidth,scroll:document.documentElement.scrollWidth,elements:Array.from(document.querySelectorAll("body *")).map(e=>({tag:e.tagName,cls:e.className,right:e.getBoundingClientRect().right,width:e.getBoundingClientRect().width})).filter(e=>e.right>innerWidth+1).slice(0,12)})'));assert.ok(!await evaluate('document.documentElement.scrollWidth>innerWidth+1'));
  assert.ok(await evaluate('document.querySelector(".paper-table").scrollWidth>document.querySelector(".paper-table").clientWidth')||width>700);
  await click('#new');await until('document.querySelector(".creation-dialog[open]")');
  assert.equal(await evaluate('document.querySelectorAll(".creation-modes button").length'),2);
  await click('.creation-modes button:last-child');await fill('.creation-dialog input[maxlength="120"]','论文驱动合成项目');
  await fill('[aria-label="论文 DOI 或链接"]','10.1234/synthetic-paper');await fill('.creation-dialog textarea[maxlength="2000"]','新对象');
  await evaluate('document.querySelector(".creation-dialog form").requestSubmit()');await until('!document.querySelector(".creation-dialog[open]")');
  assert.equal(created.size,1);const request=writes.find(w=>w.path==='/api/v2/formal-studies').body;
  assert.equal(request.origin.target,'新对象');assert.equal(request.origin.reference.kind,'link');
  await fill('.paper-decision textarea','补充患者分组和外部验证条件');await textButton('提出修改');await until('document.querySelector(".paper-panel").textContent.includes("待修订方案")');
  assert.equal(view.decisions[0].feedback,'补充患者分组和外部验证条件');
  await textButton('在对话中修订方案');assert.ok(await evaluate('document.querySelector("#draft").value.includes("已保存")'));
  const shot=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});writeFileSync(join(out,'paper-'+width+'.png'),Buffer.from(shot.data,'base64'));
  results.push({width,source_and_adaptation:true,thirteen_aspects:true,creation_mode:true,feedback:true,draft_only_handoff:true,no_page_overflow:true});
 }
 reset();await reload(1440);unknownCreate=true;await click('#new');await fill('.creation-dialog input[maxlength="120"]','重试创建');await fill('.creation-dialog textarea','研究问题');await evaluate('document.querySelector(".creation-dialog form").requestSubmit()');await until('document.querySelector(".creation-error")');assert.equal(await evaluate('document.querySelector(".creation-dialog input").disabled'),true);await evaluate('document.querySelector(".creation-dialog form").requestSubmit()');await until('!document.querySelector(".creation-dialog[open]")');assert.equal(created.size,1);assert.equal(writes[0].body.request_key,writes[1].body.request_key);
 await textButton('采用方案');await until('document.querySelector(".paper-panel").textContent.includes("已采用方案")');assert.equal(view.decisions[0].action,'adopt');assert.equal(writes.filter(w=>w.path.includes('/decision')).length,1);
 reset();await reload(1440);view.packages[0].id='paperpkg_newer';await textButton('采用方案');await until('document.querySelector(".paper-panel [role=alert]")');assert.ok(await evaluate('document.querySelector(".paper-panel [role=alert]").textContent.includes("更新")'));assert.equal(view.phase,'awaiting_adoption');
 reset();await reload(390);await evaluate('Object.defineProperty(window.crypto,"subtle",{value:undefined,configurable:true})');await click('#new');await click('.creation-modes button:last-child');await fill('.creation-dialog input[maxlength="120"]','PDF 合成项目');await fill('.creation-dialog textarea[maxlength="2000"]','PDF 新对象');await evaluate('document.querySelectorAll(".creation-source input[type=radio]")[1].click()');
 const pdf='%PDF-1.7\nSynthetic PDF browser upload fixture';
 await evaluate(`(()=>{const dt=new DataTransfer();dt.items.add(new File([${JSON.stringify(pdf)}],"fixture.pdf",{type:"application/pdf"}));const e=document.querySelector(".creation-dialog input[type=file]");e.files=dt.files;e.dispatchEvent(new Event("change",{bubbles:true}));})()`);
 await evaluate('document.querySelector(".creation-dialog form").requestSubmit()');await until('!document.querySelector(".creation-dialog[open]")');
 assert.equal(writes[0].body.origin.reference.sha256,createHash('sha256').update(pdf).digest('hex'));assert.equal(writes.filter(w=>w.path.endsWith('/pdf')).length,1);assert.equal(created.size,1);
 assert.ok(writes.every(w=>!w.path.includes('/turns')&&!w.path.includes('/training')));assert.deepEqual(errors,[]);
 writeFileSync(join(out,'results.json'),JSON.stringify({scope:'synthetic component browser integration',results,idempotent_creation_retry:true,stale_adoption_blocked:true,pdf_on_http_without_subtle_crypto:true,no_model_or_training:true,errors},null,2));console.log(JSON.stringify({out,results,idempotent_creation_retry:true,stale_adoption_blocked:true,pdf_on_http_without_subtle_crypto:true}));
}finally{for(const p of pending.values())p.reject(new Error('browser closing'));pending.clear();ws?.close();chrome.kill('SIGTERM');server.closeAllConnections();await new Promise(r=>server.close(r));}
