import {useEffect,useRef,useState} from 'react';
import type {LoopView} from './generated';
import {requestId} from './requestId';
import {advanceResearch,nextStepErrors} from './researchAdvance';
import './research-next-step.css';

export function ResearchNextStep({cid,value,readOnly,running,onNavigate,onChange,onExplore,onInspect,onDismiss}:{cid:string;value?:LoopView;readOnly:boolean;running:boolean;onNavigate:(cid:string)=>void;onChange:()=>void;onExplore:()=>void;onInspect:()=>void;onDismiss?:()=>void}){
 const key='research-next-step:'+cid+':'+value?.id+':'+value?.max_seconds;
 const [deferred,setDeferred]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const lock=useRef(false),retry=useRef({signature:'',key:''}),generation=useRef(0);
 useEffect(()=>{generation.current++;setBusy(false);setError('');try{setDeferred(localStorage.getItem(key)==='deferred');}catch{setDeferred(false);}return()=>{generation.current++;};},[key]);
 function reveal(){setDeferred(false);try{localStorage.removeItem(key);}catch{}}
 useEffect(()=>{function open(e:Event){if((e as CustomEvent).detail===cid){reveal();requestAnimationFrame(()=>document.getElementById('research-next-step-'+cid)?.focus());}}window.addEventListener('pathoreason:open-research-next-step',open);return()=>window.removeEventListener('pathoreason:open-research-next-step',open);},[cid,key]);
 const info=value?.next_step;
 if(!value||!info)return null;
 async function advance(){
  if(!value||!info?.can_advance||lock.current||readOnly||running)return;
  lock.current=true;setBusy(true);setError('');const epoch=generation.current;
  const signature=JSON.stringify([value.id,value.revision,info.workflow_revision,info.goal_revision]);
  if(retry.current.signature!==signature)retry.current={signature,key:requestId()};
  try{const stage=await advanceResearch(cid,value,retry.current.key);if(epoch!==generation.current)return;reveal();onChange();onNavigate(stage.conversation_id);}
  catch(e){if(epoch===generation.current){const message=e instanceof Error?e.message:String(e);setError(nextStepErrors[message]||message);onChange();}}
  finally{lock.current=false;if(epoch===generation.current)setBusy(false);}
 }
 return <section className={'research-next-step'+(deferred?' is-deferred':'')} aria-label="本轮研究与下一步" id={'research-next-step-'+cid} tabIndex={-1}>
  {deferred?<div className="research-next-step-compact"><span>本轮探索已结束，成果已保留</span><button type="button" onClick={reveal}>查看下一步</button></div>:<>
   <div className="research-next-step-title"><strong>本轮探索已结束</strong><span>{value.state==='time_exhausted'?'时间预算已用完':value.state==='target_met'?'已达到设定目标':'已有结果已保留'}</span></div>
   <p>已复盘 {info.reviewed_rounds} 轮 · 已完成 {info.completed_fit_units} 个拟合单元{info.unreviewed_experiments>0?` · ${info.unreviewed_experiments} 项实验待分析`:''}</p>
   <p>负结果与待验证问题一并交接。</p>
   {!info.can_advance&&<div><p role="status">{nextStepErrors[info.blocker||'']||'请先核对当前任务与实验记录。'}</p><button type="button" className="outline-button" onClick={onInspect}>核对执行记录</button></div>}
   {(value.project_allowance?.remaining_agent_seconds===0||value.project_allowance?.remaining_turns===0)&&<p>交接可使用已有回执完成；分析任务需先补充项目额度。</p>}
   <div className="research-next-step-actions">
    <button type="button" className="primary-button" disabled={busy||readOnly||running||!info.can_advance} onClick={()=>void advance()}>{busy?'正在核对并交接…':'整理成果并进入分析'}</button>
    {value.state==='time_exhausted'&&<button type="button" className="outline-button" aria-label="追加时间继续探索" disabled={busy||readOnly||running} onClick={onExplore}>继续探索</button>}
    <button type="button" className="research-next-step-later" disabled={busy} onClick={()=>{setDeferred(true);try{localStorage.setItem(key,'deferred');}catch{}onDismiss?.();}}>稍后决定</button>
   </div>
   <p className="research-next-step-scope">分析沿用项目额度；交接不新增实验。</p>
   {error&&<p role="alert" className="status-text status-danger">{error}</p>}
  </>}
 </section>;
}
