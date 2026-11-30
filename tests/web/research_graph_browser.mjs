// Synthetic graph UI only: GET requests, no model or training mutations.
import {spawn,execFileSync} from 'node:child_process';
import {createServer} from 'node:http';
import {mkdtempSync,readFileSync,writeFileSync,existsSync,unlinkSync,mkdirSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {tmpdir} from 'node:os';
import assert from 'node:assert/strict';
const root=resolve('.'),out=process.argv[2]||'/tmp/pathoreason-research-graph-browser';mkdirSync(out,{recursive:true});
const entry=join(root,'apps/web/.__research-graph-preview-'+process.pid+'.tsx');
writeFileSync(entry,`import {useState} from 'react';import {createRoot} from 'react-dom/client';import {ResearchGraphPanel} from './src/ResearchGraph';import './src/tokens.css';import './src/status.css';import './src/style.css';function Preview(){const [open,setOpen]=useState(false);return <div onKeyDown={e=>{if(e.key==='Escape'&&!e.defaultPrevented){setOpen(false);setTimeout(()=>document.getElementById('graph-open')?.focus(),0);}}}><button id="graph-open" onClick={()=>setOpen(true)}>研究图谱</button>{open&&<><button aria-label="关闭研究图谱" onClick={()=>{setOpen(false);setTimeout(()=>document.getElementById('graph-open')?.focus(),0);}}>关闭</button><ResearchGraphPanel cid="synthetic-loop" onConversation={()=>{}} onArtifact={()=>{}}/></>}</div>}createRoot(document.getElementById('root')!).render(<Preview/>);`);
execFileSync(join(root,'apps/web/node_modules/.bin/esbuild'),[entry,'--bundle','--jsx=automatic','--outfile='+join(out,'preview.js')],{stdio:'pipe'});
const errors=[],requests=[],streams=new Set();let graph,changes=[],offline=false,mode='normal';
function node(id,type,parent_id=null,extra={}){return {id,loop_id:'loop_fixture',project_id:'prj_fixture',type,revision:1,title:{base:'用户选定 MAX 基线',hyp:'原发灶相关线索是否稀疏',plan:'固定患者划分的判别方案',exp:'完成但未提升的实验',review:'读数失效，机制不可判定'}[id]||id,public_summary:'合成界面夹具，来源与科研结论分别展示。',parent_id,parent_known:true,source_refs:[],execution_state:'completed',evidence_state:'verified',assessment:'not_assessed',assessment_by:null,limitations:[],disposition:'open',content:{},facts:{},created_by:{kind:'host_projection'},created_at:'2026-11-29T00:00:00Z',updated_at:'2026-11-29T00:00:00Z',origin:'host_projection',...extra};}
function reset(large=false){const nodes=[node('base','baseline',null,{facts:{metric:{mean:.697}}}),node('hyp','hypothesis','base'),node('plan','plan','hyp'),node('exp','experiment','plan',{facts:{metric:{mean:.65},delta:-.047,actual_seconds:4000,estimated_seconds:3500},assessment:'not_supported',limitations:['单种子结果']}),node('review','review','exp',{assessment:'indeterminate',limitations:['选择头塌缩，不能评价整个机制。'],content:{evidence_validity:'measurement_failure',next_questions:['修复读数并补随机对照']}})];
 if(large)for(let i=0;i<500;i++){nodes.push(node('hyp_'+i,'hypothesis','base',{title:'较长的候选方向 '+i+'：保留竞争解释以及未被排除的机制假设'}));nodes.push(node('plan_'+i,'plan','hyp_'+i));}
 graph={schema_version:'pathoreason.research-graph/1',loop_id:'loop_fixture',project_id:'prj_fixture',graph_revision:10,loop_state:'time_exhausted',loop_reason:'time_exhausted',strategy:'legacy',baseline_node_id:'base',current_node_id:null,best_node_id:'base',nodes,edges:nodes.filter(n=>n.parent_id).map(n=>({id:'edge_'+n.id,revision:1,loop_id:'loop_fixture',source_id:n.parent_id,source_revision:1,target_id:n.id,target_revision:1,relation:'derives',public_summary:'已记录派生',source_refs:[],origin:'host_projection'})),scientific_approval:false};changes=[];offline=false;
}
function append(){const n=node('new_plan','plan','hyp',{execution_state:'draft',title:'补齐匹配种子对照'});graph.nodes.push(n);graph.graph_revision++;changes.push({revision:graph.graph_revision,kind:'node',id:n.id,value:n});for(const stream of streams)stream.write('data: {"seq":1}\n\n');}
const server=createServer((req,res)=>{
 if(req.url.endsWith('/events?live=true')){res.writeHead(200,{'Content-Type':'text/event-stream','Cache-Control':'no-cache'});res.write(': ready\n\n');streams.add(res);res.on('close',()=>streams.delete(res));return;}
 if(req.url.startsWith('/api/')){requests.push({url:req.url,method:req.method});res.setHeader('Content-Type','application/json');if(offline){res.writeHead(503);res.end('{}');return;}
  if(req.url.endsWith('/graph')){const body=JSON.stringify(graph);if(mode==='slow')setTimeout(()=>res.end(body),1200);else res.end(body);return;}
  if(req.url.includes('/changes?')){const after=Number(new URL(req.url,'http://local').searchParams.get('after'));const {nodes,edges,...meta}=graph;const body=JSON.stringify({loop_id:graph.loop_id,after,graph_revision:graph.graph_revision,changes:changes.filter(c=>c.revision>after),reset_required:after>graph.graph_revision,has_more:false,meta});if(mode==='slow')setTimeout(()=>res.end(body),1200);else res.end(body);return;}
  if(req.url.includes('/nodes/')){const n=graph.nodes.find(n=>n.id===req.url.split('/').at(-1));res.end(JSON.stringify({node:n,versions:[n],graph_revision:graph.graph_revision}));return;}
  res.writeHead(404);res.end('{}');return;
 }
 const name=req.url.split('?')[0];if(name==='/preview.js'||name==='/preview.css'){res.setHeader('Content-Type',name.endsWith('js')?'text/javascript':'text/css');res.end(readFileSync(join(out,name.slice(1))));return;}
 res.setHeader('Content-Type','text/html');res.end('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/preview.css"><div id="root"></div><script src="/preview.js"></script>');
});await new Promise(r=>server.listen(0,'127.0.0.1',r));
const profile=mkdtempSync(join(tmpdir(),'pathoreason-loop-browser-'));
const chrome=spawn('/home/bbbxn/.local/bin/chromium',['--headless','--no-sandbox','--disable-gpu','--remote-debugging-port=0','--user-data-dir='+profile,'about:blank'],{stdio:'ignore'});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));let ws,session,id=0;const pending=new Map();
function call(method,params={},sid=session){return new Promise((resolve,reject)=>{const n=++id;const timer=setTimeout(()=>{pending.delete(n);reject(new Error('CDP timeout '+method));},20000);pending.set(n,{resolve:x=>{clearTimeout(timer);resolve(x);},reject:x=>{clearTimeout(timer);reject(x);}});ws.send(JSON.stringify({id:n,method,params,...(sid?{sessionId:sid}:{})}));});}
async function evaluate(expression){const result=await call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});if(result.exceptionDetails)throw new Error(JSON.stringify(result.exceptionDetails));return result.result.value;}
async function until(expression){for(let n=0;n<100;n++){if(await evaluate(expression))return;await sleep(50);}throw new Error('UI condition not reached: '+expression);}
const results=[];
try{
 for(let n=0;n<100&&!existsSync(join(profile,'DevToolsActivePort'));n++)await sleep(100);
 const [port,path]=readFileSync(join(profile,'DevToolsActivePort'),'utf8').trim().split('\n');ws=new WebSocket('ws://127.0.0.1:'+port+path);await new Promise(r=>ws.addEventListener('open',r,{once:true}));
 ws.addEventListener('message',event=>{const result=JSON.parse(String(event.data));if(result.id){const item=pending.get(result.id);if(item){pending.delete(result.id);result.error?item.reject(result.error):item.resolve(result.result);}}else if(result.method==='Runtime.exceptionThrown')errors.push(result.params.exceptionDetails);});
 const target=await call('Target.createTarget',{url:'about:blank'},null);session=(await call('Target.attachToTarget',{targetId:target.targetId,flatten:true},null)).sessionId;await call('Page.enable');await call('Runtime.enable');
 for(const width of [1440,390,320]){
 reset();await call('Emulation.setDeviceMetricsOverride',{width,height:950,deviceScaleFactor:1,mobile:false});await call('Page.navigate',{url:`http://127.0.0.1:${server.address().port}/?w=${width}`});await until('!!document.getElementById("graph-open")');await evaluate('document.getElementById("graph-open").focus();document.getElementById("graph-open").click()');await until('document.body.textContent.includes("5 个节点")');
 assert.ok(await evaluate('document.documentElement.scrollWidth<=innerWidth'));
 assert.ok(await evaluate('document.querySelector(".research-graph").scrollWidth<=document.querySelector(".research-graph").clientWidth+1'));
 assert.ok(await evaluate('(()=>{const a=document.querySelector(".research-graph-actions").getBoundingClientRect(),c=document.querySelector(".research-content-actions").getBoundingClientRect(),v=document.querySelector(".research-view-actions").getBoundingClientRect();return Math.abs(a.left-c.left)<=1&&Math.abs(a.right-v.right)<=1;})()'));
 assert.ok(await evaluate('!!document.querySelector(".research-content-actions label input")&&!!document.querySelector(".research-view-actions .research-fullscreen-toggle")&&!document.querySelector(".research-content-actions .research-fullscreen-toggle")'));

 const selector=width>700?'.research-graph-node[data-node-id="review"] .research-node-select':'.research-graph-list [data-node-id="review"] .research-node-select';
 const beforeDetails=requests.filter(r=>r.url.includes('/nodes/')).length;
 await evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`);await until('document.querySelector(".research-graph-detail")?.textContent.includes("不可判定")');
 if(width>700)await until('(()=>{const n=document.querySelector("[data-node-id=review]").getBoundingClientRect(),v=document.querySelector(".research-graph-viewport"),r=v.getBoundingClientRect();return Math.abs(n.x+n.width/2-r.x-v.clientWidth/2)<=1&&Math.abs(n.y+n.height/2-r.y-v.clientHeight/2)<=1;})()');

 assert.ok(await evaluate('document.querySelector(".research-graph-detail").textContent.includes("不能评价整个机制")'));
 assert.equal(requests.filter(r=>r.url.includes('/nodes/')).length,beforeDetails);
 await evaluate(`Array.from(document.querySelectorAll('.research-graph-detail summary')).find(n=>n.textContent.startsWith('修订历史')).click()`);await until('document.querySelector(".research-graph-detail").textContent.includes("修订历史（1）")');
 assert.equal(requests.filter(r=>r.url.includes('/nodes/')).length,beforeDetails+1);
 let shot=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});writeFileSync(join(out,`graph-${width}.png`),Buffer.from(shot.data,'base64'));
 await evaluate(`Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='收起详情').click()`);
 if(width>700){await evaluate(`(()=>{const v=document.querySelector('.research-graph-viewport');v.scrollLeft=200;v.scrollTop=30;})()`);}
 const before=width>700?await evaluate('({x:document.querySelector(".research-graph-viewport").scrollLeft,y:document.querySelector(".research-graph-viewport").scrollTop})'):null;
 append();await until('document.body.textContent.includes("新增 1 个节点")');
 if(before)assert.deepEqual(await evaluate('({x:document.querySelector(".research-graph-viewport").scrollLeft,y:document.querySelector(".research-graph-viewport").scrollTop})'),before);
 await evaluate(`(()=>{const input=document.querySelector('input[type=search]');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,'补齐匹配');input.dispatchEvent(new Event('input',{bubbles:true}));})()`);
 await until('document.querySelectorAll("[data-node-id]").length===1');
 await evaluate(`(()=>{const input=document.querySelector('input[type=search]');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,'');input.dispatchEvent(new Event('input',{bubbles:true}));})()`);
 await until('document.querySelectorAll("[data-node-id]").length===6');
 offline=true;for(const stream of streams)stream.write('data: {"seq":2}\n\n');await until('document.querySelector("[role=alert]")?.textContent.includes("读取失败")');assert.equal(await evaluate('document.querySelectorAll("[data-node-id]").length'),6);
 offline=false;await evaluate(`Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='重试').click()`);await until('!document.querySelector("[role=alert]")');assert.equal(await evaluate('document.querySelectorAll("[data-node-id]").length'),6);
 await evaluate(`document.querySelector('[data-node-id="hyp"] button[aria-expanded]').click()`);await until('document.querySelectorAll("[data-node-id]").length===2');await evaluate(`document.querySelector('[data-node-id="hyp"] button[aria-expanded]').click()`);await until('document.querySelectorAll("[data-node-id]").length===6');
 await evaluate(`document.querySelector('[aria-label="节点类型"]').focus()`);await call('Input.dispatchKeyEvent',{type:'keyDown',key:'ArrowDown',code:'ArrowDown'});await until('!!document.querySelector("[role=listbox]")');
 await call('Input.dispatchKeyEvent',{type:'keyDown',key:'Escape',code:'Escape',windowsVirtualKeyCode:27,nativeVirtualKeyCode:27});await until('!document.querySelector("[role=listbox]")');assert.ok(await evaluate('!!document.querySelector(".research-graph")'));
 await call('Input.dispatchKeyEvent',{type:'keyDown',key:'Escape',code:'Escape',windowsVirtualKeyCode:27,nativeVirtualKeyCode:27});await call('Input.dispatchKeyEvent',{type:'keyUp',key:'Escape',code:'Escape',windowsVirtualKeyCode:27,nativeVirtualKeyCode:27});await until('!document.querySelector(".research-graph")');await until('document.activeElement.id==="graph-open"');
 results.push({width,toolbar_content_left_settings_right:true,detail:true,negative_not_failed:true,uncertainty_preserved:true,incremental_update:true,viewport_stable:true,search:true,escape_focus:true,disconnect_recovery:true,collapse:true,keyboard_menu:true,overflow:false});
 }
 // The focus lens follows authored current derivations, preserving camera and positions.
 reset();graph.nodes.push(node('peer','hypothesis','base'),node('peer_plan','plan','peer'),node('isolated','knowledge'));
 graph.edges.push({id:'edge_peer',source_id:'base',target_id:'peer',source_revision:1,target_revision:1,relation:'derives'},{id:'edge_peer_plan',source_id:'peer',target_id:'peer_plan',source_revision:1,target_revision:1,relation:'derives'});
 await call('Emulation.setDeviceMetricsOverride',{width:1440,height:1100,deviceScaleFactor:1,mobile:false});
 await call('Page.navigate',{url:`http://127.0.0.1:${server.address().port}/?focus=1`});await until('!!document.getElementById("graph-open")');await evaluate('document.getElementById("graph-open").click()');await until('document.body.textContent.includes("8 个节点")');
 const positionsBefore=await evaluate('Array.from(document.querySelectorAll(".research-graph-node")).map(n=>[n.dataset.nodeId,n.style.left,n.style.top])');
 await evaluate('document.querySelector("[data-node-id=plan] .research-node-select").focus()');
 await until('document.querySelector(".research-graph").dataset.focusNode==="plan"');
 assert.equal(await evaluate('document.querySelectorAll(".research-graph-detail").length'),0);
 assert.equal(await evaluate('document.querySelectorAll(".research-trunk.is-highlighted").length'),4);
 await call('Input.dispatchKeyEvent',{type:'keyDown',key:'Enter',code:'Enter',windowsVirtualKeyCode:13,text:'\r',unmodifiedText:'\r'});await call('Input.dispatchKeyEvent',{type:'keyUp',key:'Enter',code:'Enter',windowsVirtualKeyCode:13});
 await until('!!document.querySelector(".research-focus-bar")');await sleep(600);
 assert.equal(await evaluate('document.querySelectorAll("[data-focus-role=upstream]").length'),2);
 assert.equal(await evaluate('document.querySelectorAll("[data-focus-role=downstream]").length'),2);
 assert.equal(await evaluate('document.querySelectorAll("[data-focus-role=other]").length'),3);
 assert.ok(await evaluate('document.querySelector(".research-focus-count").textContent.includes("上游 2 · 后续 2")'));
 assert.ok(await evaluate('(()=>{const n=document.querySelector("[data-node-id=plan]").getBoundingClientRect(),v=document.querySelector(".research-graph-viewport").getBoundingClientRect();return n.top>=v.top&&n.bottom<=v.bottom&&n.left>=v.left&&n.right<=v.right;})()'));
 const selectedCamera=await evaluate('({x:document.querySelector(".research-graph-viewport").scrollLeft,y:document.querySelector(".research-graph-viewport").scrollTop})');
 append();await until('document.body.textContent.includes("新增 1 个节点")');
 assert.deepEqual(await evaluate('({x:document.querySelector(".research-graph-viewport").scrollLeft,y:document.querySelector(".research-graph-viewport").scrollTop})'),selectedCamera);
 assert.equal(await evaluate('document.querySelector("[data-node-id=new_plan]").dataset.focusRole'),'other');
 await evaluate('Array.from(document.querySelectorAll("button")).find(b=>b.textContent==="只看此分支").click()');await until('document.querySelectorAll("[data-node-id]").length===5');
 assert.deepEqual(await evaluate('Array.from(document.querySelectorAll(".research-graph-node")).map(n=>[n.dataset.nodeId,n.style.left,n.style.top])'),positionsBefore.filter(n=>['base','hyp','plan','exp','review'].includes(n[0])));
 await evaluate('Array.from(document.querySelectorAll("button")).find(b=>b.textContent==="恢复全图").click()');await until('document.querySelectorAll("[data-node-id]").length===9');
 assert.equal(await evaluate('getComputedStyle(document.querySelector(".research-flow-trace")).display'),'none');
 await evaluate('Array.from(document.querySelectorAll("button")).find(b=>b.textContent==="流向动效").click()');
 assert.equal(await evaluate('getComputedStyle(document.querySelector(".research-flow-trace")).display'),'block');
 await call('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});
 assert.equal(await evaluate('getComputedStyle(document.querySelector(".research-flow-trace")).display'),'none');
 await call('Emulation.setEmulatedMedia',{features:[]});
 await evaluate('Array.from(document.querySelectorAll("button")).find(b=>b.textContent==="流向动效").click()');
 let focusShot=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});writeFileSync(join(out,'focus-desktop.png'),Buffer.from(focusShot.data,'base64'));
 await call('Input.dispatchKeyEvent',{type:'keyDown',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});await call('Input.dispatchKeyEvent',{type:'keyUp',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});
 await until('!document.querySelector(".research-focus-bar")');assert.ok(await evaluate('document.activeElement.closest("[data-node-id]")?.dataset.nodeId==="plan"'));
 assert.ok(await evaluate('!!document.querySelector(".research-graph")'));assert.equal(await evaluate('document.querySelector(".research-graph").dataset.focusNode'),undefined);
 // Fine-pointer preview highlights without selecting or moving the viewport.
 await evaluate('document.activeElement.blur();document.querySelector(".research-graph-viewport").scrollTo({top:0,left:0})');await sleep(100);
 const hoverPoint=await evaluate('(()=>{const b=document.querySelector("[data-node-id=base]").getBoundingClientRect();return {x:b.x+40,y:b.y+60};})()');
 await call('Input.dispatchMouseEvent',{type:'mouseMoved',...hoverPoint});await until('document.querySelector(".research-graph").dataset.focusNode==="base"');
 assert.equal(await evaluate('document.querySelectorAll(".research-graph-detail").length'),0);
 await call('Input.dispatchMouseEvent',{type:'mouseMoved',x:5,y:5});await until('!document.querySelector(".research-graph").dataset.focusNode');
 await call('Emulation.setEmulatedMedia',{features:[]});
 results.push({full_branch_focus:true,siblings_excluded:true,keyboard_preview_and_selection:true,intentional_center:true,telemetry_camera_stable:true,branch_scope_preserves_positions:true,restore_scope:true,reduced_motion:true,escape_restores_trigger:true,pointer_preview:true});
 graph.nodes.find(n=>n.id==='plan').title='MAX_MIL 种子稳健性复验：固定患者划分、匹配对照与后续候选方向的比较方案';
 for(const width of [390,320]){
  await call('Emulation.setDeviceMetricsOverride',{width,height:950,deviceScaleFactor:1,mobile:false});await call('Page.navigate',{url:`http://127.0.0.1:${server.address().port}/?focus-mobile=${width}`});await until('!!document.getElementById("graph-open")');await evaluate('document.getElementById("graph-open").click()');await until('document.body.textContent.includes("9 个节点")');
  await evaluate('document.querySelector("[data-node-id=plan] .research-node-select").click()');await until('!!document.querySelector(".research-focus-bar")');
  await evaluate('Array.from(document.querySelectorAll("button")).find(b=>b.textContent==="只看此分支").click()');await until('document.querySelectorAll("[data-node-id]").length===5');
  assert.ok(await evaluate('document.documentElement.scrollWidth<=innerWidth'));
  assert.ok(await evaluate('(()=>{const h=document.querySelector(".research-detail-heading h3"),p=h.parentElement;return h.clientWidth>=Math.min(180,p.clientWidth)-1;})()'));
  let mobileShot=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});writeFileSync(join(out,`focus-${width}.png`),Buffer.from(mobileShot.data,'base64'));
  await evaluate('Array.from(document.querySelectorAll("button")).find(b=>b.textContent==="取消聚焦").click()');await until('document.querySelectorAll("[data-node-id]").length===9');
  results.push({width,focus_scope:true,restore:true,overflow:false});
 }
 // Native modal fullscreen keeps the same canvas DOM and graph subscription.
 await call('Emulation.setDeviceMetricsOverride',{width:1440,height:1100,deviceScaleFactor:1,mobile:false});await call('Page.navigate',{url:`http://127.0.0.1:${server.address().port}/?canvas=1`});await until('!!document.getElementById("graph-open")');await evaluate('document.getElementById("graph-open").click()');await until('document.body.textContent.includes("9 个节点")');
 await evaluate('document.querySelector("[data-node-id=plan] .research-node-select").focus();document.querySelector("[data-node-id=plan] .research-node-select").click()');await until('!!document.querySelector(".research-graph-detail")');await sleep(600);
 const readsBeforeFull=requests.length;
 await evaluate('window.__originalCanvas=document.querySelector(".research-graph-viewport");window.__originalOverflow=document.documentElement.style.overflow;document.querySelector(".research-fullscreen-toggle").focus();document.querySelector(".research-fullscreen-toggle").click()');
 await until('document.querySelector(".research-graph-fullscreen")?.matches(":modal")');await sleep(300);
 assert.ok(await evaluate('window.__originalCanvas===document.querySelector(".research-graph-viewport")'));
 assert.equal(requests.length,readsBeforeFull);
 assert.ok(await evaluate('(()=>{const r=document.querySelector(".research-graph-fullscreen").getBoundingClientRect();return r.x===0&&r.y===0&&r.width===innerWidth&&r.height===innerHeight;})()'));
 assert.ok(await evaluate('(()=>{const f=document.querySelector(".research-canvas-frame").getBoundingClientRect(),v=document.querySelector(".research-graph-viewport").getBoundingClientRect(),d=document.querySelector(".research-detail-frame").getBoundingClientRect(),a=document.querySelector(".research-graph-detail").getBoundingClientRect();return v.left-f.left>=8&&v.top-f.top>=8&&f.right-v.right>=8&&a.top-d.top>=8&&d.right-a.right>=8;})()'));
 const resizeCenter=await evaluate('({x:document.querySelector(".research-graph-viewport").scrollLeft,y:document.querySelector(".research-graph-viewport").scrollTop})');
 await call('Emulation.setDeviceMetricsOverride',{width:1280,height:1000,deviceScaleFactor:1,mobile:false});await sleep(100);assert.deepEqual(await evaluate('({x:document.querySelector(".research-graph-viewport").scrollLeft,y:document.querySelector(".research-graph-viewport").scrollTop})'),resizeCenter);
 await call('Emulation.setDeviceMetricsOverride',{width:1440,height:1100,deviceScaleFactor:1,mobile:false});await sleep(100);
 const panPoint=await evaluate('(()=>{const v=document.querySelector(".research-graph-viewport"),r=v.getBoundingClientRect();return {x:r.x+30,y:r.y+90};})()');
 assert.ok(await evaluate('!document.elementFromPoint('+panPoint.x+','+panPoint.y+').closest(".research-graph-node")'));
 const cameraBeforePan=await evaluate('({x:document.querySelector(".research-graph-viewport").scrollLeft,y:document.querySelector(".research-graph-viewport").scrollTop})');
 await call('Input.dispatchMouseEvent',{type:'mouseMoved',...panPoint});await call('Input.dispatchMouseEvent',{type:'mousePressed',...panPoint,button:'left',buttons:1,clickCount:1});await until('document.querySelector(".research-graph-viewport").classList.contains("is-panning")');
 assert.equal(await evaluate('getComputedStyle(document.querySelector(".research-graph-viewport")).cursor'),'grabbing');
 await call('Input.dispatchMouseEvent',{type:'mouseMoved',x:panPoint.x+80,y:panPoint.y+60,button:'left',buttons:1});await call('Input.dispatchMouseEvent',{type:'mouseReleased',x:panPoint.x+80,y:panPoint.y+60,button:'left',buttons:0,clickCount:1});await sleep(100);
 const cameraAfterPan=await evaluate('({x:document.querySelector(".research-graph-viewport").scrollLeft,y:document.querySelector(".research-graph-viewport").scrollTop})');
 assert.ok(Math.abs(cameraBeforePan.x-cameraAfterPan.x-80)<=1);assert.ok(Math.abs(cameraBeforePan.y-cameraAfterPan.y-60)<=1);
 assert.ok(await evaluate('!document.querySelector(".is-panning")'));
 // Node card bodies are excluded from panning, not only their buttons.
 const nodePoint=await evaluate('(()=>{const r=document.querySelector("[data-node-id=plan] .research-node-type").getBoundingClientRect();return {x:r.x+20,y:r.y+10};})()');
 await call('Input.dispatchMouseEvent',{type:'mousePressed',...nodePoint,button:'left',buttons:1,clickCount:1});assert.ok(await evaluate('!document.querySelector(".is-panning")'));await call('Input.dispatchMouseEvent',{type:'mouseMoved',x:nodePoint.x-20,y:nodePoint.y+20,button:'left',buttons:1});await call('Input.dispatchMouseEvent',{type:'mouseReleased',x:nodePoint.x-20,y:nodePoint.y+20,button:'left',buttons:0,clickCount:1});
 assert.deepEqual(await evaluate('({x:document.querySelector(".research-graph-viewport").scrollLeft,y:document.querySelector(".research-graph-viewport").scrollTop})'),cameraAfterPan);
 for(let i=0;i<15;i++){await call('Input.dispatchKeyEvent',{type:'keyDown',key:'Tab',code:'Tab',windowsVirtualKeyCode:9});await call('Input.dispatchKeyEvent',{type:'keyUp',key:'Tab',code:'Tab',windowsVirtualKeyCode:9});assert.ok(await evaluate('!!document.activeElement.closest(".research-graph-fullscreen")||document.activeElement===document.body'));}
 await evaluate('document.querySelector(".research-graph-viewport").focus()');
 let canvasShot=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});writeFileSync(join(out,'canvas-fullscreen-1440.png'),Buffer.from(canvasShot.data,'base64'));
 await call('Input.dispatchKeyEvent',{type:'keyDown',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});await call('Input.dispatchKeyEvent',{type:'keyUp',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});await until('!document.querySelector(".research-graph-detail")');assert.ok(await evaluate('document.querySelector(".research-graph-fullscreen").open'));
 await call('Input.dispatchKeyEvent',{type:'keyDown',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});await call('Input.dispatchKeyEvent',{type:'keyUp',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});await until('!document.querySelector(".research-graph-fullscreen").open');await sleep(100);
 assert.ok(await evaluate('document.activeElement===document.querySelector(".research-fullscreen-toggle")'));assert.ok(await evaluate('window.__originalCanvas===document.querySelector(".research-graph-viewport")'));assert.ok(await evaluate('document.documentElement.style.overflow===window.__originalOverflow'));
 results.push({fullscreen_native_modal:true,resize_preserves_center:true,same_canvas_dom:true,no_extra_reads:true,blank_pan_both_axes:true,node_body_excluded:true,grab_feedback:true,inset_scroll_surfaces:true,keyboard_modal_scope:true,escape_layers:true,restore_focus:true});
 for(const width of [390,320]){
  await call('Emulation.setDeviceMetricsOverride',{width,height:950,deviceScaleFactor:1,mobile:false});await call('Page.navigate',{url:`http://127.0.0.1:${server.address().port}/?canvas-mobile=${width}`});await until('!!document.getElementById("graph-open")');await evaluate('document.getElementById("graph-open").click()');await until('document.body.textContent.includes("9 个节点")');
  await evaluate('document.querySelector("[data-node-id=plan] .research-node-select").click()');await until('!!document.querySelector(".research-graph-detail")');await evaluate('document.querySelector(".research-fullscreen-toggle").click()');await until('document.querySelector(".research-graph-fullscreen").open&&!!document.querySelector(".research-graph-viewport")');await sleep(300);
  assert.ok(await evaluate('document.querySelector(".research-graph-fullscreen").scrollWidth<=innerWidth'));
  let shot=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});writeFileSync(join(out,`canvas-fullscreen-${width}.png`),Buffer.from(shot.data,'base64'));
  const touchPoint=await evaluate('(()=>{const v=document.querySelector(".research-graph-viewport"),r=v.getBoundingClientRect();return {x:r.x+18,y:r.y+Math.min(130,v.clientHeight-25),before:v.scrollTop};})()');
  await call('Emulation.setTouchEmulationEnabled',{enabled:true,maxTouchPoints:1});await call('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:touchPoint.x,y:touchPoint.y}]});await call('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:touchPoint.x,y:touchPoint.y-60}]});await call('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});await sleep(300);
  assert.ok(await evaluate('!document.querySelector(".is-panning")'));assert.ok(await evaluate('document.querySelector(".research-graph-viewport").scrollTop')>touchPoint.before);await call('Emulation.setTouchEmulationEnabled',{enabled:false});
  await evaluate('document.querySelector(".research-fullscreen-toggle").click()');await until('!document.querySelector(".research-graph-fullscreen").open&&!!document.querySelector(".research-graph-list")');assert.equal(await evaluate('document.querySelector("[data-node-id=plan] .research-node-select").getAttribute("aria-pressed")'),'true');
  await evaluate('document.querySelector(".research-fullscreen-toggle").click()');await until('document.querySelector(".research-graph-fullscreen").open');await evaluate('document.querySelector("[aria-label=关闭研究图谱]").click()');await until('!document.querySelector(".research-graph")');assert.ok(await evaluate('!document.querySelector("dialog:modal")&&document.documentElement.style.overflow!=="hidden"'));
  results.push({width,fullscreen_from_list:true,selected_preserved:true,restore_list:true,no_overflow:true,native_touch_scroll:true,unmount_releases_modal:true});
 }
 for(const width of [1440,390]){
  reset();mode='slow';await call('Emulation.setDeviceMetricsOverride',{width,height:950,deviceScaleFactor:1,mobile:false});await call('Page.navigate',{url:`http://127.0.0.1:${server.address().port}/?slow=${width}`});await until('!!document.getElementById("graph-open")');
  const coldStart=Date.now();await evaluate('document.getElementById("graph-open").click()');await until('document.body.textContent.includes("5 个节点")');const coldMs=Date.now()-coldStart;
  await evaluate(`document.querySelector('[aria-label="关闭研究图谱"]').click()`);await until('!document.querySelector(".research-graph")');
  const fullBefore=requests.filter(r=>r.url.endsWith('/graph')).length;
  const warmStart=Date.now();await evaluate('document.getElementById("graph-open").click()');await until('document.body.textContent.includes("5 个节点")');const warmMs=Date.now()-warmStart;
  assert.ok(warmMs<500,`warm graph took ${warmMs}ms`);assert.ok(await evaluate('document.body.textContent.includes("正在核对最新状态")'));
  assert.equal(requests.filter(r=>r.url.endsWith('/graph')).length,fullBefore);
  await until('!document.body.textContent.includes("正在核对最新状态")');
  await evaluate(`document.querySelector('[aria-label="关闭研究图谱"]').click()`);await until('!document.querySelector(".research-graph")');
  results.push({width,slow_read_ms:1200,coldMs,warmMs,reopen_from_memory:true,delta_revalidation:true});mode='normal';
 }
 reset();graph.nodes.find(n=>n.id==='hyp').revision=2;graph.nodes.find(n=>n.id==='hyp').parent_id=null;graph.edges.filter(e=>e.source_id==='hyp').forEach(e=>e.source_revision=2);
 await call('Emulation.setDeviceMetricsOverride',{width:1440,height:950,deviceScaleFactor:1,mobile:false});await call('Page.navigate',{url:`http://127.0.0.1:${server.address().port}/?history=1`});await until('!!document.getElementById("graph-open")');await evaluate('document.getElementById("graph-open").click()');await until('document.body.textContent.includes("5 个节点")');
 assert.equal(await evaluate('document.querySelectorAll(".research-trunk").length'),3);assert.equal(await evaluate('document.querySelectorAll("[data-relation-state=historical]").length'),0);
 await evaluate(`Array.from(document.querySelectorAll('.research-graph-actions label')).find(l=>l.textContent.includes('证据关系')).querySelector('input').click()`);await until('document.querySelectorAll("[data-relation-state=historical]").length===1');assert.ok(await evaluate('document.body.textContent.includes("历史派生")'));
 await evaluate('document.querySelector("[data-node-id=plan] .research-node-select").click()');await until('!!document.querySelector(".research-focus-bar")');assert.equal(await evaluate('document.querySelector("[data-node-id=base]").dataset.focusRole'),'other');assert.equal(await evaluate('document.querySelectorAll(".research-semantic.is-highlighted").length'),0);
 results.push({historical_edge_not_current_trunk:true,exact_versions_visible:true});
 reset(true);await call('Emulation.setDeviceMetricsOverride',{width:390,height:950,deviceScaleFactor:1,mobile:false});await call('Page.navigate',{url:`http://127.0.0.1:${server.address().port}/?large=1`});await until('!!document.getElementById("graph-open")');await evaluate('document.getElementById("graph-open").focus();document.getElementById("graph-open").click()');await until('document.body.textContent.includes("1005 个节点")');assert.ok(await evaluate('document.querySelectorAll("[data-node-id]").length<=100'));await evaluate(`Array.from(document.querySelectorAll('button')).find(b=>b.textContent.startsWith('加载更多')).click()`);await until('document.querySelectorAll("[data-node-id]").length===200');
 assert.equal(requests.filter(r=>r.method!=='GET').length,0);assert.deepEqual(errors,[]);writeFileSync(join(out,'results.json'),JSON.stringify({scope:'synthetic graph UI; no model/training',results,large_graph_nodes:1005,read_only:true,errors},null,2));console.log(JSON.stringify({out,results,large_graph_nodes:1005}));
}finally{for(const stream of streams)stream.end();ws?.close();chrome.kill('SIGTERM');server.close();unlinkSync(entry);}
