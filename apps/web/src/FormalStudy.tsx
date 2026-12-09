import {useEffect,useState} from 'react';
import type {StudyView,EntryStatus,NativePermission} from './generated';
import {Info} from './BusinessPanel';
import {apiResponse} from './apiResponse';
import {readSnapshots} from './readCache';
export async function formalApi<T>(path:string,options?:RequestInit):Promise<T>{if(options?.method&&!['GET','HEAD'].includes(options.method.toUpperCase()))readSnapshots.clear();return apiResponse<T>(await fetch('/api/v2'+path,{cache:'no-store',...options,headers:{'Content-Type':'application/json'}}));}
export function EntryStatusPanel(){const [entry,setEntry]=useState<EntryStatus|null>(null);useEffect(()=>{formalApi<EntryStatus>('/formal-entry').then(setEntry).catch(()=>{});},[]);if(!entry?.available)return null;return <section className="formal-entry"><div className="section-heading"><h3>正式试验入口</h3><Info text="数据接口和 Seedream 沿用旧仓库配置；尚未在正式试验中验证。新项目单独记录模型预算，训练与生图按具体方案确认。"/></div><dl><dt>数据接口</dt><dd>已配置</dd><dt>Seedream</dt><dd>{entry.seedream_credential_present?'凭据已配置':'待配置凭据'}</dd><dt>迁移 Skill</dt><dd>{entry.migrated_skills}</dd></dl></section>;}
export function StudySummary({study}:{study:StudyView}){return <section className="formal-summary"><div className="section-heading"><h3>正式研究</h3><Info text={'独立工作区：'+study.workspace+'。新回合按总历时扣除已记录的工具执行/等待区间计时；未记录区间仍计入。历史回合保留旧墙钟计费，不重置预算。训练预算及科学审核独立；停止生成不会停止已启动的后台训练。'}/></div><dl><dt>Agent 剩余工作时间</dt><dd>{Math.max(0,(study.budget.max_wall_seconds-(study.used_budget_seconds??study.used_wall_seconds))/60).toFixed(1)} 分钟</dd><dt>项目剩余回合</dt><dd>{Math.max(0,study.budget.max_turns-study.used_turns)}</dd><dt>总历时</dt><dd>{Math.round(study.used_wall_seconds)} 秒</dd>{Boolean(study.excluded_tool_seconds)&&<><dt>工具／等待</dt><dd>{Math.round(study.excluded_tool_seconds!)} 秒（不计入新回合预算）</dd></>}<dt>端到端验收</dt><dd className="status-text status-warning">待开展</dd></dl></section>;}
export function NativePermissions({cid,active}:{cid:string;active:boolean}){
 const [requests,setRequests]=useState<NativePermission[]>([]),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 useEffect(()=>{
  let live=true,timer:ReturnType<typeof setTimeout>|undefined,failures=0;
  setRequests([]);setError('');if(!active)return;
  async function refresh(){
   try{const rows=await formalApi<NativePermission[]>('/conversations/'+cid+'/permissions');if(live){setRequests(rows);setError('');failures=0;}}
   catch(e){if(live){setRequests([]);setError(e instanceof Error?e.message:'审批服务暂不可用。');failures++;}}
   if(live)timer=setTimeout(refresh,failures?Math.min(30000,5000*2**Math.min(failures-1,3)):1800);
  }
  refresh();return()=>{live=false;clearTimeout(timer);};
 },[cid,active]);
 async function reply(id:string,value:'once'|'always'|'reject'){setBusy(true);setError('');try{const result=await formalApi<{status:string}>('/conversations/'+cid+'/permissions/'+id,{method:'POST',body:JSON.stringify({reply:value})});if(result.status==='queued')setRequests(rows=>rows.map(r=>r.id===id?{...r,decision_state:'waiting_dispatch'}:r));else setRequests(rows=>rows.filter(r=>r.id!==id));}catch(e){setError(String(e));}finally{setBusy(false);}}
 if(!requests.length&&!error)return null;
 return <section className="native-permissions" aria-label="待确认操作">{requests.map(r=>{
  const directory=r.permission==='external_directory';
  const title=directory?'确认访问项目外目录':r.permission==='bash'?'确认执行命令':r.permission==='edit'?'确认修改文件':['webfetch','websearch'].includes(r.permission)?'确认联网读取':'确认本次操作';
  return <article key={r.id}>
   <header className="native-permission-heading"><h3>{title}</h3><span className="status-badge status-warning">{r.decision_state==='waiting_dispatch'?'已选择 · 等待接口':r.decision_state?'已选择 · 核对回执':'待审核'}</span></header>
   <pre className="native-permission-command" tabIndex={0} aria-label={directory?'目录访问范围':'待审核操作内容'}>{directory?r.patterns.join('\n'):r.command||r.patterns.join('\n')||r.permission}</pre>
   <p>{directory?'允许访问所列目录；命令执行与文件修改仍按各自权限确认。':'允许后执行所列操作。请核对具体读写范围；训练与付费操作仍需各自授权。'}</p>
   {directory&&r.command&&<details className="permission-patterns"><summary>关联命令</summary><pre>{r.command}</pre></details>}
   {Boolean(r.always?.length)&&<details className="permission-patterns"><summary>本会话同类操作范围</summary><pre>{r.always!.join('\n')}</pre></details>}
   {r.decision_state==='waiting_dispatch'&&<p role="status">选择已保存，接口有空位后自动继续。</p>}
   <div className="native-permission-actions">{Boolean(r.always?.length)&&<button className="outline-button native-permission-always" disabled={busy||Boolean(r.decision_state)} onClick={()=>reply(r.id,'always')}>本会话同类操作</button>}<button className="outline-button" disabled={busy||Boolean(r.decision_state)} onClick={()=>reply(r.id,'reject')}>拒绝</button><button className="primary-button" disabled={busy||Boolean(r.decision_state)} onClick={()=>reply(r.id,'once')}>仅允许本次</button></div>
  </article>;
 })}{error&&<p role="alert" className="status-text status-danger">{error}</p>}</section>;
}
