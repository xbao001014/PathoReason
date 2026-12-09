import {requestId} from './requestId';
import {StageDisclosure} from './StageDisclosure';
import {useEffect,useRef,useState} from 'react';
import {formalApi} from './FormalStudy';
import {ComposerSelect} from './ComposerSelect';
import './manuscript-review.css';
import {authorFeedback,manuscriptDecisions} from './manuscriptDecision';
type Material={role:string;label:string;artifact_id:string;sha256:string};
type Issue={id:string;finding:string;location:string;blocking:boolean;resolved:boolean};
type Packet={id:string;digest:string;materials:Material[];request:{gate:string;summary:string;changes?:string[];key_findings?:string[];key_limitations?:string[];issues:Issue[];author_questions:string[];audit_status:string}};
export type ManuscriptView={revision:number;goal_state?:string|null;index:number;status:string;gate:string;label:string;next_work:string;pending:Packet|null;gates:{id:string;label:string;status:string}[];history:{event:string;action?:string;comment?:string;issues?:{issue_id:string;decision:string;rationale:string}[];at:string;target_gate?:string;question_response?:{questions:string[];answer:string;confirmed_with_plan:boolean};packet?:Packet|null}[];author_content_approved:boolean;delivery_approved:boolean};
export const reviewErrors:Record<string,string>={manuscript_snapshot_changed:'审核存档校验失败，请保留现场并核查存储；不能沿用旧批准。',manuscript_review_changed:'审核版本已更新，请查看最新材料。',manuscript_active_turn:'Agent 回合尚未结束，请稍后提交审核。',manuscript_evidence_changed:'被审阅的原材料已变化，请退回相应节点重新审核。',manuscript_unresolved_blockers:'仍有未解决的完整性阻塞，请先退回修改。',manuscript_author_facts_required:'请答复当前问题；方案阶段可随答复一起确认，后续稿件需先更新材料。',manuscript_answer_confirmation_wrong_gate:'当前节点需要先更新材料，请提交反馈后审阅新版本。',manuscript_written_confirmation_required:'请明确确认当前版本的科学内容或交付文件。',manuscript_each_issue_requires_decision:'请为每条审稿意见选择裁定；接受建议无需填写说明。',manuscript_issue_rationale_required:'请为调整后接受、不采纳或暂缓处理补充说明。',manuscript_feedback_required:'请填写修改要求或补充事实。',manuscript_reopen_reason_required:'请填写返工原因。',manuscript_no_pending_review:'当前没有可批准的稿件版本。',manuscript_goal_changed:'稿件目标已变化，请由 Agent 重新提交当前审核。'};
const decisions=[{value:'',label:'选择裁定'},{value:'accept',label:'接受建议'},{value:'modify',label:'调整后接受'},{value:'reject',label:'不采纳'},{value:'defer',label:'暂缓处理'}];
const rationaleLabels:Record<string,string>={accept:'补充说明（选填）',modify:'调整要求（必填）',reject:'不采纳原因（必填）',defer:'待确认事项或处理条件（必填）'};
const rationaleHints:Record<string,string>={accept:'如有需要，可补充执行细节。',modify:'说明希望如何调整，Agent 将按你的要求修订。',reject:'说明不采纳这条建议的原因。',defer:'说明需要先确认什么，或满足什么条件后再处理。'};
const actionLabels:Record<string,string>={approve:'已确认',revise:'退回修改',clarify:'补充事实',reopen:'重新审核'};
export function ManuscriptReview({cid,value,readOnly,running,onUpdate,onError}:{cid:string;value:ManuscriptView;readOnly:boolean;running:boolean;onUpdate:(v:ManuscriptView)=>void;onError:(e:unknown)=>void}){
 const packet=value.pending,issues=packet?.request.issues||[],questions=packet?.request.author_questions||[],changes=packet?.request.changes||[],findings=packet?.request.key_findings||[],limitations=packet?.request.key_limitations||[];
 const scope=[cid,value.revision,value.gate,packet?.id,packet?.digest].join(':');
 const [draftScope,setDraftScope]=useState(scope),[comment,setComment]=useState(''),[answers,setAnswers]=useState<Record<number,string>>({}),[mode,setMode]=useState<'confirm'|'revise'>('confirm'),[ack,setAck]=useState(false),[busy,setBusy]=useState(false),[reopenReason,setReopenReason]=useState(''),[target,setTarget]=useState(value.gate),[choices,setChoices]=useState<Record<string,{decision:string;rationale:string}>>({});
 const pending=useRef(new Set<string>()),retry=useRef<{signature:string;key:string}>(),scopeRef=useRef(scope),mounted=useRef(true),commentInput=useRef<HTMLTextAreaElement>(null),questionBlock=useRef<HTMLDivElement>(null),modifyButton=useRef<HTMLButtonElement>(null);scopeRef.current=scope;
 useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;};},[]);
 useEffect(()=>{setComment('');setReopenReason('');setAnswers({});setMode('confirm');setAck(false);setChoices({});setTarget(value.gate);setDraftScope(scope);setBusy(pending.current.has(scope));retry.current=undefined;},[scope]);
 const formCurrent=draftScope===scope,blocked=issues.some(i=>i.blocking&&!i.resolved)||packet?.request.audit_status==='blocked',written=['scientific','delivery'].includes(value.gate),decision=manuscriptDecisions[value.gate];
 const locked=busy||running||!formCurrent;
 const affirm=value.gate==='scientific'?'我已审阅本版修订稿及核验材料，确认科学内容并允许冻结排版；不代表伦理批准、独立外部评审或投稿授权。':'我已审阅本版 PDF、图表及交付清单，确认交付文件；不授权投稿或对外发布。';
 const answerWithPlan=value.gate==='blueprint'&&questions.length>0;
 const answered=questions.filter((_,i)=>formCurrent&&answers[i]?.trim()).length;
 const needsAnswers=questions.length>0&&(!answerWithPlan||answered<questions.length);
 const undecided=issues.filter(i=>!formCurrent||!choices[i.id]?.decision).length;
 const needsRationale=issues.filter(i=>formCurrent&&choices[i.id]?.decision&&choices[i.id].decision!=='accept'&&!choices[i.id].rationale.trim()).length;
 const feedback=formCurrent?authorFeedback(questions,answers,comment):'';
 const editing=mode==='revise'||blocked;
 const primaryAction=editing?'revise':questions.length>0&&!answerWithPlan?'clarify':'approve';
 const tooLong=feedback.length+(primaryAction==='approve'&&written?affirm.length+1:0)>8000;
 const canApprove=Boolean(packet&&decision)&&formCurrent&&!blocked&&!needsAnswers&&!tooLong&&(!written||ack)&&(value.gate!=='review'||undecided===0&&needsRationale===0);
 const canSubmit=Boolean(packet&&decision)&&(primaryAction==='approve'?canApprove:primaryAction==='revise'?Boolean(comment.trim())&&!tooLong:Boolean(feedback.trim())&&!tooLong);
 const disabledReason=running?'Agent 正在执行，结束后即可提交。':!formCurrent?'正在读取当前审核版本。':tooLong?'答复与意见合计超过 8000 字，请精简后提交。':editing?(!comment.trim()?'请写明需要修改的内容，Agent 会更新材料后重新提交审核。':'提交后退回本节点修改，当前版本保留。'):needsAnswers?(answerWithPlan?`还需答复 ${questions.length-answered} 项；答复会随方案一起确认。`:'当前有待答问题。先提交答复，Agent 更新材料后再确认本版。'):written&&!ack?'请先勾选对本版内容的明确确认。':value.gate==='review'&&undecided?`还有 ${undecided} 条意见未裁定，可逐条选择或批量接受。`:value.gate==='review'&&needsRationale?`还有 ${needsRationale} 条意见需要补充调整要求、原因或处理条件。`:'';
 async function act(action:'approve'|'revise'|'clarify'|'reopen'){
  const submittedScope=scope;
  if(pending.current.has(scope)||!formCurrent||readOnly||running||(action==='approve'&&!canApprove))return;
  if(action!=='approve'&&!(action==='clarify'?feedback.trim():action==='reopen'?reopenReason.trim():comment.trim())){onError(new Error('请填写修改要求、补充事实或返工原因。'));return;}
  const note=action==='reopen'?reopenReason.trim():feedback;
  const text=action==='approve'&&written?affirm+(note?'\n'+note:''):note;
  if(text.length>8000){onError(new Error('答复与意见合计最多 8000 字，请精简后提交。'));return;}
  const payload={expected_revision:value.revision,action,...(action==='approve'&&answerWithPlan?{confirm_answers:true}:{}),comment:text,issues:action==='approve'&&value.gate==='review'?issues.map(i=>({issue_id:i.id,decision:choices[i.id].decision,rationale:choices[i.id].rationale.trim()})):[],...(action==='reopen'?{target_gate:target}:{})};
  const signature=JSON.stringify(payload);if(!retry.current||retry.current.signature!==signature)retry.current={signature,key:requestId()};
  pending.current.add(scope);setBusy(true);
  try{const result=await formalApi<ManuscriptView>('/conversations/'+cid+'/manuscript-review',{method:'POST',body:JSON.stringify({...payload,request_key:retry.current.key})});if(!mounted.current||scopeRef.current!==submittedScope)return;retry.current=undefined;onUpdate(result);}
  catch(e){if(!mounted.current||scopeRef.current!==submittedScope)return;const msg=e instanceof Error?e.message:String(e);onError(new Error(reviewErrors[msg]||msg));try{const latest=await formalApi<ManuscriptView>('/conversations/'+cid+'/manuscript-review');if(mounted.current&&scopeRef.current===submittedScope)onUpdate(latest);}catch{}}
  finally{pending.current.delete(submittedScope);if(mounted.current&&scopeRef.current===submittedScope)setBusy(false);}
 }
 function locateAnswer(){
  const remaining=questions.findIndex((_,i)=>!answers[i]?.trim());
  const input=questionBlock.current?.querySelectorAll<HTMLTextAreaElement>('textarea')[remaining<0?0:remaining];
  input?.scrollIntoView({block:'center',inline:'nearest'});input?.focus({preventScroll:true});
 }
 function editMode(next:'confirm'|'revise'){
  setMode(next);requestAnimationFrame(()=>{if(next==='revise')commentInput.current?.focus();else modifyButton.current?.focus();});
 }
 function acceptUndecided(){
  if(locked||readOnly||blocked)return;
  setChoices(current=>{const next={...current};for(const issue of issues)if(!next[issue.id]?.decision)next[issue.id]={decision:'accept',rationale:next[issue.id]?.rationale||''};return next;});
 }
 function rationale(i:Issue){if(!formCurrent)return null;const choice=choices[i.id];if(!choice?.decision)return null;
  const field=<label>{rationaleLabels[choice.decision]}<textarea aria-label={rationaleLabels[choice.decision]+' '+i.id} aria-required={choice.decision!=='accept'} disabled={locked} maxLength={1200} value={choice.rationale} placeholder={rationaleHints[choice.decision]} onChange={e=>setChoices(c=>({...c,[i.id]:{decision:c[i.id]?.decision||'',rationale:e.target.value}}))}/></label>;
  return choice.decision==='accept'?<details className="manuscript-optional-note"><summary>补充说明（选填）{choice.rationale.trim()?' · 已填写':''}</summary>{field}</details>:field;
 }
 function materials(p:Packet){return <ul className="manuscript-materials">{p.materials.map((m,i)=><li key={i}><a href={'/api/v2/conversations/'+cid+'/manuscript-review/'+p.id+'/materials/'+m.artifact_id} target="_blank" rel="noreferrer">{m.label} ↗</a></li>)}</ul>;}
 return <section className="manuscript-review" aria-label="稿件作者审核">
  <div className="manuscript-heading"><div><h3>{value.index===5?'交付文件已确认':value.label}</h3></div><span className="manuscript-step-count">{Math.min(value.index+1,5)}<span> / 5</span></span></div>
  <div className="manuscript-current">
  {packet&&<div className="manuscript-decision" aria-label="本次审核决定"><span className="manuscript-decision-eyebrow">当前需要你确认</span><h4>{blocked?'当前版本需先修复，暂不能确认':decision?.question||'请核对当前审核材料'}</h4><p>{decision?.scope}</p><p className="manuscript-next-action">{blocked?(value.gate==='review'?'提交修改要求后退回初稿修复，修复后重新审阅。':'提交具体修改要求后，Agent 会更新材料并重新提交本节点。'):decision?.next}</p>{questions.length>0&&!readOnly&&!editing&&<button type="button" className="text-link manuscript-question-jump" disabled={locked} onClick={locateAnswer}>{answered<questions.length?`答复 ${questions.length-answered} 项问题`:'查看已填写的答复'}</button>}</div>}
  {value.goal_state==='paused'&&<p role="status">目标已暂停。可以保存审核决定；之后需在目标栏恢复执行。</p>}
  {value.goal_state==='completed'&&value.index<5&&<p>审核材料尚待准备，请在对话中发起稿件准备任务。</p>}
  {packet?<>
   {blocked&&<p className="status-text status-warning" role="status">完整性检查仍有阻塞，先处理后再审核。</p>}
   <section className="manuscript-proposal" aria-label="本版方案摘要"><h4>{value.gate==='blueprint'?'本版方案':'本版审核摘要'}</h4><p>{packet.request.summary}</p></section>
   {(changes.length>0||findings.length>0||limitations.length>0)&&<StageDisclosure title="本版变化与结论依据" meta={`${changes.length+findings.length+limitations.length} 项`}><div className="manuscript-overview">
    {changes.length>0&&<section><h4>本版变化</h4><ul>{changes.map((item,i)=><li key={i}>{item}</li>)}</ul></section>}
    {(findings.length>0||limitations.length>0)&&<section><h4>关键结论与限制</h4><ul>{findings.map((item,i)=><li key={'finding-'+i}>{item}</li>)}{limitations.map((item,i)=><li key={'limitation-'+i}><strong>限制：</strong>{item}</li>)}</ul></section>}
   </div></StageDisclosure>}
   {questions.length>0&&<div className="manuscript-required" aria-label="逐项答复" ref={questionBlock}><div className="manuscript-question-heading"><h4>{answerWithPlan?'确认方案前，请答复以下问题':'请先补充以下信息'}</h4>{!readOnly&&<span role="status">已答 {answered} / {questions.length} 项</span>}</div><p className="manuscript-question-help">{answerWithPlan?'写明每项的选择或具体安排，点击确认时会与本版方案一起保存。':'答复后先由 Agent 更新材料，再提交新版本供你审核。'}</p>{questions.map((q,i)=><label className="manuscript-question" key={i}><span id={'manuscript-question-'+cid+'-'+i}>{i+1}. {q}</span>{!readOnly&&<textarea aria-label={`第 ${i+1} 项答复`} aria-describedby={'manuscript-question-'+cid+'-'+i} aria-required={answerWithPlan} disabled={locked} maxLength={4000} value={formCurrent?answers[i]||'':''} placeholder="写明你的选择、具体安排，或说明需要核实的事实。" onChange={e=>setAnswers(old=>({...old,[i]:e.target.value}))}/>}</label>)}</div>}

   {value.gate==='review'&&issues.length>0&&<div className="manuscript-adjudication-summary"><p>接受建议后，Agent 将按该意见修订，无需填写理由。其他裁定请补充具体说明。</p><div className="manuscript-adjudication-actions"><span role="status">已选择 {issues.length-undecided} / {issues.length} 条{needsRationale>0?` · ${needsRationale} 条待补充说明`:''}</span>{!readOnly&&<button type="button" disabled={locked||blocked||undecided===0} onClick={acceptUndecided}>将未裁定项全部设为接受</button>}</div><p className="manuscript-submit-hint">批量选择保留已有裁定；检查后点击“提交裁定，修订稿件”统一提交。</p></div>}
   {(value.gate==='review'||blocked)&&issues.length>0&&<div className="manuscript-issues">{issues.map(i=><div key={i.id} className="manuscript-issue"><strong>{i.id}{i.blocking&&!i.resolved?' · 阻塞':''}</strong><p>{i.finding}</p>{i.location&&<small>{i.location}</small>}{value.gate==='review'&&!readOnly&&<><ComposerSelect label={'裁定 '+i.id} variant="form" value={formCurrent?choices[i.id]?.decision||'':''} options={decisions} disabled={locked} onChange={decision=>setChoices(c=>({...c,[i.id]:{rationale:c[i.id]?.rationale||'',decision}}))}/>{rationale(i)}</>}</div>)}</div>}
   {!readOnly&&<>
    {written&&primaryAction==='approve'&&<label className="manuscript-attestation"><input type="checkbox" checked={formCurrent&&ack} disabled={locked} onChange={e=>setAck(e.target.checked)}/><span>{affirm}</span></label>}
    {editing?<div className="manuscript-feedback-editor"><h4>{blocked?'先修复当前版本的问题':'写下需要修改的内容'}</h4><p>Agent 会按意见更新材料并重新提交本节点审核。</p><label>修改要求（必填）<textarea ref={commentInput} aria-label="稿件修改要求" disabled={locked} maxLength={8000} value={formCurrent?comment:''} onChange={e=>setComment(e.target.value)} placeholder="说明希望改哪里、如何调整；原有版本与意见会保留。"/></label>{!blocked&&<button type="button" className="text-link" disabled={locked} onClick={()=>editMode('confirm')}>返回确认本版</button>}</div>:<StageDisclosure title="补充说明（选填）" meta={comment.trim()?'已填写':undefined}><label>补充说明<textarea aria-label="稿件补充说明" disabled={locked} maxLength={8000} value={formCurrent?comment:''} onChange={e=>setComment(e.target.value)} placeholder="补充执行细节或背景；需要重做方案时请选择“提出修改意见”。"/></label></StageDisclosure>}
    {disabledReason&&<p className="manuscript-submit-hint" id={'manuscript-hint-'+cid} role="status">{disabledReason}</p>}
    <div className="manuscript-actions"><button className="primary-button" aria-describedby={disabledReason?'manuscript-hint-'+cid:undefined} disabled={locked||!canSubmit} onClick={()=>act(primaryAction)}>{busy?'正在保存…':primaryAction==='revise'?(value.gate==='review'&&blocked?'退回初稿，修复问题':decision?.revise||'提交修改意见'):primaryAction==='clarify'?'提交答复，更新材料':decision?.approve||'确认并继续'}</button>{!editing&&<button ref={modifyButton} type="button" disabled={locked} onClick={()=>editMode('revise')}>提出修改意见</button>}</div>
   </>}

  </>:<p>{value.index===5?'Agent 可登记交接；投稿仍需另行授权。':value.next_work}</p>}
  </div>
  <div className="manuscript-secondary">{packet&&<StageDisclosure title="查看审核材料" meta={`${packet.materials.length} 项`} defaultOpen={value.gate!=='blueprint'}><div className="manuscript-evidence"><div className="manuscript-evidence-heading"><h4>审核材料</h4><small className="manuscript-version">版本 {packet.digest.slice(0,12)}</small></div>{materials(packet)}</div></StageDisclosure>}
  {value.gate!=='review'&&!blocked&&issues.length>0&&<StageDisclosure title="核对记录与限制" meta={`${issues.length} 项`}>{issues.map(i=><div className="manuscript-issue" key={i.id}><p>{i.finding}</p>{i.location&&<small>{i.location}</small>}</div>)}</StageDisclosure>}
  {!readOnly&&value.revision>0&&(value.index>0||!packet)&&<StageDisclosure title="重新选择审核节点" meta="返工"><p>保留原版本和意见；所选节点及后续批准需要重新取得。</p><ComposerSelect label="返工节点" variant="form" value={target} options={value.gates.slice(0,Math.min(value.index+1,5)).map(g=>({value:g.id,label:g.label}))} disabled={locked} onChange={setTarget}/><label>返工原因（必填）<textarea aria-label="稿件返工原因" disabled={locked} value={formCurrent?reopenReason:''} maxLength={8000} onChange={e=>setReopenReason(e.target.value)}/></label><button disabled={locked||!reopenReason.trim()} onClick={()=>act('reopen')}>退回所选节点</button></StageDisclosure>}
  {value.history.length>0&&<StageDisclosure title="审核与修订历史" meta={`${value.history.length} 条`}>{value.history.map((h,i)=><div className="manuscript-history" key={i}><strong>{actionLabels[h.action||'']||'材料版本更新'} · {value.gates.find(g=>g.id===h.target_gate)?.label||''}</strong>{h.comment&&<p>{h.comment}</p>}{h.question_response&&<StageDisclosure title="本次答复的问题" meta="随方案确认"><ul>{h.question_response.questions.map((q,i)=><li key={i}>{q}</li>)}</ul></StageDisclosure>}{h.issues&&h.issues.length>0&&<ul>{h.issues.map(x=><li key={x.issue_id}>{x.issue_id} · {decisions.find(d=>d.value===x.decision)?.label}{x.rationale?'：'+x.rationale:''}</li>)}</ul>}{h.packet&&<StageDisclosure title="当时审阅的材料" meta={`${h.packet.materials.length} 项`}>{materials(h.packet)}</StageDisclosure>}</div>)}</StageDisclosure>}</div>
 </section>;
}

