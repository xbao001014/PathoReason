// Read-only aggregate UI checks; optional snapshot file is never changed.
import {spawn,execFileSync} from 'node:child_process';
import {createServer} from 'node:http';
import {mkdtempSync,readFileSync,writeFileSync,existsSync,mkdirSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {tmpdir} from 'node:os';
import assert from 'node:assert/strict';
const root=resolve('.'),out=process.argv[2]||'/tmp/pathoreason-baseline-results-browser';mkdirSync(out,{recursive:true});
const fixture=process.argv[3]?JSON.parse(readFileSync(process.argv[3],'utf8')):JSON.parse(execFileSync(process.env.PYTHON||'.venv/bin/python',['-c',"import sys,json;sys.path[:0]=['src','tests'];from test_baseline_results import sources;from pathoreason.research_workbench import build_projection;a,d,e=sources();print(json.dumps(build_projection('p',a,d,[],training_records=e)))"],{cwd:root,encoding:'utf8'}));
const pid=fixture.project_id;let mode='normal',requests=[];
const original=fixture.baseline_results[0];assert.ok(original);
const alternate={...original,artifact_id:'synthetic-older',title:'合成旧版报告',test_subjects:12,test_positives:4,arms:original.arms.slice(0,1).map(a=>({...a,auc_mean:null,auc_sd:null})),warnings:['合成夹具：指标未报告']};
const snapshot=structuredClone(fixture);snapshot.baseline_results=[original,alternate];
execFileSync(join(root,'apps/web/node_modules/.bin/esbuild'),['--bundle','--jsx=automatic','--loader=tsx','--outfile='+join(out,'preview.js')],{cwd:join(root,'apps/web'),input:`import {createRoot} from '${root}/apps/web/node_modules/react-dom/client';import {ResearchWorkbench} from '${root}/apps/web/src/ResearchWorkbench';import '${root}/apps/web/src/tokens.css';import '${root}/apps/web/src/style.css';import '${root}/apps/web/src/status.css';const log=(kind,id)=>{window.actions=[...(window.actions||[]),{kind,id}]};createRoot(document.getElementById('root')).render(<main style={{containerType:'inline-size',maxWidth:1160,margin:'auto'}}><ResearchWorkbench pid=${JSON.stringify(pid)} canDiscuss={false} onArtifact={id=>log('artifact',id)} onTrainingConversation={id=>log('conversation',id)} onTurn={()=>{}} onDiscuss={()=>{}}/></main>);`,stdio:['pipe','pipe','pipe']});
const server=createServer((req,res)=>{const path=req.url.split('?')[0];if(path.startsWith('/api/')){requests.push({path,method:req.method});res.setHeader('Content-Type','application/json');if(req.method!=='GET'){res.writeHead(500);res.end('{}');return;}if(path.endsWith('/research-workbench')){res.statusCode=mode==='offline'?503:200;res.end(JSON.stringify(mode==='empty'?{...fixture,baseline_results:[]}:snapshot));return;}res.end(JSON.stringify({project_id:pid,experiments:[]}));return;}if(path==='/preview.js'||path==='/preview.css'){res.setHeader('Content-Type',path.endsWith('.js')?'text/javascript':'text/css');res.end(readFileSync(join(out,path.slice(1))));return;}res.setHeader('Content-Type','text/html');res.end('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/preview.css"><div id="root"></div><script src="/preview.js"></script>');});await new Promise(r=>server.listen(0,'127.0.0.1',r));
const profile=mkdtempSync(join(tmpdir(),'pathoreason-baseline-results-'));
const chrome=spawn(process.env.CHROMIUM_PATH||'/home/bbbxn/.local/bin/chromium',['--headless','--no-sandbox','--disable-gpu','--remote-debugging-port=0','--user-data-dir='+profile,'about:blank'],{stdio:'ignore'});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));let ws,sid,id=0;const pending=new Map(),errors=[],results=[];
function call(method,params={},session=sid){return new Promise((resolve,reject)=>{const n=++id,timer=setTimeout(()=>{pending.delete(n);reject(new Error('CDP timeout '+method));},15000);pending.set(n,{resolve:v=>{clearTimeout(timer);resolve(v);},reject:e=>{clearTimeout(timer);reject(e);}});ws.send(JSON.stringify({id:n,method,params,...(session?{sessionId:session}:{})}));});}
async function evaluate(expression){const r=await call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});if(r.exceptionDetails)throw Error(JSON.stringify(r.exceptionDetails));return r.result.value;}
async function until(expression){for(let n=0;n<120;n++){if(await evaluate(`Boolean(${expression})`))return;await sleep(50);}throw Error('UI condition not reached: '+expression);}
async function tab(label){await evaluate(`Array.from(document.querySelectorAll('.rw-tabs button')).find(b=>b.textContent===${JSON.stringify(label)}).click()`);}
async function button(label){await evaluate(`Array.from(document.querySelectorAll('.br-results button')).find(b=>b.textContent===${JSON.stringify(label)}).click()`);}
async function shot(name){const r=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});writeFileSync(join(out,name+'.png'),Buffer.from(r.data,'base64'));}
try{
 for(let n=0;n<100&&!existsSync(join(profile,'DevToolsActivePort'));n++)await sleep(100);
 const [port,path]=readFileSync(join(profile,'DevToolsActivePort'),'utf8').trim().split('\n');ws=new WebSocket('ws://127.0.0.1:'+port+path);await new Promise(r=>ws.addEventListener('open',r,{once:true}));
 ws.addEventListener('message',event=>{const r=JSON.parse(String(event.data));if(r.id){const p=pending.get(r.id);if(p){pending.delete(r.id);r.error?p.reject(r.error):p.resolve(r.result);}}else if(r.method==='Runtime.exceptionThrown')errors.push(r.params.exceptionDetails);});
 const target=await call('Target.createTarget',{url:'about:blank'},null);sid=(await call('Target.attachToTarget',{targetId:target.targetId,flatten:true},null)).sessionId;await call('Page.enable');await call('Runtime.enable');

 for(const width of [1440,390,320]){
  mode='normal';await call('Emulation.setDeviceMetricsOverride',{width,height:1000,deviceScaleFactor:1,mobile:false});await call('Page.navigate',{url:`http://127.0.0.1:${server.address().port}/?w=${width}`});
  await until('document.querySelector(".br-results")');
  assert.equal(await evaluate('document.querySelectorAll(".br-table tbody tr").length'),original.arms.length);
  assert.ok(await evaluate('document.documentElement.scrollWidth<=innerWidth'),`page overflow ${width}`);
  assert.ok(await evaluate('document.body.textContent.includes("种子均值 ± SD")&&document.body.textContent.includes("配对 bootstrap 95% CI")'));
  await shot('overview-'+width);
  await tab('分析与验证');assert.ok(await evaluate('!!document.querySelector(".br-results")'));
  await evaluate('document.querySelector(".br-table").focus()');assert.ok(await evaluate('document.activeElement.classList.contains("br-table")'));
  if(width<600){assert.ok(await evaluate('document.querySelector(".br-table").scrollWidth>document.querySelector(".br-table").clientWidth'));await call('Input.dispatchKeyEvent',{type:'keyDown',key:'ArrowRight',code:'ArrowRight',windowsVirtualKeyCode:39});await call('Input.dispatchKeyEvent',{type:'keyUp',key:'ArrowRight',code:'ArrowRight',windowsVirtualKeyCode:39});await sleep(200);assert.ok(await evaluate('document.querySelector(".br-table").scrollLeft>0'));}
  await evaluate('document.querySelectorAll(".br-details")[1].open=true');
  assert.ok(await evaluate('document.body.textContent.includes("AUPRC 均值")'));
  await shot('analysis-expanded-'+width);
  for(const label of ['查看完整报告','查看原始 JSON',...(original.binding.conversation_id?['查看实验来源']:[])])await button(label);
  const actions=await evaluate('window.actions');assert.equal(actions[0].id,original.report_artifact_id||original.artifact_id);assert.equal(actions[1].id,original.artifact_id);
  if(original.binding.conversation_id)assert.equal(actions[2].id,original.binding.conversation_id);
  await evaluate('document.querySelector("[aria-label=结果报告版本]").focus()');await call('Input.dispatchKeyEvent',{type:'keyDown',key:'ArrowDown'});await until('document.querySelector("[role=listbox]")');await call('Input.dispatchKeyEvent',{type:'keyDown',key:'End'});await call('Input.dispatchKeyEvent',{type:'keyDown',key:'Enter'});await until('document.querySelector(".br-results").textContent.includes("合成夹具")');
  assert.equal(await evaluate('document.querySelectorAll(".br-table tbody tr").length'),1);
  assert.ok(await evaluate('document.querySelector(".br-table tbody td").textContent==="—"'));
  await shot('older-'+width);
  mode='offline';await evaluate('document.querySelector(".rw-sync button").click()');await until('document.body.textContent.includes("更新中断")');assert.ok(await evaluate('document.querySelector(".br-results").textContent.includes("合成夹具")'));
  mode='empty';await evaluate('document.querySelector(".rw-sync button").click()');await until('!document.querySelector(".br-results")');
  results.push({width,overview:true,analysis:true,source_navigation:true,keyboard_version_selection:true,missing_metric_unknown:true,local_table_scroll:true,stale_result_retained:true,empty_without_card:true,page_overflow:false});
 }
 assert.deepEqual(errors,[]);assert.ok(requests.every(r=>r.method==='GET'));
 writeFileSync(join(out,'results.json'),JSON.stringify({scope:process.argv[3]?'read-only supplied aggregate snapshot + synthetic history/offline cases':'synthetic UI; no research calls',results,requests,errors},null,2));console.log(JSON.stringify({out,results}));
}finally{ws?.close();chrome.kill('SIGTERM');server.close();}
