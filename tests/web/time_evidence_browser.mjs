// Isolated App interaction checks. All API responses are synthetic; never call a research service.
import {spawn,execFileSync} from 'node:child_process';
import {createServer} from 'node:http';
import {mkdtempSync,readFileSync,writeFileSync,existsSync,mkdirSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {tmpdir} from 'node:os';
import assert from 'node:assert/strict';

const root=resolve('.'),out=process.argv[2]||'/tmp/pathoreason-time-evidence-browser';mkdirSync(out,{recursive:true});
execFileSync(join(root,'apps/web/node_modules/.bin/esbuild'),['--bundle','--jsx=automatic','--loader=tsx','--outfile='+join(out,'preview.js')],{cwd:join(root,'apps/web'),input:`import {createRoot} from '${root}/apps/web/node_modules/react-dom/client';import {App} from '${root}/apps/web/src/App';import '${root}/apps/web/src/tokens.css';import '${root}/apps/web/src/style.css';import '${root}/apps/web/src/status.css';createRoot(document.getElementById('root')).render(<App/>);`,stdio:['pipe','pipe','pipe']});
const projectTime='2026-11-27T16:00:00.123Z',conversationTime='2026-11-28T00:01:02.345Z';
let projects=[],sessions=[],writes=[];
const project=(id,title,created_at)=>({id,title,created_at,objective:'合成时间证据检查',revision:1,status:'active',resources:[],open_conversations:1,archived_conversations:0});
const session=(id,project_id,title,created_at)=>({id,project_id,title,created_at,status:'open',active_runtime_binding_id:'synthetic'});
const turn=(id,created_at,finished_at,status='completed',origin='user')=>({turn:{id,project_id:'p0',conversation_id:'c0',created_at,finished_at,status,model:{model:'deepseek-v4-pro'}},user_text:origin==='goal'?'':'这轮需要可复盘的时间证据',text:'已保留原始记录与实际执行边界。',origin,tools:[],usage:{}});
const turns=[turn('t1','2026-11-28T00:02:03.456Z','2026-11-28T00:03:04.999Z'),turn('t2','2026-11-28T00:04:05Z',null,'running','goal'),turn('t3','missing',null,'failed')];
function reset(){projects=[project('p0','时间证据合成项目',projectTime)];sessions=[session('c0','p0','复盘合成会话',conversationTime)];writes=[];}
reset();
const server=createServer((req,res)=>{let raw='';req.on('data',c=>raw+=c);req.on('end',()=>{
 const path=new URL(req.url,'http://localhost').pathname;
 const json=(value,status=200)=>{res.writeHead(status,{'Content-Type':'application/json'});res.end(JSON.stringify(value));};
 if(!path.startsWith('/api/')){if(path==='/preview.js'||path==='/preview.css'){res.setHeader('Content-Type',path.endsWith('js')?'text/javascript':'text/css');res.end(readFileSync(join(out,path.slice(1))));}else{res.setHeader('Content-Type','text/html');res.end('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/preview.css"><div id="root"></div><script src="/preview.js"></script>');}return;}
 const body=raw?JSON.parse(raw):null;if(req.method!=='GET')writes.push({method:req.method,path,body});
 if(req.method==='POST'&&path==='/api/v2/formal-studies'){const p=project('newp',body.title,'2026-12-31T16:00:00Z');projects.push(p);sessions.push(session('newc',p.id,'正式研究对话','2026-12-31T16:00:05Z'));json({project_id:p.id,budget:body.budget,revision:'synthetic'},201);return;}
 const list=/^\/api\/v1\/research-projects\/([^/]+)\/conversations$/.exec(path);
 if(list){if(req.method==='GET'){json(sessions.filter(s=>s.project_id===list[1]));return;}const c=session('newc',list[1],body.title,'2026-12-31T16:00:05Z');sessions.push(c);json(c,201);return;}
 const c=/^\/api\/v1\/conversations\/([^/]+)$/.exec(path);if(c){json({conversation:sessions.find(s=>s.id===c[1]),turns:c[1]==='c0'?turns:[],context:null});return;}
 if(path.endsWith('/events')){res.writeHead(204);res.end();return;}
 if(path==='/api/v1/research-projects'){json(projects);return;}
 if(path==='/api/v1/settings/status'){json({environment:'bxn-server',runtime:'opencode',model:'deepseek-v4-pro',readiness:'ready_for_inference_check',connected:true,business_enabled:false,provider_management:false});return;}
 if(path.endsWith('/study')){json(null);return;}
 if(path.endsWith('/workbench')){json({facts:[],stages:[]});return;}
 if(path.endsWith('/lifecycle')){json({state:'active',revision:1,conversation_ids:['c0']});return;}
 json([]);
 });});
await new Promise(r=>server.listen(0,'127.0.0.1',r));
const profile=mkdtempSync(join(tmpdir(),'pathoreason-time-evidence-'));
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
 await call('Page.addScriptToEvaluateOnNewDocument',{source:'localStorage.clear()'});
 for(const [width,height,timezone] of [[1440,900,'America/Los_Angeles'],[1024,700,'UTC'],[390,844,'Asia/Tokyo'],[320,640,'America/New_York']]){
  reset();await call('Emulation.setTimezoneOverride',{timezoneId:timezone});await reload(width,height);await until('document.querySelectorAll(".turn").length===3');
  assert.equal(await evaluate('document.querySelector("#t1 .user-message time").textContent'),'2026-11-28 08:02:03');
  assert.equal(await evaluate('document.querySelector("#t1 .user-message time").dateTime'),'2026-11-28T00:02:03.456Z');
  assert.equal(await evaluate('document.querySelector("#t1 .agent-meta time").textContent'),'2026-11-28 08:03:04');
  assert.equal(await evaluate('document.querySelector("#t2 .automatic-turn time").textContent'),'2026-11-28 08:04:05');
  assert.equal(await evaluate('document.querySelector("#t2 .agent-meta .time-evidence")'),null);
  assert.equal(await evaluate('document.querySelectorAll("#t3 time").length'),0);assert.ok(await evaluate('document.querySelector("#t3").textContent.includes("提交时间未记录")&&document.querySelector("#t3").textContent.includes("结束时间未记录")'));
  assert.ok(await evaluate('document.querySelector("#t1 .user-message").textContent.includes("北京时间")'));
  if(width<=760){await click('[aria-label="向左折叠项目空间"]');await sleep(350);await click('.history-menu-button');}else await evaluate('document.querySelector(".history-mark").focus()');await until('document.querySelector(".history-preview")');
  assert.equal(await evaluate('document.querySelector(".history-entry time").textContent'),'2026-11-28 08:02:03');assert.ok(await evaluate('document.querySelector(".history-entry").textContent.includes("北京时间")'));
  await click('.history-entry');await until('!document.querySelector(".history-preview")');
  assert.ok(await evaluate('document.documentElement.scrollWidth<=innerWidth'),`overflow at ${width}`);await shot('conversation-'+width);
  await openDrawer();await click('.current-project .project-manage');await until('document.querySelector(".project-dialog time")');assert.equal(await evaluate('document.querySelector(".project-dialog time").textContent'),'2026-11-28 00:00:00');await shot('project-created-'+width);await click('.project-dialog [aria-label="关闭"]');
  await click('.session-manage');await until('document.querySelector(".conversation-dialog time")');assert.equal(await evaluate('document.querySelector(".conversation-dialog time").textContent'),'2026-11-28 08:01:02');await click('.conversation-dialog [aria-label="关闭"]');
  await openNewProject();await submit();await until('!document.querySelector(".creation-dialog")&&document.querySelector(".project-row.selected").textContent.includes("新建的合成研究")');await until('document.activeElement===document.querySelector(".composer textarea")');
  await openDrawer();await click('.current-project .project-manage');await until('document.querySelector(".project-dialog time")');assert.equal(await evaluate('document.querySelector(".project-dialog time").textContent'),'2027-01-01 00:00:00');await click('.project-dialog [aria-label="关闭"]');await click('.session-manage');await until('document.querySelector(".conversation-dialog time")');assert.equal(await evaluate('document.querySelector(".conversation-dialog time").textContent'),'2027-01-01 00:00:05');await click('.conversation-dialog [aria-label="关闭"]');
  assert.ok(writes.every(w=>w.method==='POST'&&w.path==='/api/v2/formal-studies'));
  results.push({width,height,viewer_timezone:timezone,beijing_instants:true,raw_instants_preserved:true,project_creation:true,conversation_creation:true,new_records:true,automatic_turn:true,missing_evidence_unknown:true,history:true,overflow:false});
 }
 assert.deepEqual(errors,[]);writeFileSync(join(out,'results.json'),JSON.stringify({scope:'synthetic App time evidence; no research API/model/training calls',results,errors},null,2));console.log(JSON.stringify({out,results}));
}catch(e){writeFileSync(join(out,'failure.json'),JSON.stringify({error:String(e),writes,errors},null,2));await shot('failure').catch(()=>{});throw e;}finally{ws?.close();chrome.kill('SIGTERM');server.closeAllConnections();server.close();}
