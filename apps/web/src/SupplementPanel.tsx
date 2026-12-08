import {useEffect,useRef,useState} from 'react';
import {useResearchStage} from './ResearchStageContext';
import {formalApi} from './FormalStudy';
import {requestId} from './requestId';
import type {GoalView,ResearchStageView,SupplementStart,SupplementReturn} from './generated';
import {supplementRequest,supplementErrors} from './supplementActions';
import './supplement.css';

export function SupplementPanel({cid,goal,readOnly,running,onNavigate,onChange,onPlan,onRecord,onError,onDismiss}:{cid:string;goal:GoalView|null;readOnly:boolean;running:boolean;onNavigate:(cid:string)=>void;onChange:()=>void;onPlan:()=>void;onRecord:()=>void;onError:(e:unknown)=>void;onDismiss:()=>void}){
 const {value:stage,setValue}=useResearchStage();
 const [form,setForm]=useState(false),[selected,setSelected]=useState<string[]>([]),[text,setText]=useState(''),[notes,setNotes]=useState(''),[deferred,setDeferred]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const lock=useRef(false),retry=useRef({signature:'',key:''}),observed=useRef(''),epoch=useRef(0),heading=useRef<HTMLElement>(null);
 const b=stage?.supplement,owner=stage?.conversation_id===cid,analysis=owner&&stage.stage_id==='analysis'&&stage.status==='ready',batch=owner&&stage?.stage_id==='innovation'&&b&&b.status!=='returned';
 const preference='supplement-choice:'+cid+':'+String(stage?.handoff?.digest||'');
 useEffect(()=>{epoch.current++;setSelected([]);setText('');setNotes('');setForm(false);setError('');setBusy(false);observed.current='';},[cid]);
 useEffect(()=>{try{setDeferred(localStorage.getItem(preference)==='later');}catch{setDeferred(false);}},[preference]);
 function reveal(planning=false){setDeferred(false);setForm(planning);try{localStorage.removeItem(preference);}catch{}if(!planning)requestAnimationFrame(()=>heading.current?.focus());}
 useEffect(()=>{if(!form||!analysis)return;const frame=requestAnimationFrame(()=>heading.current?.querySelector<HTMLInputElement|HTMLTextAreaElement>('input,textarea')?.focus());return()=>cancelAnimationFrame(frame);},[form,analysis]);
 useEffect(()=>{const open=(e:Event)=>{const detail=(e as CustomEvent).detail;if(detail?.cid===cid){if(typeof detail.text==='string')setText(old=>old||detail.text);reveal(Boolean(detail.planning));}};window.addEventListener('pathoreason:open-supplement',open);return()=>window.removeEventListener('pathoreason:open-supplement',open);},[cid,preference]);
 useEffect(()=>{if(!b)return;if(owner&&b.status!=='returned')observed.current=b.id;
  if(observed.current===b.id&&stage?.conversation_id!==cid)onNavigate(stage!.conversation_id);
 },[cid,owner,b?.id,b?.status,stage?.conversation_id]);
 useEffect(()=>{if(b&&observed.current===b.id&&goal?.continued_in)
  window.dispatchEvent(new CustomEvent('pathoreason:stage-changed',{detail:cid}));
 },[cid,b?.id,goal?.continued_in]);
 if(!analysis&&!batch)return null;
 const options=stage?.supplement_questions||[],chosen=selected.filter(id=>options.some(q=>q.id===id));
 async function act(action:'start'|'draft'|'return'){
  if(!stage||lock.current||readOnly||running||!goal)return;lock.current=true;setBusy(true);setError('');const generation=epoch.current;
  const fields=action==='start'?{question_ids:chosen,question_text:text.trim(),notes:notes.trim()}:{};
  const signature=JSON.stringify([action,cid,stage.revision,goal.revision,fields]);
  if(retry.current.signature!==signature)retry.current={signature,key:requestId()};
  try{
   let next:ResearchStageView;
   if(action==='draft')next=await formalApi('/conversations/'+cid+'/stage/switch',{method:'POST',body:JSON.stringify({expected_revision:stage.revision})});
   else{const base={request_key:retry.current.key,expected_revision:stage.revision,expected_goal_revision:goal.revision};
    next=action==='start'?await supplementRequest(cid,'start',{...base,...fields} as SupplementStart):await supplementRequest(cid,'return',base as SupplementReturn,b?.id);
   }
   if(generation!==epoch.current)return;setValue(next);onChange();if(next.conversation_id!==cid)onNavigate(next.conversation_id);
  }catch(e){if(generation!==epoch.current)return;const message=e instanceof Error?e.message:String(e);setError(supplementErrors[message]||message);
   try{const current=await formalApi<ResearchStageView>('/conversations/'+cid+'/stage');setValue(current);if(current.conversation_id!==cid)onError(new Error(supplementErrors[message]||message));}catch{}onChange();
  }finally{lock.current=false;if(generation===epoch.current)setBusy(false);}
 }
 return <section className={'supplement-panel'+(deferred&&analysis?' is-deferred':'')} aria-label={analysis?'分析交付与下一步':'补充实验与返回分析'} tabIndex={-1} ref={heading}>
  {analysis&&deferred?<div className="supplement-heading"><span>分析已交付，下一步选择已保留</span><button type="button" onClick={()=>reveal()}>查看下一步</button></div>:analysis?<>
   <div className="supplement-heading"><strong>结果分析已交付</strong><span>版本 {stage.analysis_version||1}</span></div>
   {!form?<><p>可针对证据缺口补充实验，或基于现有证据起草。</p><div className="supplement-actions"><button type="button" className="outline-button" disabled={busy||readOnly||running} onClick={()=>reveal(true)}>规划补充实验</button><button type="button" className="outline-button" disabled={busy||readOnly||running||!goal} onClick={()=>void act('draft')}>基于现有证据起草</button><button type="button" className="supplement-later" onClick={()=>{setDeferred(true);try{localStorage.setItem(preference,'later');}catch{}onDismiss();}}>稍后决定</button></div></>:<form onSubmit={e=>{e.preventDefault();void act('start');}}>
    {options.length>0&&<fieldset disabled={busy||readOnly||running}><legend>选择本批需要回答的问题</legend>{options.map(q=><label className="supplement-question" key={q.id}><input type="checkbox" checked={chosen.includes(q.id)} onChange={e=>{const checked=e.currentTarget.checked;setSelected(old=>checked?(old.includes(q.id)?old:[...old,q.id]):old.filter(id=>id!==q.id));}}/><span>{q.text}</span></label>)}</fieldset>}
    <label>其他问题（可选）<textarea maxLength={2000} value={text} disabled={busy||readOnly||running} onChange={e=>setText(e.target.value)} placeholder="也可以只填写一个新的补充问题"/></label>
    <label>补充要求（可选）<textarea maxLength={2000} value={notes} disabled={busy||readOnly||running} onChange={e=>setNotes(e.target.value)} placeholder="例如：优先做最小判别对照，暂不扩大数据范围"/></label>
    <p>规划使用项目额度；训练方案和预算审阅后启动。完成后自动返回分析，保留原版本。</p>
    <div className="supplement-actions"><button type="submit" className="primary-button" disabled={busy||readOnly||running||!goal||!chosen.length&&!text.trim()}>{busy?'正在交接…':'交接并规划补充实验'}</button><button type="button" disabled={busy} onClick={()=>setForm(false)}>返回选择</button></div>
   </form>}
  </>:b&&<>
   <div className="supplement-heading"><strong>补充实验 · 第 {b.number} 批</strong><span>来源分析 v{b.analysis_version}</span></div>
   <p>已登记 {b.experiments} 项方案 · 完成 {b.completed_fit_units} 个正式拟合单元</p>
   <details><summary>本批问题与返回规则</summary><ul>{b.questions.map(q=><li key={q.id}>{q.text}</li>)}</ul><p>逐项保存结果或未执行说明；本批交付后自动返回分析。负结果同样保留，已有预算与授权边界继续生效。</p></details>
   {b.return_blocker&&<p role="status">{supplementErrors[b.return_blocker]||b.return_blocker}</p>}
   <div className="supplement-actions"><button type="button" className="outline-button" onClick={onPlan}>查看训练方案</button><button type="button" className="outline-button" disabled={busy||readOnly||running||!goal||!b.can_return} onClick={()=>void act('return')}>{busy?'正在返回…':'结束本批并返回分析'}</button>{b.return_blocker&&<button type="button" onClick={onRecord}>核对执行记录</button>}</div>
   {running&&<p>当前回合结束后可返回；已有训练需先完成或核对执行状态。</p>}
  </>}
  {error&&<p role="alert" className="status-text status-danger">{error}</p>}
 </section>;
}
