import {StageDisclosure} from './StageDisclosure';
import {ManuscriptProgress} from './ManuscriptReview';
import {useResearchStage} from './ResearchStageContext';
import {useEffect,useId,useRef,useState} from 'react';
import type {ResearchStageView,StageAssign} from './generated';
import {formalApi} from './FormalStudy';
import {ComposerSelect} from './ComposerSelect';
import './stages.css';
import {statusTone} from './status';
const stages=[['data','数据准备'],['baseline','基线方案确定与基线实验'],['innovation','创新方案确认与创新实验'],['analysis','结果分析与科学审核'],['manuscript','稿件部分']] as const;
const errors:Record<string,string>={innovation_mode_required:'请选择逐个想法尝试或自主研究。',stage_switch_choice_changed:'此交接已按另一选择完成，请打开当前阶段会话。',stage_goal_not_finished:'当前目标尚未结束，请先完成任务；上下文阻塞请使用目标栏换窗。',stage_use_next_transition:'本阶段已交付，请使用“切换并继续”进入下一阶段。',manuscript_review_pending:'当前有待处理的作者审核，请先完成审核。',stage_changed:'阶段已更新，请查看最新交接。',stage_goal_changed:'目标已调整，请先完成当前交接。',stage_active_turn:'当前回合尚未结束，请稍后切换。',stage_training_not_terminal:'训练仍在运行或结果待核对，暂不能切换阶段。',stage_evidence_changed:'交接成果已变化，请先在原阶段更新交接。',stage_workflow_already_registered:'项目已关联阶段，请打开当前阶段对话。'};
const findingLabels:Record<string,string>={supported:'本批支持',not_supported:'本批不支持',inconclusive:'仍不确定',not_tested:'未执行',reviewed_existing:'已核对既有证据'};
type Report={summary?:string;decisions?:string[];limitations?:string[];open_questions?:string[];next_action?:string};
type Package={supplement_questions?:{id:string;text:string}[];supplement_findings?:{question_id:string;status:string;summary:string}[];source?:string;host_report?:Report;agent_report?:{summary?:string;decisions?:string[];limitations?:string[];open_questions?:string[];next_action?:string};verified_evidence?:{kind:string;id?:string;path?:string}[];digest?:string};
export function StagePanel({cid,readOnly,running,onNavigate,onChange,onError}:{cid:string;readOnly:boolean;running:boolean;onNavigate:(id:string)=>void;onChange:()=>void;onError:(e:unknown)=>void}){
 const {value,loaded,setValue}=useResearchStage();
 const activeStages=value?.stage_ids?.length?value.stage_ids.map(id=>[id,value.stage_labels?.[id]||stages.find(s=>s[0]===id)?.[1]||id] as const):stages;
 const stagePosition=value?.stage_position||activeStages.findIndex(s=>s[0]===value?.stage_id)+1,stageCount=value?.stage_count||activeStages.length;
 const [innovationMode,setInnovationMode]=useState<'guided'|'autonomous'|''>(''),[preferences,setPreferences]=useState('');
 const choosingAnalysis=Boolean(value?.conversation_id===cid&&value.status==='ready'&&value.stage_id==='analysis');
 const choosingInnovation=Boolean(value?.conversation_id===cid&&value.status==='ready'&&(value.next_stage_id==='innovation'||!value.next_stage_id&&!value.workflow_template&&value.stage_id==='baseline'));
 useEffect(()=>{setInnovationMode('');setPreferences('');},[cid,value?.handoff?.digest]);
 const [busy,setBusy]=useState(false),[expanded,setExpanded]=useState(false),[stage,setStage]=useState<StageAssign['stage_id']>('data');
 const inFlight=useRef(false),container=useRef<HTMLElement>(null),trigger=useRef<HTMLButtonElement>(null),contentId=useId();
 useEffect(()=>{if(!expanded)return;const outside=(e:PointerEvent)=>{if(!container.current?.contains(e.target as Node)&&!(e.target as Element)?.closest?.('[role="listbox"]'))setExpanded(false);};const key=(e:KeyboardEvent)=>{if(e.key==='Escape'){setExpanded(false);trigger.current?.focus();}};document.addEventListener('pointerdown',outside);document.addEventListener('keydown',key);return()=>{document.removeEventListener('pointerdown',outside);document.removeEventListener('keydown',key);};},[expanded]);
 useEffect(()=>{if(value?.status==='ready'&&value.stage_id!=='analysis')setExpanded(true);},[value?.revision,value?.status]);
 useEffect(()=>{const open=(event:Event)=>{if((event as CustomEvent).detail!==cid||!choosingInnovation)return;setExpanded(true);requestAnimationFrame(()=>container.current?.querySelector<HTMLInputElement>('input[type=radio]')?.focus());};window.addEventListener('pathoreason:choose-innovation-mode',open);return()=>window.removeEventListener('pathoreason:choose-innovation-mode',open);},[cid,choosingInnovation]);
 async function act(kind:'assign'|'switch'|'new-conversation'){
  if(inFlight.current||kind==='switch'&&choosingInnovation&&!innovationMode)return;inFlight.current=true;setBusy(true);
  try{const next=await formalApi<ResearchStageView>('/conversations/'+cid+'/stage'+(kind==='assign'?'':'/'+kind),{method:'POST',body:JSON.stringify(kind==='assign'?{stage_id:stage}:{expected_revision:value!.revision,...(kind==='switch'&&choosingInnovation?{innovation_mode:innovationMode,innovation_preferences:preferences}:{})})});setValue(next);onChange();if(next.conversation_id!==cid)onNavigate(next.conversation_id);}
  catch(e){const message=e instanceof Error?e.message:String(e);onError(new Error(errors[message]||message));try{setValue(await formalApi<ResearchStageView|null>('/conversations/'+cid+'/stage'));}catch{}}
  finally{setBusy(false);inFlight.current=false;}
 }
 if(!loaded)return null;
 const owner=value?.conversation_id===cid,legacyDraft=Boolean(owner&&value?.status==='completed'&&value.manuscript_review&&!value.manuscript_review.delivery_approved),reviewPending=owner&&value?.manuscript_review?.status==='awaiting_review',ready=owner&&value?.status==='ready',done=owner&&value?.status==='completed'&&!legacyDraft;
 const pack=(owner?(value?.handoff||value?.incoming_handoff):value?.incoming_handoff) as Package|undefined;
 const report=pack?.agent_report||pack?.host_report;
 return <section className={'stage-panel'+(ready?' stage-ready':'')} aria-label="研究阶段与会话交接" ref={container}>
  <button type="button" className={'stage-toggle status-'+statusTone(!value?'unknown':ready||reviewPending||legacyDraft?'pending':done?'completed':'running')} ref={trigger} aria-controls={contentId} aria-expanded={expanded} onClick={()=>setExpanded(x=>!x)}><span title={value?.stage_label}>{value?`${stagePosition}/${stageCount} · ${value.stage_label}`:'关联研究阶段'}</span><span className={'stage-state'+(!ready&&!reviewPending&&!legacyDraft&&!done&&owner?' stage-state-current':'')+' status-text status-'+statusTone(ready||reviewPending||legacyDraft?'pending':done?'completed':'running')}>{value?(ready?(choosingAnalysis?'待选择下一步':value?.supplement?.status==='ready'?'等待返回分析':'待切换会话'):reviewPending?'待作者审核':legacyDraft?'待进入作者审核':done?'阶段交付完成':owner?'当前阶段':'其他会话正在推进'):''}</span><svg className="stage-chevron" data-expanded={expanded} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="m7 10 5 5 5-5"/></svg></button>
  {ready&&<div className="stage-reminder" role="status"><span>{choosingAnalysis?'分析已交付 · 选择补充实验或起草':`本阶段已交付 · 下一阶段：${value!.next_stage_label}`}</span>{!readOnly&&<button type="button" className={choosingInnovation?'outline-button':'primary-button'} disabled={busy||running} onClick={()=>choosingAnalysis?window.dispatchEvent(new CustomEvent('pathoreason:open-supplement',{detail:{cid}})):choosingInnovation?setExpanded(true):act('switch')}>{busy?'正在交接…':choosingAnalysis?'选择下一步':choosingInnovation?'选择研究方式':value?.supplement?.status==='ready'?'返回结果分析':'切换并继续'}</button>}</div>}
  {expanded&&<div className="stage-content" id={contentId}>
   <div className="stage-content-scroll" role="region" aria-label="阶段交接内容" tabIndex={0}>
   {ready&&<p className="stage-next">{choosingAnalysis?'可补充实验后返回分析，或基于现有证据起草。':`本阶段已交付 · 下一阶段：${value!.next_stage_label}`}</p>}
   {choosingInnovation&&<div className="stage-innovation-entry">
    <fieldset disabled={busy||running||readOnly}><legend>创新阶段如何推进</legend>
     {([['guided','逐个想法尝试','先选一个想法，完成实验与分析后，再决定下一步。'],['autonomous','自主研究','设置基线、总时长与目标后，在委托范围内连续探索和比较。']] as const).map(([id,title,description])=><label key={id} className={'stage-mode-option'+(innovationMode===id?' selected':'')}><input type="radio" name={'innovation-mode-'+cid} value={id} checked={innovationMode===id} onChange={()=>setInnovationMode(id)}/><span><strong>{title}</strong><span>{description}</span></span></label>)}
     <label className="stage-mode-preferences">研究偏好（可选）<textarea maxLength={4000} value={preferences} onChange={e=>setPreferences(e.target.value)} placeholder="例如：优先研究跨切片稳定性，保留现有数据划分"/></label>
    </fieldset>
    {!readOnly&&<button type="button" className="primary-button" disabled={busy||running||!innovationMode} onClick={()=>act('switch')}>{busy?'正在交接…':innovationMode==='guided'?'交接并逐个尝试':innovationMode==='autonomous'?'交接并设置自主研究':'选择研究方式后交接'}</button>}
   </div>}

   {!value?<div className="stage-empty"><p>选择当前所处环节。历史环节不会被自动标为完成。</p>{!readOnly&&<div className="stage-setup"><ComposerSelect label="当前研究阶段" variant="form" value={stage||'data'} options={stages.map(([value,label])=>({value,label}))} onChange={v=>setStage(v as StageAssign['stage_id'])}/><button className="primary-button" disabled={busy||running} onClick={()=>act('assign')}>关联当前会话</button></div>}</div>:<>
    {owner&&!readOnly&&value.can_open_conversation&&<div className="stage-entry"><button className="primary-button" disabled={busy||running} onClick={()=>act('new-conversation')}>{busy?'正在交接…':value.stage_id==='manuscript'?'新建稿件对话并交接':'新建本阶段对话并交接'}</button><p>带入已有成果与摘要，保留原会话和额度。新建时不启动 Agent。</p></div>}
    {owner&&value.manuscript_review&&<ManuscriptProgress value={value.manuscript_review as unknown as import('./ManuscriptReview').ManuscriptView} onLocate={()=>{setExpanded(false);window.dispatchEvent(new CustomEvent('pathoreason:open-manuscript-review',{detail:cid}));}}/>}
    {!owner&&<button className="outline-button" onClick={()=>onNavigate(value.conversation_id)}>打开当前阶段会话</button>}
    {legacyDraft&&<p className="stage-status-note">历史初稿已交付；作者审核尚未完成。</p>}
    {done&&<p className="stage-status-note">当前研究流程已交付；科学审核、作者确认及对外发布权限仍分别记录。</p>}
    <div className="stage-support">
     {pack&&<StageDisclosure title={legacyDraft?'历史初稿交接':ready||done?'交接内容':'本会话接收的上下文'} meta={`${pack.verified_evidence?.length||0} 项成果`} defaultOpen={ready}>
      {report?.summary&&<p className="stage-handoff-summary">{report.summary}</p>}
      <div className="stage-handoff-sections">{[['已确认决定',report?.decisions],['局限与审核边界',report?.limitations],['待解决问题',report?.open_questions]].map(([title,items])=>Array.isArray(items)&&items.length>0?<section className="stage-handoff-section" key={String(title)}><h4>{String(title)}</h4><ul>{items.map((s:string,i:number)=><li key={i}>{s}</li>)}</ul></section>:null)}</div>
      {report?.next_action&&<section className="stage-handoff-next"><h4>下一步</h4><p>{report.next_action}</p></section>}
      <p className="stage-footnote">保留原目标、授权边界和已用额度。</p>
     </StageDisclosure>}
     {pack?.supplement_findings&&pack.supplement_findings.length>0&&<StageDisclosure title="补充问题与结果" meta={`${pack.supplement_findings.length} 项`}><ul className="stage-supplement-results">{pack.supplement_findings.map(f=><li key={f.question_id}><strong>{pack.supplement_questions?.find(q=>q.id===f.question_id)?.text||f.question_id}</strong><p>{findingLabels[f.status]||f.status}：{f.summary}</p></li>)}</ul><p className="stage-footnote">以上为本批记录的判读，科学审核仍独立进行。</p></StageDisclosure>}
     <StageDisclosure title="研究阶段" meta={`${stagePosition}/${stageCount}`} defaultOpen={value.stage_id!=='manuscript'}><ol className="stage-steps">{activeStages.map(([id,label],i)=><li key={id} aria-current={value.stage_id===id?'step':undefined}><span>{i+1}</span><span className="stage-step-label">{value.stage_id===id?value.stage_label:label}</span>{value.stage_id===id&&<strong>当前</strong>}</li>)}</ol></StageDisclosure>
     {(value.history||[]).length>0&&<StageDisclosure title="阶段交接记录" meta={`${(value.history||[]).length} 条`}><ul className="stage-history-list">{(value.history||[]).map((h,i)=><li key={i}><button className="text-link" onClick={()=>onNavigate(String(h.conversation_id))}>{stages.find(s=>s[0]===h.stage_id)?.[1]||String(h.stage_id)} · {h.kind==='revision_requested'?'补充修订':'历史会话'}</button></li>)}</ul></StageDisclosure>}
    </div>
   </>}
   </div>
  </div>}
 </section>;
}
