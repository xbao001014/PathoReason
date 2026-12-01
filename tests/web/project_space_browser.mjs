// Isolated App interaction checks. All API responses are synthetic; never call a research service.
import {spawn,execFileSync} from 'node:child_process';
import {createServer} from 'node:http';
import {mkdtempSync,readFileSync,writeFileSync,existsSync,mkdirSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {tmpdir} from 'node:os';
import assert from 'node:assert/strict';

const root=resolve('.'),out=process.argv[2]||'/tmp/pathoreason-project-space-browser';mkdirSync(out,{recursive:true});
execFileSync(join(root,'apps/web/node_modules/.bin/esbuild'),['--bundle','--jsx=automatic','--loader=tsx','--outfile='+join(out,'preview.js')],{cwd:join(root,'apps/web'),input:`import {createRoot} from '${root}/apps/web/node_modules/react-dom/client';import {App} from '${root}/apps/web/src/App';import '${root}/apps/web/src/tokens.css';import '${root}/apps/web/src/style.css';import '${root}/apps/web/src/status.css';createRoot(document.getElementById('root')).render(<App/>);`,stdio:['pipe','pipe','pipe']});
let projects=[],sessions=[],writes=[],reads=[],mode={},serial=0;const names=new Map(),formalKeys=new Map();
const project=(id,title,status='active')=>({id,title,status,objective:'合成界面验收目标',revision:1,created_at:'2026-11-28T01:00:00Z',resources:[],open_conversations:id==='p0'?60:1,archived_conversations:id==='p0'?1:0});
function session(pid,title,status='open'){return {id:'c'+(++serial),project_id:pid,title,status,active_runtime_binding_id:'synthetic',created_at:'2026-11-28T01:00:00Z'};}
function reset(){serial=0;projects=Array.from({length:12},(_,i)=>project('p'+i,i===0?'肠癌 MAX_MIL 淋巴结转移预测研究与长项目名称显示检查':'合成研究项目 '+i));projects.push(project('archived','已归档研究项目','archived'));sessions=Array.from({length:60},(_,i)=>session('p0',i===5?'数据准备与队列核对':'研究会话 '+i));sessions.push(session('p0','既往归档讨论','archived'),session('p1','其他项目独有会话标题'),session('archived','归档研究讨论'));writes=[];reads=[];mode={};names.clear();formalKeys.clear();}
reset();
const server=createServer((req,res)=>{let raw='';req.on('data',c=>raw+=c);req.on('end',()=>{
 const url=new URL(req.url,'http://localhost'),path=url.pathname;
 const json=(value,status=200)=>{res.writeHead(status,{'Content-Type':'application/json'});res.end(JSON.stringify(value));};
 if(!path.startsWith('/api/')){if(path==='/preview.js'||path==='/preview.css'){res.setHeader('Content-Type',path.endsWith('js')?'text/javascript':'text/css');res.end(readFileSync(join(out,path.slice(1))));}else{res.setHeader('Content-Type','text/html');res.end('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/preview.css"><div id="root"></div><script src="/preview.js"></script>');}return;}
 const body=raw?JSON.parse(raw):null;if(req.method==='GET')reads.push(path);else writes.push({method:req.method,path,body});
 if(req.method==='POST'&&path==='/api/v1/research-projects'){
  if(mode.projectReject){mode.projectReject=false;json({detail:'synthetic_invalid'},422);return;}
  const p=project('newp'+(++serial),body.title);p.objective=body.objective;projects.push(p);
  if(mode.projectUnknown){mode.projectUnknown=false;res.writeHead(200,{'Content-Type':'application/json'});res.end('{');return;}json(p,201);return;
 }
 if(req.method==='POST'&&path==='/api/v2/formal-studies'){
  if(mode.formalReject){mode.formalReject=false;json({detail:'synthetic_invalid'},422);return;}
  let p=formalKeys.get(body.request_key);if(!p){p=project('formal'+(++serial),body.title);projects.push(p);sessions.push(session(p.id,'正式研究对话'));formalKeys.set(body.request_key,p);}
  if(mode.formalUnknown){const response=mode.formalUnknown;mode.formalUnknown=false;if(response==='missing_id'){json({});return;}res.writeHead(200,{'Content-Type':'application/json'});res.end('{');return;}json({project_id:p.id,budget:body.budget,revision:'synthetic'});return;
 }
 const list=/^\/api\/v1\/research-projects\/([^/]+)\/conversations$/.exec(path);
 if(list){if(req.method==='GET'){if(mode.sessionsReadFail){json({detail:'会话读取失败（合成）'},503);return;}json(sessions.filter(s=>s.project_id===list[1]));return;}
  if(mode.sessionReject){mode.sessionReject=false;json({detail:'synthetic_denied'},403);return;}
  const c=session(list[1],body.title);sessions.unshift(c);if(mode.sessionUnknown){mode.sessionUnknown=false;res.writeHead(200,{'Content-Type':'application/json'});res.end('{');return;}json(c,201);return;
 }
 const title=/^\/api\/v1\/conversations\/([^/]+)\/title$/.exec(path);
 if(title){const c=sessions.find(s=>s.id===title[1]);if(req.method==='PUT'){c.title=body.title;names.set(c.id,{title:body.title,revision:1,source:'manual'});if(mode.nameUnknown){mode.nameUnknown=false;res.writeHead(200,{'Content-Type':'application/json'});res.end('{');return;}}json({conversation_id:c.id,...(names.get(c.id)||{title:c.title,revision:0,source:'original'})});return;}
 const c=/^\/api\/v1\/conversations\/([^/]+)$/.exec(path);if(c){json({conversation:sessions.find(s=>s.id===c[1]),turns:[],context:null});return;}
 if(path.endsWith('/events')){res.writeHead(204);res.end();return;}
 if(path==='/api/v1/research-projects'){if(mode.projectsReadFail){json({detail:'项目读取失败（合成）'},503);return;}json(projects);return;}
 if(path==='/api/v1/settings/status'){json({environment:mode.local?'local':'bxn-server',runtime:'opencode',model:'deepseek-v4-pro',readiness:'ready_for_inference_check',connected:true,business_enabled:false,provider_management:false});return;}
 if(path.endsWith('/study')){json(null);return;}
 if(path.endsWith('/workbench')){json({facts:[],stages:[]});return;}
 if(path.endsWith('/lifecycle')){json({conversation_id:path.split('/')[4],state:'open',revision:1,conversation_ids:[]});return;}
 json([]);
 });});
await new Promise(r=>server.listen(0,'127.0.0.1',r));
const profile=mkdtempSync(join(tmpdir(),'pathoreason-project-space-'));
const chrome=spawn(process.env.CHROMIUM_PATH||'/home/bbbxn/.local/bin/chromium',['--headless','--no-sandbox','--disable-gpu','--remote-debugging-port=0','--user-data-dir='+profile,'about:blank'],{stdio:'ignore'});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));let ws,sid,id=0;const pending=new Map(),errors=[],results=[];
function call(method,params={},session=sid){return new Promise((resolve,reject)=>{const n=++id,timer=setTimeout(()=>{pending.delete(n);reject(new Error('CDP timeout '+method));},15000);pending.set(n,{resolve:v=>{clearTimeout(timer);resolve(v);},reject:e=>{clearTimeout(timer);reject(e);}});ws.send(JSON.stringify({id:n,method,params,...(session?{sessionId:session}:{})}));});}
async function evaluate(expression){const r=await call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});if(r.exceptionDetails)throw Error(JSON.stringify(r.exceptionDetails));return r.result.value;}
async function until(expression){for(let n=0;n<120;n++){if(await evaluate(`Boolean(${expression})`))return;await sleep(50);}throw Error('UI condition not reached: '+expression);}
async function click(selector){await evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`);}
async function fill(selector,value){await evaluate(`(()=>{const e=document.querySelector(${JSON.stringify(selector)});Object.getOwnPropertyDescriptor(e.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:HTMLInputElement.prototype,'value').set.call(e,${JSON.stringify(value)});e.dispatchEvent(new Event('input',{bubbles:true}));})()`);}
async function button(text){await evaluate(`Array.from(document.querySelectorAll('dialog[open] button')).find(b=>b.textContent===${JSON.stringify(text)}).click()`);}
const count=path=>writes.filter(w=>w.path===path).length;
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
 for(const [width,height] of [[1440,900],[1024,700],[390,844],[320,640]]){
  reset();await call('Page.navigate',{url:`http://127.0.0.1:${server.address().port}/`});await until('document.querySelector("#root")');await evaluate('localStorage.clear()');await reload(width,height);
  assert.equal(await evaluate('document.querySelector(".new-conversation").closest(".project-group").querySelector(".project-row").textContent.includes("MAX_MIL")'),true);
  assert.equal(await evaluate('document.querySelector("#conversation-tab-open").textContent'),'未归档');
  const top=await evaluate('document.querySelector(".new-project-button").getBoundingClientRect().top');
  await evaluate('document.querySelector(".project-tree").scrollTop=900');await sleep(100);
  const sticky=await evaluate('(()=>{const h=document.querySelector(".current-project .project-group-controls").getBoundingClientRect(),l=document.querySelector(".project-tree").getBoundingClientRect();return {top:h.top,list:l.top,button:document.querySelector(".new-project-button").getBoundingClientRect().top};})()');
  assert.ok(Math.abs(sticky.top-sticky.list)<2,JSON.stringify(sticky));assert.equal(sticky.button,top);
  await evaluate('document.querySelector(".project-tree").scrollTop=1e7');await sleep(60);assert.equal(await evaluate('document.querySelector(".new-project-button").getBoundingClientRect().top'),top);
  await evaluate('document.querySelector(".project-tree").scrollTop=0');
  await fill('[aria-label="搜索项目"]','不存在的项目');await until('document.body.textContent.includes("没有匹配的项目")');await click('[aria-label="清除搜索项目"]');
  await fill('[aria-label="搜索项目"]','max_mil');assert.equal(await evaluate('document.querySelectorAll(".project-group").length'),1);await click('[aria-label="清除搜索项目"]');
  await fill('[aria-label="搜索本项目会话"]','数据准备');await until('document.querySelectorAll(".session-row").length===1');assert.ok(await evaluate('document.querySelector(".session-row").textContent.includes("队列核对")'));
  await fill('[aria-label="搜索本项目会话"]','其他项目独有');await until('document.body.textContent.includes("没有匹配的会话")');assert.ok(!reads.includes('/api/v1/research-projects/p1/conversations'));await click('[aria-label="清除搜索本项目会话"]');
  await click('.current-project .project-conversations-toggle');assert.equal(await evaluate('document.querySelector(".current-project .session-list").hidden'),true);await click('.current-project .project-row');
  assert.ok(await evaluate('document.documentElement.scrollWidth<=innerWidth'),`horizontal overflow at ${width}`);
  assert.ok(await evaluate('(()=>{const p=document.querySelector(".project-sidebar").getBoundingClientRect();return Array.from(document.querySelectorAll(".project-space-tools button,.project-session-tools input")).every(e=>{const r=e.getBoundingClientRect();return r.left>=p.left&&r.right<=p.right;});})()'),`sidebar control overflow at ${width}`);
  await shot('workspace-'+width);
  const before=writes.length;await openNewSession();await fill('.creation-dialog input','模型对比讨论');await evaluate('(()=>{const f=document.querySelector(".creation-dialog form");f.requestSubmit();f.requestSubmit();})()');await until('!document.querySelector(".creation-dialog")&&document.querySelector("h1").textContent==="模型对比讨论"');await until('document.activeElement===document.querySelector(".composer textarea")');
  const changes=writes.slice(before);assert.equal(changes.filter(w=>w.method==='POST').length,1);assert.equal(changes.filter(w=>w.method==='PUT').length,1);assert.equal(names.get(sessions[0].id).source,'manual');
  await openNewProject();assert.equal(await evaluate('document.querySelector("[aria-label=项目类型]")'),null);assert.ok(!await evaluate('document.querySelector(".creation-dialog").textContent.includes("普通项目")'));const beforeProjectWrites=writes.length;await shot('create-project-'+width);await evaluate('(()=>{const f=document.querySelector(".creation-dialog form");f.requestSubmit();f.requestSubmit();})()');await until('!document.querySelector(".creation-dialog")&&document.querySelector(".project-row.selected").textContent.includes("新建的合成研究")');await until('document.activeElement===document.querySelector(".composer textarea")');
  const createdWrites=writes.slice(beforeProjectWrites);assert.equal(createdWrites.length,1);assert.equal(createdWrites[0].path,'/api/v2/formal-studies');assert.deepEqual(createdWrites[0].body.budget,{max_turns:40,max_wall_seconds:7200});
  results.push({width,height,research_project_only:true,fixed_project_action:true,sticky_project_controls:true,scoped_search:true,hierarchy:true,manual_name:true,double_submit:true,created_project_focus:true,overflow:false});
 }
 // An explicit validation rejection preserves editable fields and can be corrected.
 reset();await reload(1440);await openNewProject();mode.formalReject=true;await submit();await until('document.querySelector(".creation-error")');
 assert.ok(!await evaluate('document.querySelector(".creation-dialog input").disabled'));await fill('.creation-dialog input[maxlength="120"]','修正后的研究项目');await submit();await until('!document.querySelector(".creation-dialog")');assert.equal(count('/api/v2/formal-studies'),2);assert.equal(count('/api/v1/research-projects'),0);results.push({validation_retry:'editable fields; research endpoint only'});
 // Conversation creation stays available for existing projects; unknown outcomes are inspected.
 mode.sessionUnknown=true;await openNewSession();const beforeUnknown=writes.length;await submit();await until('document.querySelector(".creation-dialog")?.textContent.includes("查看项目会话")');await evaluate('document.querySelector(".creation-dialog form").requestSubmit()');assert.equal(writes.length,beforeUnknown+1);await button('查看项目会话');await until('!document.querySelector(".creation-dialog")');assert.equal(writes.length,beforeUnknown+1);results.push({unknown_conversation:'inspect only'});
 // A committed manual rename may lose its response; re-read it instead of creating another session.
 mode.nameUnknown=true;await openNewSession();await fill('.creation-dialog input','显式会话名称');const beforeName=writes.length;await submit();await until('document.querySelector(".creation-dialog")?.textContent.includes("保存名称并打开")');await submit();await until('!document.querySelector(".creation-dialog")');assert.equal(writes.slice(beforeName).filter(w=>w.method==='POST').length,1);assert.equal(writes.slice(beforeName).filter(w=>w.method==='PUT').length,1);results.push({unknown_rename:'read confirmation, no duplicate'});
 // Formal retries retain the exact original key and budget, using the existing idempotent endpoint.
 const formalBefore=count('/api/v2/formal-studies'),keysBefore=formalKeys.size;await openNewProject();mode.formalUnknown='missing_id';await submit();await until('document.querySelector(".creation-dialog")?.textContent.includes("核对并完成创建")');assert.equal(await evaluate('document.querySelector(".creation-budget").open'),false);await submit();await until('!document.querySelector(".creation-dialog")');const formal=writes.filter(w=>w.path==='/api/v2/formal-studies').slice(formalBefore);assert.equal(formal.length,2);assert.deepEqual(formal[0].body,formal[1].body);assert.equal(formalKeys.size,keysBefore+1);assert.equal(await evaluate('document.querySelector("[aria-label=项目类型]")'),null);assert.deepEqual(formal[0].body.budget,{max_turns:40,max_wall_seconds:7200});results.push({formal_retry:'missing project ID; same key and frozen inputs'});
 // Tabs and error recovery never erase a conversation draft.
 await until('document.activeElement===document.querySelector(".composer textarea")&&!document.querySelector(".composer textarea").disabled');await fill('.composer textarea','保留中的研究草稿');await until('document.querySelector(".composer textarea").value==="保留中的研究草稿"');await openDrawer();await evaluate('document.querySelector("#conversation-tab-open").focus()');await call('Input.dispatchKeyEvent',{type:'keyDown',key:'End',code:'End'});await call('Input.dispatchKeyEvent',{type:'keyUp',key:'End',code:'End'});await until('document.querySelector("#conversation-tab-archived").getAttribute("aria-selected")==="true"');assert.equal(await evaluate('document.querySelector(".composer textarea").value'),'保留中的研究草稿');await click('#conversation-tab-open');
 mode.projectsReadFail=true;await call('Page.navigate',{url:`http://127.0.0.1:${server.address().port}/?read-failure`});await until('document.querySelector(".read-state[role=alert]")');mode.projectsReadFail=false;await click('.read-state[role=alert] button');await until('document.querySelector(".project-row.selected")');results.push({keyboard_tabs:true,draft_preserved:true,project_read_retry:true});
 mode.sessionsReadFail=true;await click('.project-row:not(.selected)');await until('document.querySelector(".session-list .read-state[role=alert]")');mode.sessionsReadFail=false;await click('.session-list .read-state[role=alert] button');await until('document.querySelector(".session-row")');results.push({session_read_retry:true});
 await openNewSession();const blankBefore=writes.length;await submit();await until('!document.querySelector(".creation-dialog")');assert.equal(writes.slice(blankBefore).filter(w=>w.method==='PUT').length,0);assert.equal(writes.slice(blankBefore).filter(w=>w.method==='POST').length,1);results.push({blank_name:'automatic naming preserved'});
 // Local-only environments offer no unsupported creation fallback.
 mode.local=true;await reload(1440);await openDrawer();const beforeLocal=writes.length;await click('[aria-label="新建项目"]');await until('document.querySelector(".creation-dialog")?.textContent.includes("仅在服务器环境创建")');
 assert.equal(await evaluate('document.querySelector(".creation-dialog form")'),null);assert.equal(await evaluate('document.querySelector(".creation-dialog .primary-button")'),null);await button('关闭');assert.equal(writes.length,beforeLocal);results.push({local_environment:'no ordinary or unsupported research creation'});
 assert.equal(count('/api/v1/research-projects'),0);
 assert.deepEqual(errors,[]);assert.ok(writes.every(w=>!w.path.includes('/turns')&&!w.path.includes('/training')));writeFileSync(join(out,'results.json'),JSON.stringify({scope:'synthetic App UI; no production API/model/training',results,errors},null,2));console.log(JSON.stringify({out,results}));
}catch(e){writeFileSync(join(out,'failure.json'),JSON.stringify({error:String(e),writes,reads,errors},null,2));await shot('failure').catch(()=>{});throw e;}finally{ws?.close();chrome.kill('SIGTERM');server.closeAllConnections();server.close();}
