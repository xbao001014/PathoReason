import {useEffect,useRef,useState} from 'react';
import {formalApi} from './FormalStudy';
import {ComposerSelect} from './ComposerSelect';
import {requestId} from './requestId';
import {statusTone} from './status';
import type {LoopBaseline,LoopControl,LoopStart,LoopView} from './generated';
import type {ModelSelectionController} from './useModelSelection';
import './innovation-loop.css';

export type LoopSummary={state:string;remaining:number;rounds:number;view:LoopView};
const metricOptions=[{value:'none',label:'不设置，按时间探索'},{value:'absolute',label:'达到指定指标'},{value:'improvement',label:'比基线提高指定数值'}];
const terminal=new Set(['completed','target_met','time_exhausted','cancelled']);
const labels:Record<string,string>={active:'自主研究中',pausing:'正在暂停研究',paused:'研究已暂停',finishing:'正在结束研究',blocked:'研究遇到阻塞',waiting_input:'待你回复',completed:'研究已结束',target_met:'目标已确认达到',time_exhausted:'研究时间已用完',cancelled:'研究已取消'};
const messages:Record<string,string>={innovation_loop_revision_conflict:'研究状态已更新，请查看最新进度后操作。',innovation_loop_wait_for_active_turn:'请等待当前回合结束。',innovation_loop_wait_for_active_training:'请等待当前训练结束或先停止训练。',innovation_loop_project_already_active:'此项目已有自主研究，请先处理原研究。',innovation_loop_not_resumable:'当前状态或剩余时间不支持恢复，请核对。',innovation_loop_project_turn_capacity_exhausted:'项目已达到回合记账上限，请先核对项目额度。'};
function duration(seconds:number){const minutes=Math.max(0,Math.ceil(seconds/60));return minutes>=60?`${Math.floor(minutes/60)}小时${minutes%60}分`:`${minutes}分钟`;}
type Round={id:string;hypothesis:string;state:string;conclusion?:string;next_action?:string;result?:{mean:number;confirmed:boolean;comparable:boolean}};

