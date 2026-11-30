// Isolated App interaction checks. All API responses are synthetic; never call a research service.
import {spawn,execFileSync} from 'node:child_process';
import {createServer} from 'node:http';
import {mkdtempSync,readFileSync,writeFileSync,existsSync,mkdirSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {tmpdir} from 'node:os';
import assert from 'node:assert/strict';

const root=resolve('.'),out=process.argv[2]||'/tmp/pathoreason-map-app-browser';mkdirSync(out,{recursive:true});
execFileSync(join(root,'apps/web/node_modules/.bin/esbuild'),['--bundle','--jsx=automatic','--loader=tsx','--outfile='+join(out,'preview.js')],{cwd:join(root,'apps/web'),input:`import {createRoot} from '${root}/apps/web/node_modules/react-dom/client';import {App} from '${root}/apps/web/src/App';import '${root}/apps/web/src/tokens.css';import '${root}/apps/web/src/style.css';import '${root}/apps/web/src/status.css';createRoot(document.getElementById('root')).render(<App/>);`,stdio:['pipe','pipe','pipe']});
let requests=[],version=0,graph,changes=[],offline=false,mode='normal';const streams=new Set();
const project=id=>({id,title:'合成项目 '+id,created_at:'2026-11-28T00:00:00Z',objective:'只读缓存行为',revision:1,status:'active',resources:[],open_conversations:1,archived_conversations:0});
const session=id=>({id,project_id:id==='a'?'pa':'pb',title:'合成会话 '+id,created_at:'2026-11-28T00:00:00Z',status:'open',active_runtime_binding_id:'synthetic'});
const conversation=id=>({conversation:session(id),context:null,turns:[{turn:{id:'turn-'+id,project_id:id==='a'?'pa':'pb',conversation_id:id,created_at:'2026-11-28T01:00:00Z',finished_at:'2026-11-28T01:01:00Z',status:'completed',model:{model:'deepseek-v4-pro'}},text:id==='a'?'A 内容版本 '+version:'B 独立内容',user_text:'合成缓存核验',origin:'user',tools:[],usage:{}}]});
function node(id,type,parent_id=null,extra={}){return {id,loop_id:'loop_fixture',project_id:'prj_fixture',type,revision:1,title:{base:'用户选定 MAX 基线',hyp:'原发灶相关线索是否稀疏',plan:'固定患者划分的判别方案',exp:'完成但未提升的实验',review:'读数失效，机制不可判定'}[id]||id,public_summary:'合成界面夹具，来源与科研结论分别展示。',parent_id,parent_known:true,source_refs:[],execution_state:'completed',evidence_state:'verified',assessment:'not_assessed',assessment_by:null,limitations:[],disposition:'open',content:{},facts:{},created_by:{kind:'host_projection'},created_at:'2026-11-29T00:00:00Z',updated_at:'2026-11-29T00:00:00Z',origin:'host_projection',...extra};}
function reset(large=false){const nodes=[node('base','baseline',null,{facts:{metric:{mean:.697}}}),node('hyp','hypothesis','base'),node('plan','plan','hyp'),node('exp','experiment','plan',{facts:{metric:{mean:.65},delta:-.047,actual_seconds:4000,estimated_seconds:3500},assessment:'not_supported',limitations:['单种子结果']}),node('review','review','exp',{assessment:'indeterminate',limitations:['选择头塌缩，不能评价整个机制。'],content:{evidence_validity:'measurement_failure',next_questions:['修复读数并补随机对照']}})];
 if(large)for(let i=0;i<500;i++){nodes.push(node('hyp_'+i,'hypothesis','base',{title:'较长的候选方向 '+i+'：保留竞争解释以及未被排除的机制假设'}));nodes.push(node('plan_'+i,'plan','hyp_'+i));}
 graph={schema_version:'pathoreason.research-graph/1',loop_id:'loop_fixture',project_id:'prj_fixture',graph_revision:10,loop_state:'time_exhausted',loop_reason:'time_exhausted',strategy:'legacy',baseline_node_id:'base',current_node_id:null,best_node_id:'base',nodes,edges:nodes.filter(n=>n.parent_id).map(n=>({id:'edge_'+n.id,revision:1,loop_id:'loop_fixture',source_id:n.parent_id,source_revision:1,target_id:n.id,target_revision:1,relation:'derives',public_summary:'已记录派生',source_refs:[],origin:'host_projection'})),scientific_approval:false};changes=[];offline=false;
}
function append(){const n=node('new_plan','plan','hyp',{execution_state:'draft',title:'补齐匹配种子对照'});graph.nodes.push(n);graph.graph_revision++;changes.push({revision:graph.graph_revision,kind:'node',id:n.id,value:n});for(const stream of streams)stream.write('data: {"seq":1}\n\n');}

const stageIds=['data','baseline','innovation','analysis','manuscript'];
const artifact={id:'art_map',project_id:'pa',title:'合成数据依据',media_type:'text/markdown',size_bytes:40,sha256:'a'.repeat(64),storage_root:'pathoreason_artifacts',relative_path:'fixture.md',schema_version:'pathoreason/3'};
function index(pid){return {schema_version:'pathoreason.research-map/1',project_id:pid,execution_authority:false,notices:[],stages:stageIds.map((id,i)=>({id,title:['数据准备','基线方案确定与基线实验','创新方案确认与创新实验','结果分析与科学审核','稿件部分'][i],state:i===2?'active':'unknown',current:i===2,summary:'',conversations:pid==='pa'?[{id:'a',title:'合成会话 a',archived:false,turn_id:'turn-a'}]:[],materials:pid==='pa'?[{id:'art_map',title:'合成数据依据',basis:'已登记材料，非阶段审核'}]:[]})),loops:pid==='pa'?[{id:'loop_fixture',conversation_id:'a',title:'合成种子复验',state:'time_exhausted',reason:'time_exhausted',used_seconds:7200,remaining_seconds:0,baseline_mean:.697},{id:'loop_older',conversation_id:'a',title:'历史分支探索',state:'paused',used_seconds:3600,remaining_seconds:1800,baseline_mean:.697}]:[]};}
function selectedGraph(url){const value=structuredClone(graph);if(url.searchParams.get('loop_id')==='loop_older'){value.loop_id='loop_older';value.nodes.forEach(n=>n.loop_id='loop_older');value.nodes[0].title='旧记录基线';}value.project_id='pa';value.nodes.forEach(n=>n.project_id='pa');return value;}
const server=createServer((req,res)=>{const url=new URL(req.url,'http://localhost'),path=url.pathname;
 if(!path.startsWith('/api/')){if(path==='/preview.js'||path==='/preview.css'){res.setHeader('Content-Type',path.endsWith('js')?'text/javascript':'text/css');res.end(readFileSync(join(out,path.slice(1))));}else{res.setHeader('Content-Type','text/html');res.end('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/preview.css"><div id="root"></div><script src="/preview.js"></script>');}return;}
 requests.push({path:req.url,method:req.method});const json=(value,status=200)=>{res.writeHead(status,{'Content-Type':'application/json'});res.end(JSON.stringify(value));};
 if(req.method!=='GET'){json({detail:'unexpected_write'},500);return;}
 if(path.endsWith('/research-map')){json(offline?{}:index(path.includes('/pa/')?'pa':'pb'),offline?503:200);return;}
 if(path.endsWith('/graph')){json(selectedGraph(url));return;}
 if(path.includes('/graph/changes')){const {nodes,edges,...meta}=selectedGraph(url),after=Number(url.searchParams.get('after'));json({loop_id:meta.loop_id,after,graph_revision:meta.graph_revision,changes:[],reset_required:false,has_more:false,meta});return;}
 if(path.includes('/graph/nodes/')){const n=graph.nodes.find(n=>n.id===path.split('/').at(-1));json({node:n,versions:[n]});return;}
 if(path==='/api/v1/research-projects'){json([project('pa'),project('pb')]);return;}
 if(path==='/api/v1/settings/status'){json({environment:'bxn-server',runtime:'opencode',model:'deepseek-v4-pro',readiness:'ready_for_inference_check',connected:true,business_enabled:false,provider_management:false});return;}
 if(path==='/api/v1/conversations/a'){json(conversation('a'));return;}
 if(path==='/api/v1/conversations/b'){json(conversation('b'));return;}
 if(path.endsWith('/conversations')){json([session(path.includes('/pa/')?'a':'b')]);return;}
 if(path.endsWith('/artifacts')){json(path.includes('/pa/')?[artifact]:[]);return;}
 if(path.endsWith('/artifacts/art_map/content')){res.writeHead(200,{'Content-Type':'text/markdown'});res.end('# 合成数据依据\n仅用于界面验证。');return;}
 if(path.endsWith('/artifacts/art_map')){json({identity:{sha256:artifact.sha256},source:{artifact_id:'art_map'},provenance:{origin:{project_id:'pa',artifact_id:'art_map',environment:'local'},transfers:[]}});return;}
 if(path.endsWith('/study')||path.endsWith('/goal')||path.endsWith('/innovation-loop')){json(null);return;}
 if(path.endsWith('/workbench')){json({facts:[],stages:[]});return;}
 if(path.endsWith('/lifecycle')){json({state:'active',revision:1});return;}
 json([]);
});await new Promise(r=>server.listen(0,'127.0.0.1',r));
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
 await call('Page.addScriptToEvaluateOnNewDocument',{source:`localStorage.setItem('pathoreason:view','chat');localStorage.setItem('pathoreason:project','pa');localStorage.setItem('pathoreason:conversation:pa','a');localStorage.setItem('pathoreason:conversation:pb','b');const originalInterval=window.setInterval;window.setInterval=(fn,ms,...args)=>originalInterval(fn,ms===15000?150:ms,...args);window.__sources=[];window.EventSource=class {static OPEN=1;readyState=0;constructor(url){this.url=url;window.__sources.push(this);setTimeout(()=>this.open(),15);}open(){if(this.readyState===2)return;this.readyState=1;this.onopen?.();}close(){this.readyState=2;}emit(value){this.onmessage?.({data:JSON.stringify(value)});}};`});

 for(const width of [1920,1440,390,320]){
  reset();await reload(width);await fill('.composer textarea','保留的研究草稿');
  assert.deepEqual(await evaluate("Array.from(document.querySelectorAll('.workspace-nav button')).slice(0,3).map(b=>b.getAttribute('aria-label'))"),['执行操作台','研究脉络','研究工作台']);
  await click('[aria-label="研究工作台"]');await until('!!document.querySelector(".workbench-content")');
  const workbenchBounds=await evaluate('(()=>{const r=document.querySelector(".workbench-content").getBoundingClientRect();return {left:r.left,width:r.width};})()');
  await click('[aria-label="研究脉络"]');await until('document.querySelectorAll(".map-stage-flow>li").length===5');
  const mapBounds=await evaluate('(()=>{const r=document.querySelector(".research-map-content").getBoundingClientRect();return {left:r.left,width:r.width};})()');
  assert.ok(Math.abs(mapBounds.left-workbenchBounds.left)<=1);assert.ok(Math.abs(mapBounds.width-workbenchBounds.width)<=1);

  assert.equal(await evaluate('document.querySelectorAll("dialog[open]").length'),0);
  await click('.map-stage-flow>li:first-child button');await until('!!document.querySelector(".map-stage-detail")');
  assert.ok(await evaluate('document.querySelector(".map-stage-flow>li:first-child").textContent.includes("尚无阶段回执")'));
  await click('.map-source-columns section:nth-child(2) button');await until('document.querySelector(".artifact-preview[open]")?.textContent.includes("合成数据依据")');
  await call('Input.dispatchKeyEvent',{type:'keyDown',key:'Escape',code:'Escape',windowsVirtualKeyCode:27,nativeVirtualKeyCode:27});await call('Input.dispatchKeyEvent',{type:'keyUp',key:'Escape',code:'Escape',windowsVirtualKeyCode:27,nativeVirtualKeyCode:27});await until('!document.querySelector(".artifact-preview[open]")');
  await click('.map-source-columns section:first-child button');await until('!!document.querySelector(".composer textarea")');assert.equal(await evaluate('document.querySelector(".composer textarea").value'),'保留的研究草稿');
  await click('[aria-label="研究脉络"]');await until('!!document.querySelector(".map-stage-flow")');await shot('flow-'+width);
  await click('#research-map-tab-graph');await until('document.querySelector(".research-graph footer")?.textContent.includes("5 个节点")');
  await until('document.querySelectorAll("[data-node-id]").length===5');
  assert.equal(await evaluate('document.querySelectorAll("dialog[open]").length'),0);
  await evaluate(`Array.from(document.querySelectorAll('.research-graph-actions button')).find(b=>b.textContent==='最好可比结果').click()`);await until('!!document.querySelector(".research-graph-detail")');
  await shot('graph-'+width);
  await call('Input.dispatchKeyEvent',{type:'keyDown',key:'Escape',code:'Escape',windowsVirtualKeyCode:27,nativeVirtualKeyCode:27});await until('!document.querySelector(".research-graph-detail")');
  await click('[aria-label="自主研究记录"]');await until('!!document.querySelector("[role=listbox]")');await evaluate(`Array.from(document.querySelectorAll('[role=option]')).find(o=>o.textContent.includes('历史分支探索')).click()`);await until('document.querySelector(".research-graph").textContent.includes("旧记录基线")');
  assert.ok(requests.some(r=>r.path.includes('loop_id=loop_older')));
  assert.ok(!await evaluate('document.documentElement.scrollWidth>innerWidth+1'));
  await click('#research-map-tab-flow');offline=true;await click('[aria-label="刷新研究脉络"]');await until('document.querySelector(".map-error")?.textContent.includes("读取失败")');assert.equal(await evaluate('document.querySelectorAll(".map-stage-flow>li").length'),5);offline=false;await click('.map-error button');await until('!document.querySelector(".map-error")');
  await evaluate(`document.querySelector('#research-map-tab-flow').focus()`);await call('Input.dispatchKeyEvent',{type:'keyDown',key:'ArrowRight',code:'ArrowRight'});await until('document.activeElement.id==="research-map-tab-graph"');
  results.push({width,nav_order:true,workbench_width_and_edges:true,embedded_graph:true,stage_sources:true,artifact_preview:true,return_to_source:true,draft_preserved:true,historical_loop_selection:true,keyboard:true,disconnect_preserves_snapshot:true,no_overflow:true});
 }
 await openDrawer();await click('[aria-label="展开项目会话：合成项目 pb"]');await until('document.querySelector(".research-map-header")?.textContent.includes("pb")');await click('#research-map-tab-graph');await until('document.querySelector(".map-no-graph")?.textContent.includes("没有自主研究记录")');assert.ok(!await evaluate('document.querySelector(".research-map").textContent.includes("旧记录基线")'));
 assert.ok(requests.every(r=>r.method==='GET'));assert.deepEqual(errors,[]);
 writeFileSync(join(out,'results.json'),JSON.stringify({scope:'synthetic full App, no model or training',results,project_isolation:true,read_only:true,errors,requests},null,2));console.log(JSON.stringify({out,results,project_isolation:true}));
}catch(e){writeFileSync(join(out,'failure.json'),JSON.stringify({error:String(e),requests,errors},null,2));await shot('failure').catch(()=>{});throw e;}finally{ws?.close();chrome.kill('SIGTERM');server.closeAllConnections();server.close();}