export function ManuscriptProgress({value,onLocate}:{value:ManuscriptView;onLocate:()=>void}){
 return <section className="manuscript-progress" aria-label="稿件生成阶段"><div className="manuscript-progress-heading"><div><span className="stage-eyebrow">稿件生成阶段</span><h3>{value.index===5?'交付文件已确认':value.label}</h3></div><span className="manuscript-step-count">{Math.min(value.index+1,5)}<span> / 5</span></span></div>
 <StageDisclosure title="稿件生成流程" meta={`${value.index}/5 已确认`}><ol className="manuscript-gates">{value.gates.map((g,i)=><li key={g.id} aria-current={g.id===value.gate&&value.index<5?'step':undefined}><span className="manuscript-gate-order" aria-hidden="true">{i+1}</span><span className="manuscript-gate-label">{g.label}</span><small className={'status-text status-'+(g.status==='approved'?'success':g.status==='awaiting_review'?'warning':g.status==='preparing'?'info':'neutral')}>{g.status==='approved'?'已确认':g.status==='awaiting_review'?'待作者审核':g.status==='preparing'?'准备中':'未开始'}</small></li>)}</ol></StageDisclosure>
 <button type="button" className="text-link" onClick={onLocate}>{value.status==='awaiting_review'?'打开稿件审核':'查看审核记录'} →</button></section>;
}