export function InnovationLoopPanel({initialSuggestions,cid,visible,running,readOnly,selection,onNavigate,onChange,onStatus}:{initialSuggestions?:string;cid:string;visible:boolean;running:boolean;readOnly:boolean;selection?:ModelSelectionController;onNavigate:(cid:string)=>void;onChange:()=>void;onStatus:(s:LoopSummary|null)=>void}){
 const [value,setValue]=useState<LoopView|null>(null),[baselines,setBaselines]=useState<LoopBaseline[]>([]),[baseline,setBaseline]=useState('');
 const [hours,setHours]=useState(''),[mode,setMode]=useState<'none'|'absolute'|'improvement'>('none'),[target,setTarget]=useState(''),[suggestions,setSuggestions]=useState(''),[additional,setAdditional]=useState('');
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[loaded,setLoaded]=useState(false),[exploring,setExploring]=useState(false);
 const latest=useRef<LoopView|null>(null),pending=useRef(false),generation=useRef(0),callbacks=useRef({onNavigate,onChange,onStatus});callbacks.current={onNavigate,onChange,onStatus};
 const retry=useRef<{payload:string;key:string}>({payload:'',key:''});
 const suggestionsSeeded=useRef(false);
 useEffect(()=>{if(initialSuggestions&&!suggestionsSeeded.current){setSuggestions(old=>old||initialSuggestions);suggestionsSeeded.current=true;}},[initialSuggestions]);
 function accept(next:LoopView|null){if(!next&&latest.current)return;if(next&&latest.current&&next.id===latest.current.id&&next.revision<latest.current.revision)return;latest.current=next;setValue(next);callbacks.current.onStatus(next?{state:next.state,remaining:next.remaining_seconds,rounds:next.rounds?.filter(r=>r.state==='reviewed').length??0,view:next}:null);if(next&&next.conversation_id!==cid)callbacks.current.onNavigate(next.conversation_id);}
 useEffect(()=>{function open(e:Event){if((e as CustomEvent).detail===cid)setExploring(true);}window.addEventListener('pathoreason:continue-exploration',open);return()=>window.removeEventListener('pathoreason:continue-exploration',open);},[cid]);
 useEffect(()=>{if(!exploring||!visible)return;const frame=requestAnimationFrame(()=>document.querySelector<HTMLInputElement>('.innovation-loop-extension input')?.focus());return()=>cancelAnimationFrame(frame);},[exploring,visible]);
 useEffect(()=>{generation.current++;latest.current=null;setValue(null);setLoaded(false);setError('');callbacks.current.onStatus(null);return()=>{generation.current++;};},[cid]);
 useEffect(()=>{let live=true,timer:ReturnType<typeof setTimeout>|undefined;const epoch=generation.current;
  async function refresh(){try{const next=await formalApi<LoopView|null>('/conversations/'+cid+'/innovation-loop');if(!live||epoch!==generation.current)return;accept(next);setLoaded(true);if(visible||next&&!terminal.has(next.state))timer=setTimeout(refresh,document.hidden?15000:3000);}catch(e){if(live){setError(e instanceof Error?e.message:String(e));timer=setTimeout(refresh,10000);}}}
  const changed=(e:Event)=>{if((e as CustomEvent).detail===cid){clearTimeout(timer);void refresh();}};
  window.addEventListener('pathoreason:loop-changed',changed);
  void refresh();return()=>{live=false;clearTimeout(timer);window.removeEventListener('pathoreason:loop-changed',changed);};
 },[cid,visible]);
 useEffect(()=>{let live=true;if(visible&&loaded&&(!value||terminal.has(value.state)))formalApi<LoopBaseline[]>('/conversations/'+cid+'/innovation-loop/baselines').then(rows=>{if(live)setBaselines(rows);}).catch(e=>{if(live)setError(e instanceof Error?e.message:String(e));});return()=>{live=false;};},[cid,visible,loaded,value?.id,value?.state]);
 async function start(){if(pending.current||readOnly||running||!chosen||!(Number(hours)>0))return;pending.current=true;setBusy(true);setError('');const epoch=generation.current;
  try{const model=selection?await selection.refresh():null;const payload={baseline_experiment_id:chosen.experiment_id,baseline_unit_ids:chosen.unit_ids,max_seconds:Number(hours)*3600,metric:{...chosen.metric,...(mode==='absolute'?{target:Number(target),improvement:null}:mode==='improvement'?{improvement:Number(target),target:null}:{target:null,improvement:null})},suggestions,...(model?{model:model.model,reasoning_effort:model.reasoning_effort,output_limit_tokens:model.output_limit_tokens,...(model.project_id?{provider_id:model.provider_id,selection_revision:model.revision}:{})}:{})};const signature=JSON.stringify(payload);if(retry.current.payload!==signature)retry.current={payload:signature,key:requestId()};const body:LoopStart={request_key:retry.current.key,...payload};const next=await formalApi<LoopView>('/conversations/'+cid+'/innovation-loop',{method:'POST',body:JSON.stringify(body)});if(epoch===generation.current){retry.current={payload:'',key:''};accept(next);callbacks.current.onChange();}}
  catch(e){if(epoch===generation.current){const message=e instanceof Error?e.message:String(e);setError(messages[message]||message);}}
  finally{pending.current=false;setBusy(false);}
 }
 async function control(action:LoopControl['action'],addTime=false){const current=latest.current;if(!current||pending.current||readOnly)return;pending.current=true;setBusy(true);setError('');const epoch=generation.current;try{const next=await formalApi<LoopView>('/conversations/'+cid+'/innovation-loop/control',{method:'POST',body:JSON.stringify({request_key:requestId(),expected_revision:current.revision,action,...(action==='extend'||addTime?{additional_seconds:Number(additional)*3600}:action==='revise'?{target:mode==='absolute'?Number(target):null,improvement:mode==='improvement'?Number(target):null,suggestions}:{})})});if(epoch===generation.current){accept(next);setAdditional('');callbacks.current.onChange();}}catch(e){if(epoch===generation.current){const message=e instanceof Error?e.message:String(e);setError(messages[message]||message);try{accept(await formalApi<LoopView|null>('/conversations/'+cid+'/innovation-loop'));}catch{}}}finally{pending.current=false;setBusy(false);}}
 const chosen=baselines.find(b=>b.key===baseline),active=value&&!terminal.has(value.state),rounds=(value?.rounds||[]) as unknown as Round[];
 const recoverable=!!value&&value.state==='completed'&&value.reason==='agent_completed_with_receipts'&&value.baseline.target==null;
 const resumeWithTime=!!value&&(recoverable||['paused','blocked','waiting_input','time_exhausted'].includes(value.state));
 const canStart=loaded&&!busy&&!running&&!readOnly&&chosen&&hours!==''&&Number(hours)>0&&Number(hours)<=24&&(mode==='none'||target!==''&&Number.isFinite(Number(target))&&(mode!=='improvement'||Number(target)>0));
 return <div className="innovation-loop-panel">
  {!loaded&&!error&&<p role="status">正在读取自主研究状态…</p>}
  {value&&<>
   <div className="innovation-loop-overview"><strong className={'status-text status-'+statusTone(value.state)}>{value.state==='finishing'&&value.reason==='time_exhausted'?'预算已到，等待当前实验完成':labels[value.state]||value.state}</strong><span>已复盘 {rounds.filter(r=>r.state==='reviewed').length} 轮 · 剩余 {duration(value.remaining_seconds)}</span></div>
   {value.state==='finishing'&&value.reason==='time_exhausted'&&<p role="status">不再启动新实验。当前实验按原计划和训练上限完成后结束研究；你仍可暂停或结束训练。</p>}
   <dl className="innovation-loop-metrics"><div><dt>基线验证指标</dt><dd>{Number((value.baseline.metric as {mean:number}).mean).toFixed(5)}</dd></div><div><dt>{value.best_result?.confirmed?'已复核验证指标':'最佳筛选指标'}</dt><dd>{value.best_result?Number(value.best_result.mean).toFixed(5):'尚未形成'}</dd></div>{value.baseline.target!==null&&<div><dt>目标</dt><dd>{Number(value.baseline.target).toFixed(5)}</dd></div>}<div><dt>总时间</dt><dd>{duration(value.max_seconds)}</dd></div></dl>
   {['blocked','waiting_input'].includes(value.state)&&<p role="status">{value.reason==='goal_no_progress'?'连续回合没有可核验的新进展，请核对过程记录。':`停止原因：${value.reason||'需要核对当前任务'}`}</p>}
   {active&&<div className="goal-actions"><button type="button" disabled={busy||readOnly||value.state!=='active'&&!(value.state==='finishing'&&value.reason==='time_exhausted')} onClick={()=>void control('pause')}>暂停研究</button>{['paused','blocked','waiting_input'].includes(value.state)&&<button type="button" disabled={busy||readOnly||running||value.remaining_seconds<=0} onClick={()=>void control('resume')}>恢复研究</button>}<button type="button" disabled={busy||readOnly||value.state==='pausing'||value.state==='finishing'&&value.reason!=='time_exhausted'} onClick={()=>void control('finish')}>结束并保留结果</button></div>}
   {recoverable&&<><p>上次总结已保存，可沿用原研究和剩余时间继续。</p><div className="goal-actions"><button type="button" disabled={busy||readOnly||running||value.remaining_seconds<=0} onClick={()=>void control('resume')}>继续剩余时间</button></div></>}
   {value.state!=='cancelled'&&value.state!=='target_met'&&(value.state!=='completed'||recoverable)&&(!value.next_step||exploring)&&<form className="innovation-loop-extension" onSubmit={e=>{e.preventDefault();void control(resumeWithTime?'resume':'extend',resumeWithTime);}}><label>追加探索时间（小时）<input type="number" min="0.01" max="24" step="any" value={additional} onChange={e=>setAdditional(e.target.value)}/></label><button type="submit" disabled={busy||readOnly||resumeWithTime&&running||!(Number(additional)>0)}>{resumeWithTime?'追加并继续':'追加时间'}</button></form>}
   {active&&<details onToggle={e=>{if(e.currentTarget.open){setMode(value.metric.improvement!=null?'improvement':value.metric.target!=null?'absolute':'none');setTarget(String(value.metric.improvement??value.metric.target??''));setSuggestions(value.suggestions);}}}><summary>调整目标与建议</summary><form className="innovation-loop-start" onSubmit={e=>{e.preventDefault();void control('revise');}}><label>指标目标<ComposerSelect variant="form" label="指标目标" value={mode} disabled={busy||readOnly} options={metricOptions} onChange={value=>setMode(value as typeof mode)}/></label>{mode!=='none'&&<label>{mode==='absolute'?'目标指标值':'绝对提升量'}<input type="number" required step="any" value={target} onChange={e=>setTarget(e.target.value)}/></label>}<label>优化建议<textarea value={suggestions} maxLength={4000} disabled={busy||readOnly} onChange={e=>setSuggestions(e.target.value)}/></label><p>保存后暂停研究；恢复时应用新目标，基线、历史结果和已用时间保留。</p><button type="submit" disabled={busy||readOnly||mode!=='none'&&(target===''||!Number.isFinite(Number(target))||mode==='improvement'&&!(Number(target)>0))}>保存并暂停</button></form></details>}
   {rounds.length>0&&<details open={visible}><summary>研究方案与结果</summary><ol className="innovation-loop-rounds">{rounds.map((r,i)=><li key={r.id}><strong>方案 {i+1} · {r.hypothesis}</strong><p>{r.conclusion||'方案已登记，等待实验与复盘。'}</p>{r.result&&<p>验证指标 {r.result.mean.toFixed(5)} · {r.result.confirmed?'已按原比较规则复核':r.result.comparable?'筛选结果':'比较协议尚未匹配'}</p>}{r.next_action&&<p>下一步：{r.next_action}</p>}</li>)}</ol></details>}
  </>}
  {loaded&&!active&&!value?.next_step&&<form className="innovation-loop-start" onSubmit={e=>{e.preventDefault();void start();}}>
   <label>研究基线<ComposerSelect variant="form" label="研究基线" value={baseline} disabled={busy||readOnly} options={[{value:'',label:'选择已完成的基线模型'},...baselines.map(b=>({value:b.key,label:b.model+' · 验证 '+b.mean.toFixed(5)+' · '+b.title}))]} onChange={setBaseline}/></label>
   {!baselines.length&&<p>当前还没有可核验验证指标的基线结果。</p>}
   <div className="innovation-loop-fields"><label>总时间预算（小时）<input required type="number" min="0.01" max="24" step="any" value={hours} disabled={busy||readOnly} onChange={e=>setHours(e.target.value)}/></label><label>指标目标<ComposerSelect variant="form" label="指标目标" value={mode} disabled={busy||readOnly} options={metricOptions} onChange={value=>setMode(value as typeof mode)}/></label>{mode!=='none'&&<label>{mode==='absolute'?'目标指标值':'绝对提升量'}<input required type="number" step="any" min={mode==='improvement'?'0.000001':undefined} value={target} onChange={e=>setTarget(e.target.value)}/></label>}</div>
   {chosen&&<p>沿用验证集 {chosen.metric.name}；{mode==='improvement'&&Number(target)>0?`目标 ${(chosen.mean+(chosen.metric.direction==='maximize'?1:-1)*Number(target)).toFixed(5)}。`:''}数据、患者划分和资源范围在启动时固定。</p>}
   <label>优化建议（选填）<textarea maxLength={4000} value={suggestions} disabled={busy||readOnly} onChange={e=>setSuggestions(e.target.value)}/></label>
   <p>时间包含设计、训练和分析；到期不再启动新实验，当前已启动实验允许按原计划和训练上限完成。历史消耗保留。</p>
   <button type="submit" className="primary-button" disabled={!canStart}>{busy?'正在启动…':'开始自主研究'}</button>
  </form>}
  {error&&<p className="status-text status-danger" role="alert">{error}</p>}
 </div>;
}
