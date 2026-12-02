// Synthetic UI verification only. No production API, model or training calls.
import {spawn,execFileSync} from 'node:child_process';
import {createServer} from 'node:http';
import {mkdtempSync,readFileSync,writeFileSync,existsSync,unlinkSync,mkdirSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {tmpdir} from 'node:os';
import assert from 'node:assert/strict';

const root=resolve('.'),out=process.argv[2]||'/tmp/pathoreason-innovation-loop-browser-20261127';mkdirSync(out,{recursive:true});
const entry=join(root,'apps/web/.__innovation-loop-preview.tsx');
writeFileSync(entry,`import {createRoot} from 'react-dom/client';import {InnovationLoopPanel} from './src/InnovationLoopPanel';import './src/tokens.css';import './src/style.css';import './src/status.css';createRoot(document.getElementById('root')!).render(<main style={{padding:24,maxWidth:1040,margin:'auto',maxHeight:'100vh',overflow:'auto'}}><InnovationLoopPanel cid="synthetic-loop" visible running={false} readOnly={false} onNavigate={()=>{}} onChange={()=>{}} onStatus={()=>{}}/></main>);`);
execFileSync(join(root,'apps/web/node_modules/.bin/esbuild'),[entry,'--bundle','--jsx=automatic','--outfile='+join(out,'preview.js')],{stdio:'pipe'});
let value=null;const posts=[],errors=[];
const metric={name:'macro_auc',path:['best_val_macro_auc'],file:'metrics.json',direction:'maximize',target:null,improvement:null};
const baselines=[{key:'synthetic-max',experiment_id:'exp_synthetic',unit_ids:['unit_synthetic'],title:'合成基线，仅验证界面；'+('较长的患者级完整基线方案名称与验证信息'.repeat(5)),model:'MAX_MIL',mean:.69697,metric}];
const server=createServer((req,res)=>{let content='';req.on('data',chunk=>content+=chunk);req.on('end',()=>{
 if(req.url.startsWith('/api/')){res.setHeader('Content-Type','application/json');
  if(req.method==='POST'){const body=JSON.parse(content);posts.push(body);if(req.url.endsWith('/control')){assert.equal(body.expected_revision,value.revision);value={...value,revision:value.revision+1,max_seconds:value.max_seconds+(body.additional_seconds||0),remaining_seconds:value.remaining_seconds+(body.additional_seconds||0),reason:body.action==='finish'?'user_finish':null,state:body.action==='pause'?'paused':body.action==='resume'?'active':'completed'};}else value={schema_version:'pathoreason.innovation-loop/1',id:'loop_synthetic_'+posts.length,project_id:'prj_synthetic',conversation_id:'synthetic-loop',revision:1,state:'active',goal_id:'goal_synthetic',max_seconds:body.max_seconds,used_seconds:2,remaining_seconds:body.max_seconds-2,baseline:{metric:{mean:.69697},target:.71697},metric:body.metric,suggestions:body.suggestions,direction_constraint:'',best_result:null,rounds:[],events:[],project_allowance:{},scientific_approval:false};res.end(JSON.stringify(value));return;}
  res.end(JSON.stringify(req.url.endsWith('/baselines')?baselines:value));return;}
 const name=req.url.split('?')[0];if(name==='/preview.js'||name==='/preview.css'){res.setHeader('Content-Type',name.endsWith('js')?'text/javascript':'text/css');res.end(readFileSync(join(out,name.slice(1))));return;}
 res.setHeader('Content-Type','text/html');res.end('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="/preview.css"><div id="root"></div><script src="/preview.js"></script>');
 });});
await new Promise(r=>server.listen(0,'127.0.0.1',r));
const profile=mkdtempSync(join(tmpdir(),'pathoreason-loop-browser-'));
const chrome=spawn('/home/bbbxn/.local/bin/chromium',['--headless','--no-sandbox','--disable-gpu','--remote-debugging-port=0','--user-data-dir='+profile,'about:blank'],{stdio:'ignore'});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));let ws,session,id=0;const pending=new Map();
function call(method,params={},sid=session){return new Promise((resolve,reject)=>{const n=++id;const timer=setTimeout(()=>{pending.delete(n);reject(new Error('CDP timeout '+method));},20000);pending.set(n,{resolve:x=>{clearTimeout(timer);resolve(x);},reject:x=>{clearTimeout(timer);reject(x);}});ws.send(JSON.stringify({id:n,method,params,...(sid?{sessionId:sid}:{})}));});}
async function evaluate(expression){const result=await call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});if(result.exceptionDetails)throw new Error(JSON.stringify(result.exceptionDetails));return result.result.value;}
async function until(expression){for(let n=0;n<100;n++){if(await evaluate(`Boolean(${expression})`))return;await sleep(50);}throw new Error('UI condition not reached: '+expression);}
const results=[];
try{
 for(let n=0;n<100&&!existsSync(join(profile,'DevToolsActivePort'));n++)await sleep(100);
 const [port,path]=readFileSync(join(profile,'DevToolsActivePort'),'utf8').trim().split('\n');ws=new WebSocket('ws://127.0.0.1:'+port+path);await new Promise(r=>ws.addEventListener('open',r,{once:true}));
 ws.addEventListener('message',event=>{const result=JSON.parse(String(event.data));if(result.id){const item=pending.get(result.id);if(item){pending.delete(result.id);result.error?item.reject(result.error):item.resolve(result.result);}}else if(result.method==='Runtime.exceptionThrown')errors.push(result.params.exceptionDetails);});
 const target=await call('Target.createTarget',{url:'about:blank'},null);session=(await call('Target.attachToTarget',{targetId:target.targetId,flatten:true},null)).sessionId;await call('Page.enable');await call('Runtime.enable');
 for(const width of [1440,390,320]){
  value=null;const initialPosts=posts.length;await call('Emulation.setDeviceMetricsOverride',{width,height:950,deviceScaleFactor:1,mobile:false});await call('Page.navigate',{url:`http://127.0.0.1:${server.address().port}/?width=${width}`});
  await until('document.querySelector("[aria-label=研究基线]")?.title.includes("选择已完成")');
  assert.equal(await evaluate('document.querySelectorAll("select").length'),0);
  await evaluate('document.querySelector("[aria-label=研究基线]").focus()');
  for(const key of ['End','Enter']){await call('Input.dispatchKeyEvent',{type:'keyDown',key,code:key,windowsVirtualKeyCode:key==='Enter'?13:35});await call('Input.dispatchKeyEvent',{type:'keyUp',key,code:key,windowsVirtualKeyCode:key==='Enter'?13:35});}
  await until('document.querySelector("[aria-label=研究基线]").title.includes("MAX_MIL")');assert.equal(posts.length,initialPosts);
  const trigger=await evaluate(`(()=>{const b=document.querySelector('[aria-label=研究基线]'),r=b.getBoundingClientRect(),s=getComputedStyle(b),a=b.querySelector('.select-chevron').getBoundingClientRect();return{radius:s.borderRadius,font:s.fontSize,arrowInset:r.right-a.right,width:r.width,longTitle:b.title.length};})()`);assert.equal(trigger.radius,'18px');assert.equal(trigger.font,'14px');assert.ok(trigger.arrowInset>=12&&trigger.width<=width&&trigger.longTitle>60);
  await evaluate('document.querySelector("[aria-label=指标目标]").click()');await until('document.querySelector("[role=listbox]")');await sleep(100);
  const menu=await evaluate(`(()=>{const p=document.querySelector('[role=listbox]'),r=p.getBoundingClientRect();return{radius:getComputedStyle(p).borderRadius,left:r.left,right:r.right,top:r.top,bottom:r.bottom};})()`);assert.equal(menu.radius,'24px');assert.ok(menu.left>=0&&menu.right<=width&&menu.top>=0&&menu.bottom<=950);
  const openShot=await call('Page.captureScreenshot',{format:'png'});writeFileSync(join(out,`select-menu-${width}.png`),Buffer.from(openShot.data,'base64'));
  await evaluate(`document.querySelector('[role=option][data-index="2"]').click()`);assert.equal(posts.length,initialPosts);
  await evaluate(`(()=>{const input=document.querySelector('input');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,'12');input.dispatchEvent(new Event('input',{bubbles:true}));})()`);
  await until('document.querySelectorAll("input").length===2');
  await evaluate(`(()=>{const input=document.querySelectorAll('input')[1];Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,'0.02');input.dispatchEvent(new Event('input',{bubbles:true}));const text=document.querySelector('textarea');Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(text,'优先评估稀疏聚合，合成界面夹具');text.dispatchEvent(new Event('input',{bubbles:true}));})()`);
  await until('!document.querySelector("button[type=submit]").disabled');
  assert.ok(await evaluate('document.documentElement.scrollWidth<=innerWidth'),`overflow at ${width}`);
  let shot=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});writeFileSync(join(out,`start-${width}.png`),Buffer.from(shot.data,'base64'));
  await evaluate('document.querySelector("button[type=submit]").click()');await until('document.body.textContent.includes("自主研究中")');
  assert.equal(posts.length,initialPosts+1);assert.equal(posts.at(-1).max_seconds,43200);assert.equal(posts.at(-1).metric.improvement,.02);assert.equal(posts.at(-1).baseline_unit_ids[0],'unit_synthetic');
  await evaluate('Array.from(document.querySelectorAll("summary")).find(s=>s.textContent==="调整目标与建议").click()');await until('document.querySelector("[aria-label=指标目标]")');const beforeChoose=posts.length;
  await evaluate('document.querySelector("[aria-label=指标目标]").click()');await until('document.querySelector("[role=listbox]")');await evaluate(`document.querySelector('[role=option][data-index="1"]').click()`);assert.equal(posts.length,beforeChoose);assert.ok(await evaluate('document.body.textContent.includes("目标指标值")'));
  await evaluate(`Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='暂停研究').click()`);await until('document.body.textContent.includes("研究已暂停")');
  const pause=posts.at(-1);assert.equal(pause.action,'pause');
  await evaluate(`Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='恢复研究').click()`);await until('document.body.textContent.includes("自主研究中")');assert.equal(posts.at(-1).action,'resume');assert.equal(value.max_seconds,43200);
  assert.ok(await evaluate('document.documentElement.scrollWidth<=innerWidth'),`running overflow at ${width}`);
  shot=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});writeFileSync(join(out,`running-${width}.png`),Buffer.from(shot.data,'base64'));
  await evaluate(`Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='结束并保留结果').click()`);await until('document.body.textContent.includes("研究已结束")');assert.equal(posts.at(-1).action,'finish');
  const originalKey=posts[initialPosts].request_key;await until('!document.querySelector(".innovation-loop-start button[type=submit]").disabled');await evaluate('document.querySelector(".innovation-loop-start button[type=submit]").click()');await until('document.body.textContent.includes("自主研究中")');assert.notEqual(posts.at(-1).request_key,originalKey);
  results.push({width,repeated_start_new_key:true,start:true,target_delta:true,pause:true,resume:true,finish:true,overflow:false});
 }
 for(const width of [1440,390]){
  value={...value,state:'completed',reason:'agent_completed_with_receipts',revision:10,max_seconds:86400,used_seconds:45000,remaining_seconds:41400,baseline:{metric:{mean:.69697},target:null},metric};
  await call('Emulation.setDeviceMetricsOverride',{width,height:950,deviceScaleFactor:1,mobile:false});await call('Page.navigate',{url:`http://127.0.0.1:${server.address().port}/?legacy=${width}`});
  await until('document.body.textContent.includes("继续剩余时间")');
  let shot=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});writeFileSync(join(out,`recovery-${width}.png`),Buffer.from(shot.data,'base64'));
  assert.ok(await evaluate('document.documentElement.scrollWidth<=innerWidth'));
  await evaluate(`Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='继续剩余时间').click()`);await until('document.body.textContent.includes("自主研究中")');
  assert.equal(posts.at(-1).action,'resume');assert.equal(posts.at(-1).additional_seconds,undefined);assert.equal(value.max_seconds,86400);assert.equal(value.used_seconds,45000);
  await evaluate(`Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='暂停研究').click()`);await until('document.body.textContent.includes("研究已暂停")');
  await evaluate(`(()=>{const input=document.querySelector('.innovation-loop-extension input');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,'2');input.dispatchEvent(new Event('input',{bubbles:true}));})()`);
  await evaluate(`Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='追加并继续').click()`);await until('document.body.textContent.includes("自主研究中")');
  assert.equal(posts.at(-1).action,'resume');assert.equal(posts.at(-1).additional_seconds,7200);assert.equal(value.max_seconds,93600);assert.equal(value.used_seconds,45000);
  results.push({width,legacy_recovery:true,remaining_not_reset:true,atomic_extend_resume:true,overflow:false});
 }
 for(const width of [1440,390,320]){
  for(const action of ['pause','finish']){
   value={...value,state:'finishing',reason:'time_exhausted',revision:30,max_seconds:43200,used_seconds:43260,remaining_seconds:0,baseline:{metric:{mean:.69697},target:null},metric};
   await call('Emulation.setDeviceMetricsOverride',{width,height:950,deviceScaleFactor:1,mobile:false});await call('Page.navigate',{url:`http://127.0.0.1:${server.address().port}/?drain=${width}-${action}`});
   await until('document.body.textContent.includes("预算已到，等待当前实验完成")');
   assert.ok(await evaluate('document.documentElement.scrollWidth<=innerWidth'));
   const label=action==='pause'?'暂停研究':'结束并保留结果';
   assert.equal(await evaluate(`Array.from(document.querySelectorAll('button')).find(b=>b.textContent===${JSON.stringify(label)}).disabled`),false);
   const shot=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});writeFileSync(join(out,`drain-${width}-${action}.png`),Buffer.from(shot.data,'base64'));
   await evaluate(`Array.from(document.querySelectorAll('button')).find(b=>b.textContent===${JSON.stringify(label)}).click()`);
   await until(`document.body.textContent.includes(${JSON.stringify(action==='pause'?'研究已暂停':'研究已结束')})`);
   assert.equal(posts.at(-1).action,action);assert.equal(value.max_seconds,43200);assert.equal(value.used_seconds,43260);
  }
  results.push({width,deadline_drain:true,user_pause:true,user_finish:true,overrun_preserved:true,overflow:false});
 }
 assert.deepEqual(errors,[]);writeFileSync(join(out,'results.json'),JSON.stringify({scope:'synthetic UI only; no model or training',results,errors},null,2));console.log(JSON.stringify({out,results}));
}finally{ws?.close();chrome.kill('SIGTERM');server.close();unlinkSync(entry);}
