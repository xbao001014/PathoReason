// Isolated App interaction checks. All API responses are synthetic; never call a research service.
import {spawn,execFileSync} from 'node:child_process';
import {createServer} from 'node:http';
import {mkdtempSync,readFileSync,writeFileSync,existsSync,mkdirSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {tmpdir} from 'node:os';
import assert from 'node:assert/strict';

const root=resolve('.'),out=process.argv[2]||'/tmp/pathoreason-read-cache-browser';mkdirSync(out,{recursive:true});
execFileSync(join(root,'apps/web/node_modules/.bin/esbuild'),['--bundle','--jsx=automatic','--loader=tsx','--outfile='+join(out,'preview.js')],{cwd:join(root,'apps/web'),input:`import {createRoot} from '${root}/apps/web/node_modules/react-dom/client';import {App} from '${root}/apps/web/src/App';import '${root}/apps/web/src/tokens.css';import '${root}/apps/web/src/style.css';import '${root}/apps/web/src/status.css';createRoot(document.getElementById('root')).render(<App/>);`,stdio:['pipe','pipe','pipe']});
let requests=[],version=0,delayA=40,deleted=false,failA=false,activeModelReads=0,maxModelReads=0;
const project=id=>({id,title:'合成项目 '+id,created_at:'2026-11-28T00:00:00Z',objective:'只读缓存行为',revision:1,status:'active',resources:[],open_conversations:1,archived_conversations:0});
const session=id=>({id,project_id:id==='a'?'pa':'pb',title:'合成会话 '+id,created_at:'2026-11-28T00:00:00Z',status:'open',active_runtime_binding_id:'synthetic'});
const conversation=id=>({conversation:session(id),context:null,turns:[{turn:{id:'turn-'+id,project_id:id==='a'?'pa':'pb',conversation_id:id,created_at:'2026-11-28T01:00:00Z',finished_at:'2026-11-28T01:01:00Z',status:'completed',model:{model:'deepseek-v4-pro'}},text:id==='a'?'A 内容版本 '+version:'B 独立内容',user_text:'合成缓存核验',origin:'user',tools:[],usage:{}}]});
const server=createServer((req,res)=>{let body='';req.on('data',c=>body+=c);req.on('end',()=>{
 const path=new URL(req.url,'http://localhost').pathname;
 if(!path.startsWith('/api/')){if(path==='/preview.js'||path==='/preview.css'){res.setHeader('Content-Type',path.endsWith('js')?'text/javascript':'text/css');res.end(readFileSync(join(out,path.slice(1))));}else{res.setHeader('Content-Type','text/html');res.end('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/preview.css"><div id="root"></div><script src="/preview.js"></script>');}return;}
 const entry={path,method:req.method,aborted:false};requests.push(entry);res.on('close',()=>{if(!res.writableEnded)entry.aborted=true;});
 const json=(v,delay=0,status=200)=>{const value=JSON.stringify(v);setTimeout(()=>{if(res.destroyed)return;res.writeHead(status,{'Content-Type':'application/json'});res.end(value);},delay);};
 if(req.method!=='GET'){json({detail:'unexpected_write'},0,500);return;}
 if(path==='/api/v1/research-projects'){json([project('pa'),project('pb')],150);return;}
 if(path==='/api/v1/settings/status'){json({environment:'bxn-server',runtime:'opencode',model:'deepseek-v4-pro',readiness:'ready_for_inference_check',connected:true,business_enabled:false,provider_management:true});return;}
 if(path==='/api/v1/settings/model'){activeModelReads++;maxModelReads=Math.max(maxModelReads,activeModelReads);res.on('finish',()=>activeModelReads--);json({revision:1,provider_revision:1,provider_id:'deepseek-direct',model:'deepseek-v4-pro',reasoning_effort:'high',output_limit_tokens:32768,reasoning_options:[],output_options:[]},600);return;}
 if(path==='/api/v1/conversations/a'){json(deleted?{detail:'conversation_deleted'}:failA?{detail:'模拟读取失败'}:conversation('a'),delayA,deleted?410:failA?503:200);return;}
 if(path==='/api/v1/conversations/b'){json(conversation('b'),40);return;}
 if(path.endsWith('/conversations')){json(path.includes('/pa/')?(deleted?[]:[session('a')]):[session('b')],30);return;}
 if(path.endsWith('/artifacts')){json([],120);return;}
 if(path.endsWith('/study')){json(null);return;}
 if(path.endsWith('/workbench')){json({facts:[],stages:[]});return;}
 if(path.endsWith('/lifecycle')){json({state:'active',revision:1});return;}
 json([]);
 });});
await new Promise(r=>server.listen(0,'127.0.0.1',r));
const profile=mkdtempSync(join(tmpdir(),'pathoreason-read-cache-'));
const chrome=spawn(process.env.CHROMIUM_PATH||'/home/bbbxn/.local/bin/chromium',['--headless','--no-sandbox','--disable-gpu','--remote-debugging-port=0','--user-data-dir='+profile,'about:blank'],{stdio:'ignore'});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));let ws,sid,id=0;const pending=new Map(),errors=[],results=[];
function call(method,params={},session=sid){return new Promise((resolve,reject)=>{const n=++id,timer=setTimeout(()=>{pending.delete(n);reject(new Error('CDP timeout '+method));},15000);pending.set(n,{resolve:v=>{clearTimeout(timer);resolve(v);},reject:e=>{clearTimeout(timer);reject(e);}});ws.send(JSON.stringify({id:n,method,params,...(session?{sessionId:session}:{})}));});}
async function evaluate(expression){const r=await call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});if(r.exceptionDetails)throw Error(JSON.stringify(r.exceptionDetails));return r.result.value;}
async function until(expression){for(let n=0;n<120;n++){if(await evaluate(`Boolean(${expression})`))return;await sleep(50);}throw Error('UI condition not reached: '+expression);}
async function click(selector){await evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`);}
async function fill(selector,value){await evaluate(`(()=>{const e=document.querySelector(${JSON.stringify(selector)});Object.getOwnPropertyDescriptor(e.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:HTMLInputElement.prototype,'value').set.call(e,${JSON.stringify(value)});e.dispatchEvent(new Event('input',{bubbles:true}));})()`);}
async function button(text){await evaluate(`Array.from(document.querySelectorAll('dialog[open] button')).find(b=>b.textContent===${JSON.stringify(text)}).click()`);}
async function openDrawer(){if(await evaluate('innerWidth<=760 && !document.querySelector(".project-space-shell.is-open")')){await click('[aria-label="展开项目空间"]');await sleep(320);}}
async function openNewSession(){await openDrawer();await click('.new-conversation');await until('document.querySelector(".creation-dialog[open] input")');}
async function submit(){await evaluate('document.querySelector(".creation-dialog form").requestSubmit()');}
async function openNewProject(){await openDrawer();await click('[aria-label="新建项目"]');await until('document.querySelector(".creation-dialog[open] textarea")');await fill('.creation-dialog input[maxlength="120"]','新建的合成研究');await fill('.creation-dialog textarea','保存项目目的并建立初始会话');await until('!document.querySelector(".creation-dialog .primary-button").disabled');}
async function reload(width,height=900){await call('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false});await call('Page.navigate',{url:`http://127.0.0.1:${server.address().port}/?t=${Date.now()}`});await until('document.querySelector(".composer textarea")&&!document.querySelector(".composer textarea").disabled');await openDrawer();}
async function shot(name){const r=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});writeFileSync(join(out,name+'.png'),Buffer.from(r.data,'base64'));}
try{
 for(let n=0;n<100&&!existsSync(join(profile,'DevToolsActivePort'));n++)await sleep(100);
 const [port,path]=readFileSync(join(profile,'DevToolsActivePort'),'utf8').trim().split('\n');ws=new WebSocket('ws://127.0.0.1:'+port+path);await new Promise(r=>ws.addEventListener('open',r,{once:true}));
 ws.addEventListener('message',event=>{const r=JSON.parse(String(event.data));if(r.id){const p=pending.get(r.id);if(p){pending.delete(r.id);r.error?p.reject(r.error):p.resolve(r.result);}}else if(r.method==='Runtime.exceptionThrown')errors.push(r.params.exceptionDetails);});
 const target=await call('Target.createTarget',{url:'about:blank'},null);sid=(await call('Target.attachToTarget',{targetId:target.targetId,flatten:true},null)).sessionId;await call('Page.enable');await call('Runtime.enable');
 await call('Page.addScriptToEvaluateOnNewDocument',{source:`localStorage.setItem('pathoreason:project','pa');localStorage.setItem('pathoreason:conversation:pa','a');localStorage.setItem('pathoreason:conversation:pb','b');const originalInterval=window.setInterval;window.setInterval=(fn,ms,...args)=>originalInterval(fn,ms===15000?150:ms,...args);window.__sources=[];window.EventSource=class {static OPEN=1;readyState=0;constructor(url){this.url=url;window.__sources.push(this);setTimeout(()=>this.open(),15);}open(){if(this.readyState===2)return;this.readyState=1;this.onopen?.();}close(){this.readyState=2;}emit(value){this.onmessage?.({data:JSON.stringify(value)});}};`});
 await reload(1440);await until('document.querySelector(".markdown")?.textContent.includes("A 内容版本 0")');
 await sleep(300);assert.equal(requests.filter(r=>r.path.endsWith('/workbench')).length,0);
 assert.ok(await evaluate('window.__sources.every(s=>s.url.endsWith("/events?live=true"))'));
 // Reconnect catch-up reads persistent state even if an update happened before the live cursor.
 const beforeReconnect=requests.filter(r=>r.path.endsWith('/artifacts')).length;
 version=1;await evaluate('window.__sources.at(-1).open()');await until('document.querySelector(".markdown").textContent.includes("A 内容版本 1")');await sleep(300);
 assert.ok(requests.filter(r=>r.path.endsWith('/artifacts')).length>beforeReconnect,'reconnection must also catch up artifact changes missed offline');
 await click('[aria-label="展开项目会话：合成项目 pb"]');await until('document.querySelector(".markdown")?.textContent.includes("B 独立内容")');await until('!document.querySelector(".composer textarea").disabled');
 // Cached content is immediate; actions wait for a fresh response.
 version=2;delayA=900;const start=Date.now();await click('[aria-label="展开项目会话：合成项目 pa"]');await until('document.querySelector(".markdown")?.textContent.includes("A 内容版本 1")');const cachedMs=Date.now()-start;
 assert.ok(cachedMs<500,`cached display took ${cachedMs} ms`);assert.ok(await evaluate('document.querySelector(".composer textarea").disabled'));assert.ok(await evaluate('document.querySelector(".conversation-lifecycle-note").textContent.includes("正在更新")'));
 await until('document.querySelector(".markdown")?.textContent.includes("A 内容版本 2")&&!document.querySelector(".composer textarea").disabled');const freshMs=Date.now()-start;assert.ok(freshMs>=850);
 // Completed-event bursts coalesce artifact reads, and chat never starts the legacy workbench read.
 delayA=40;await sleep(1200);const count=requests.filter(r=>r.path.endsWith('/artifacts')).length;
 await evaluate('(()=>{const source=window.__sources.at(-1);for(let i=0;i<100;i++)source.emit({payload:{turn_status:"completed"}});})()');await sleep(600);
 assert.ok(requests.filter(r=>r.path.endsWith('/artifacts')).length-count<=2);assert.equal(requests.filter(r=>r.path.endsWith('/workbench')).length,0);
 // A failed validation preserves readable content without permitting actions; reconnect recovers.
 await click('[aria-label="展开项目会话：合成项目 pb"]');await until('document.querySelector(".markdown")?.textContent.includes("B 独立内容")');
 failA=true;await click('[aria-label="展开项目会话：合成项目 pa"]');await until('document.querySelector(".conversation-lifecycle-note")?.textContent.includes("更新失败")');
 assert.ok(await evaluate('document.querySelector(".markdown").textContent.includes("A 内容版本 2")&&document.querySelector(".composer textarea").disabled'));
 failA=false;await evaluate('window.__sources.at(-1).open()');await until('!document.querySelector(".composer textarea").disabled');
 // A slow old request is cancelled and cannot replace the newly selected project.
 await click('[aria-label="展开项目会话：合成项目 pb"]');await until('document.querySelector(".markdown")?.textContent.includes("B 独立内容")');delayA=1200;
 await click('[aria-label="展开项目会话：合成项目 pa"]');await sleep(120);await click('[aria-label="展开项目会话：合成项目 pb"]');await until('document.querySelector(".markdown")?.textContent.includes("B 独立内容")');await sleep(1300);
 assert.ok(await evaluate('document.querySelector(".markdown").textContent.includes("B 独立内容")'));assert.ok(requests.some(r=>r.path==='/api/v1/conversations/a'&&r.aborted));
 // Cross-tab deletion clears cached records while a stale read is in flight.
 await click('[aria-label="展开项目会话：合成项目 pa"]');await until('document.querySelector(".markdown")?.textContent.includes("A 内容版本 2")');deleted=true;
 await evaluate('window.dispatchEvent(new StorageEvent("storage",{key:"pathoreason:lifecycle-change",newValue:JSON.stringify({id:"a",state:"deleted"})}))');await sleep(1500);
 assert.ok(!await evaluate('document.querySelector(".markdown")?.textContent.includes("A 内容版本")'));
 assert.ok(requests.every(r=>r.method==='GET'));assert.equal(maxModelReads,1,'slow model-setting polls must never overlap');assert.deepEqual(errors,[]);
 results.push({cached_display_ms:cachedMs,fresh_validation_ms:freshMs,reconnect_catchup:true,failed_validation_read_only:true,max_model_reads:maxModelReads,cached_actions_disabled:true,burst_reads_coalesced:true,old_read_cancelled:true,project_identity_preserved:true,cross_tab_deletion:true,no_workbench_on_chat:true});
 writeFileSync(join(out,'results.json'),JSON.stringify({scope:'synthetic App, no model/training or live write',results,errors,requests},null,2));console.log(JSON.stringify({out,results}));
}catch(e){writeFileSync(join(out,'failure.json'),JSON.stringify({error:String(e),requests,errors},null,2));await shot('failure').catch(()=>{});throw e;}finally{ws?.close();chrome.kill('SIGTERM');server.closeAllConnections();server.close();}
