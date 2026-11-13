import {requestId} from './requestId';
import {useEffect,useRef,useState} from 'react';
import {ComposerSettingIcon} from './ComposerSetting';
import {formalApi} from './FormalStudy';
import type {BudgetSettingsView,BudgetSettingsUpdate,StudyView} from './generated';
import './permissions.css';
import './budget-settings.css';

const errors:Record<string,string>={budget_revision_conflict:'额度已在其他窗口更新，请重新读取。',goal_limit_revision_conflict:'目标额度已变化，请重新读取。',goal_changed:'任务状态已变化，请重新读取后操作。',budget_below_usage:'总上限不能低于已用量。',goal_limit_below_usage:'目标上限不能低于已用回合。',goal_already_terminal:'目标已结束。',conversation_archived:'对话已归档。',idempotency_key_conflict:'请求已变化，请重新读取。',budget_resume_blocked:'还有其他阻塞，请先在任务卡处理。',acceptance_budget_exhausted:'项目额度仍不足，请同时补充已用完的项目额度。',goal_turn_limit:'目标额度仍不足，请同时补充目标回合。'};
export const budgetLabels:Record<string,string>={agent_time:'Agent 工作时间',project_turns:'项目回合',goal_turns:'目标回合'};

export function BudgetSettings({cid,open,onOpen,readOnly,running,onSaved}:{cid:string;open:boolean;onOpen:(open:boolean)=>void;readOnly:boolean;running:boolean;onSaved:(v:StudyView)=>void}){
 const [value,setValue]=useState<BudgetSettingsView|null>(null),[turns,setTurns]=useState('0'),[minutes,setMinutes]=useState('30'),[goalTurns,setGoalTurns]=useState('0'),[totalMode,setTotalMode]=useState(false),[limitMode,setLimitMode]=useState<'project'|'fixed'>('project');
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[stale,setStale]=useState(false);
 const dialog=useRef<HTMLDialogElement>(null),trigger=useRef<HTMLButtonElement>(null),generation=useRef(0),inFlight=useRef(false);
 const request=useRef({key:requestId(),payload:''});
 async function reload(){const epoch=++generation.current;setValue(null);setError('');setStale(false);setTotalMode(false);try{const v=await formalApi<BudgetSettingsView>('/conversations/'+cid+'/budget-settings');if(epoch!==generation.current)return;setValue(v);setLimitMode(v.goal?.turn_limit_mode??'fixed');setTurns(v.exhausted?.includes('project_turns')?'8':'0');setMinutes(v.exhausted?.includes('agent_time')?'30':v.goal&&(v.goal.turn_limit_mode??'fixed')==='fixed'?'0':v.exhausted?.length?'0':'30');setGoalTurns(v.exhausted?.includes('goal_turns')?'8':'0');request.current={key:requestId(),payload:''};}catch(e){if(epoch===generation.current)setError(e instanceof Error?e.message:String(e));}}
 useEffect(()=>{if(open){dialog.current?.showModal();void reload();}return()=>{generation.current++;dialog.current?.close();};},[open,cid]);
 function close(){if(inFlight.current)return;dialog.current?.close();onOpen(false);trigger.current?.focus();}
 const goal=value?.goal,editableGoal=Boolean(goal&&!goal.continued_in&&!['completed','cancelled'].includes(goal.state));
 const windowUsed=goal?(goal.turns_used??0)-(goal.turn_window?.start_turns??0):0;
 const newTurns=Number(turns)+(totalMode?0:value?.project.budget.max_turns??0),newSeconds=Math.round(Number(minutes)*60)+(totalMode?0:value?.project.budget.max_wall_seconds??0),newGoalTurns=Number(goalTurns)+(totalMode?0:goal?.turn_limit_mode==='project'?windowUsed:goal?.max_turns??0);
 const projectChanged=Boolean(value&&(newTurns!==value.project.budget.max_turns||newSeconds!==value.project.budget.max_wall_seconds));
 const modeChanged=Boolean(editableGoal&&limitMode!==(goal?.turn_limit_mode??'fixed'));
 const goalChanged=Boolean(editableGoal&&(modeChanged||(limitMode==='fixed'&&newGoalTurns!==goal?.max_turns)));
 const valid=Boolean(value&&turns!==''&&minutes!==''&&(!editableGoal||limitMode==='project'||goalTurns!=='')&&Number.isInteger(newTurns)&&newTurns>=Math.max(1,value.project.used_turns)&&newTurns<=1000&&newSeconds>=Math.max(60,value.project.used_budget_seconds??0)&&newSeconds<=86400&&(!editableGoal||limitMode==='project'||(Number.isInteger(newGoalTurns)&&newGoalTurns>=Math.max(1,windowUsed)&&newGoalTurns<=1000)));
 const enough=Boolean(value&&newTurns>value.project.used_turns&&newSeconds>(value.project.used_budget_seconds??0)&&(!goal||limitMode==='project'||newGoalTurns>windowUsed));
 function switchMode(){if(!value)return;setTurns(String(totalMode?Math.max(0,newTurns-value.project.budget.max_turns):newTurns));setMinutes(String((totalMode?Math.max(0,newSeconds-value.project.budget.max_wall_seconds):newSeconds)/60));setGoalTurns(String(totalMode?Math.max(0,newGoalTurns-(goal?.turn_limit_mode==='project'?windowUsed:goal?.max_turns??0)):newGoalTurns));setTotalMode(!totalMode);}
 async function save(resume:boolean){if(!value||inFlight.current||stale||readOnly||!valid||(!projectChanged&&!goalChanged))return;inFlight.current=true;setBusy(true);setError('');const epoch=generation.current;
  const changes={...(projectChanged?{project:{expected_revision:value.project.budget_revision??0,max_turns:newTurns,max_wall_seconds:newSeconds}}:{}),...(goalChanged&&goal?{goal:{goal_id:goal.id,expected_revision:goal.limit_revision??0,turn_limit_mode:limitMode,...(limitMode==='fixed'?{max_turns:newGoalTurns}:{})}}:{}),...(resume&&goal?{resume:{goal_id:goal.id,expected_revision:goal.revision}}:{})};
  const payload=JSON.stringify(changes);if(request.current.payload!==payload)request.current={key:requestId(),payload};
  const body:BudgetSettingsUpdate={request_key:request.current.key,...changes};
  try{const v=await formalApi<BudgetSettingsView>('/conversations/'+cid+'/budget-settings',{method:'PUT',body:JSON.stringify(body)});if(epoch!==generation.current)return;onSaved(v.project);onOpen(false);trigger.current?.focus();}
  catch(e){if(epoch!==generation.current)return;const message=e instanceof Error?e.message:String(e);setError(errors[message]||message);if(errors[message])setStale(true);}
  finally{inFlight.current=false;setBusy(false);}
 }
 const disabled=!value||busy||stale||readOnly||!valid||(!projectChanged&&!goalChanged);
 return <>
  <button ref={trigger} type="button" className="permission-trigger composer-setting-trigger" aria-label="额度设置" aria-haspopup="dialog" aria-expanded={open} onClick={()=>onOpen(true)}><ComposerSettingIcon name="budget"/><span>额度</span></button>
  {open&&<dialog ref={dialog} className="permission-dialog budget-dialog" aria-labelledby="budget-settings-title" onCancel={e=>{e.preventDefault();close();}} onClick={e=>{if(e.target===dialog.current)close();}}>
   <header><h2 id="budget-settings-title">{totalMode?'调整额度上限':'追加额度'}</h2><button type="button" className="icon-button" aria-label="关闭额度设置" disabled={busy} onClick={close}>×</button></header>
   <form className="dialog-body" onSubmit={e=>{e.preventDefault();void save(Boolean(value?.resume_available&&enough&&!running));}}><div className="budget-scroll">
    {!value&&!error&&<p role="status">正在读取额度…</p>}
    {value&&<>
     {!!value.exhausted?.filter(k=>k!=='goal_turns'||limitMode==='fixed').length&&<p role="status" className="status-text status-warning">{value.exhausted.filter(k=>k!=='goal_turns'||limitMode==='fixed').map(k=>budgetLabels[k]||k).join('、')}已用完</p>}
     <fieldset disabled={busy||readOnly||stale}><legend>项目 Agent 额度</legend><p>剩余 {Math.max(0,(value.project.budget.max_wall_seconds-(value.project.used_budget_seconds??0))/60).toFixed(1)} 分钟</p>
      {!totalMode&&<div className="budget-presets" aria-label="追加工作时间">{[15,30,60].map(n=><button type="button" key={n} aria-pressed={Number(minutes)===n} onClick={()=>setMinutes(String(n))}>+{n} 分钟</button>)}</div>}
      <div className="budget-fields"><label>{totalMode?'工作时间总上限（分钟）':'追加工作时间（分钟）'}<input type="number" required min={totalMode?1:0} max={1440} step="any" value={minutes} onChange={e=>setMinutes(e.target.value)}/></label></div>
      <p>调整后：{Number.isFinite(newSeconds)?(newSeconds/60).toFixed(1):'—'} 分钟 / {newTurns} 回合。项目内所有对话共用。</p>
     </fieldset>
     {value.exhausted?.includes('project_turns')&&<fieldset disabled={busy||readOnly||stale}><legend>项目回合已用完</legend><label>{totalMode?'项目回合总上限':'追加项目回合'}<input type="number" required min={totalMode?Math.max(1,value.project.used_turns):0} max={1000} step={1} value={turns} onChange={e=>setTurns(e.target.value)}/></label></fieldset>}
     {editableGoal&&goal&&<details open={(goal.turn_limit_mode??'fixed')==='fixed'||totalMode}><summary>目标推进方式与高级限制</summary><fieldset disabled={busy||readOnly||stale}><div className="budget-presets" role="group" aria-label="目标推进方式"><button type="button" aria-pressed={limitMode==='project'} onClick={()=>setLimitMode('project')}>共用项目额度</button><button type="button" aria-pressed={limitMode==='fixed'} onClick={()=>{setLimitMode('fixed');if(goal.turn_limit_mode==='project')setGoalTurns(String(totalMode?windowUsed+8:8));}}>单独限制回合</button></div>{limitMode==='project'?<p>有可核验进展时持续推进；项目额度不足、连续无进展或需要用户处理时暂停。</p>:<label>{totalMode?'回合总上限':'追加目标回合'}<input type="number" required min={totalMode?Math.max(1,windowUsed):0} max={1000} step={1} value={goalTurns} onChange={e=>setGoalTurns(e.target.value)}/><span className="budget-meta">{goal.turn_window?'当前审核节点':'当前目标'}已用 {windowUsed} 回合 · 调整后上限 {newGoalTurns} 回合</span></label>}</fieldset></details>}
     {value.resume_blocker&&goal&&<p>{value.resume_blocker} 可仅调整额度。</p>}
     <details><summary>计量与项目高级设置</summary>{!value.exhausted?.includes('project_turns')&&<fieldset disabled={busy||readOnly||stale}><label>{totalMode?'项目回合总上限':'追加项目回合'}<input type="number" required min={totalMode?Math.max(1,value.project.used_turns):0} max={1000} step={1} value={turns} onChange={e=>setTurns(e.target.value)}/></label></fieldset>}<p>工作时间扣除已记录的工具执行与等待时间，不代表费用或完成倒计时。训练预算独立计算。已用量和历史记录保留；调整对后续回合生效。</p><button type="button" disabled={busy} onClick={switchMode}>{totalMode?'改为追加额度':'直接设置总上限'}</button>{(value.history??[]).length>0&&<ol className="budget-history">{value.history?.map((item,i)=><li key={i}>{String(item.at).replace('T',' ').slice(0,19)} · 项目 {(item.project_after as {max_turns:number}).max_turns} 回合 / {((item.project_after as {max_wall_seconds:number}).max_wall_seconds/60).toFixed(1)} 分钟</li>)}</ol>}</details>
    </>}
    {error&&<div role="alert"><p className="status-text status-danger">{error}</p><button type="button" disabled={busy} onClick={()=>void reload()}>重新读取</button></div>}
    </div><footer><button type="button" disabled={busy} onClick={close}>取消</button><button type="button" disabled={disabled} onClick={()=>void save(false)}>仅调整额度</button>{value?.resume_available&&!running&&<button type="submit" className="primary-button" disabled={disabled||!enough}>{busy?'正在处理…':modeChanged?'应用并继续':totalMode?'调整并继续':'追加并继续'}</button>}</footer>
   </form>
  </dialog>}
 </>;
}
