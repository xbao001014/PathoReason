import {ExperimentPicker,ExperimentIdentity} from './ExperimentPicker';
import {requestId} from './requestId';
import {createRefreshScheduler} from './refreshScheduler';
import {useEffect,useMemo,useRef,useState} from 'react';
import {formalApi} from './FormalStudy';
import type {TrainingView,TrainingBudget,TrainingDecision,GpuSettingsView} from './generated';
import './training.css';
import {statusTone} from './status';
import {ComposerSelect} from './ComposerSelect';
import {GpuPilotNotice} from './GpuPilotNotice';

export type TrainingSection='plan'|'budget'|'history';

const labels:Record<string,string>={draft:'待确认方案与预算',ready:'可以启动',queued:'排队中',running:'训练中',waiting_resource:'等待计算资源',stopping:'正在停止',stopped:'已停止',failed:'需要修复',budget_exhausted:'训练预算耗尽',needs_reconciliation:'执行结果待核对',completed:'矩阵已完成',cancelled:'已取消'};
const errors:Record<string,string>={training_gpu_pilot_required:'请先完成 GPU 性能预实验并冻结执行配置，再确认正式训练。',training_test_already_exposed:'此锁定测试已有派发记录。需要先审核失败证据，再继续评估。',training_holdout_review_exposure_mismatch:'测试暴露记录已经变化，请重新核对评估恢复审核。',training_holdout_retry_requires_user_approval:'请在训练预算面板重新确认评估。',training_holdout_review_evidence_changed:'评估审计证据已经变化，需重新核对。',training_wall_budget_exhausted:'累计执行时长上限已用完，请填写高于已用量的新总上限，再点击保存预算并继续训练。',training_gpu_budget_exhausted:'累计 GPU 时长上限已用完，请填写高于已用量的新 GPU 总上限，再点击保存预算并继续训练。',training_budget_or_unit_deadline:'上次执行因累计额度或单元时限停止。调整对应上限后，可保存预算并继续训练。',training_backend_unavailable:'训练执行环境暂不可用，尚未启动；请核对环境后重试。',gpu_metrics_unavailable:'暂时无法读取显卡状态，请稍后重试；训练尚未启动。',gpu_not_found:'所选显卡已不可用，请重新选择后审核。',training_gpu_selection_mismatch:'训练方案与会话所选显卡不一致，请在训练预算中核对设备并审核新设置。',gpu_settings_revision_conflict:'会话显卡已更新，请载入最新方案后重新核对训练设备。',training_gpu_unavailable:'所选显卡未通过隔离环境的 GPU 检查，请核对执行日志；本次不会自动退回 CPU。',training_file_access_denied:'训练进程的文件访问被拒绝。请让 Agent 核对 worker.log：读取需登记为本单元输入，写入需放在本次输出目录；工具自动批准不会扩大训练沙箱权限。',training_input_reference_not_declared:'训练清单引用了未登记的文件。请让 Agent 将这些文件加入本单元的输入清单后重新准备方案。',training_input_changed:'输入文件与已确认的版本不一致，请核对变更并重新准备方案。',training_input_changed_after_execution:'执行期间输入文件发生变化，本次结果未标记为成功，请核对数据来源。',training_unit_attempt_limit:'本次审核允许的尝试次数已用完。请先修复原因，再审核方案并重新计次；可沿用原次数上限，历史失败和累计耗时保留。',training_preparation_turn_active:'Agent 正在完成方案准备，请等待本轮结束。',training_revision_conflict:'实验已更新，请载入最新方案后核对。',training_budget_below_consumption:'总上限不能低于已用量。',training_attempt_limit_below_usage:'次数上限不能低于本次审核内已发生的尝试；重新审核方案可开启新一轮计数。',training_budget_exhausted:'训练预算已耗尽，请先保存新的总上限。',training_gpu_budget_required:'使用 GPU 时需要设置 GPU 时长上限。',training_unknown_attempt_acknowledgement_required:'请先核对未知尝试；重新尝试会保留原预留消耗并创建新记录。'};
const hours=(s:number)=>Number((s/3600).toFixed(4));
export function TrainingPanel({cid,readOnly,onStatus,section,onSectionChange}:{cid:string;readOnly:boolean;onStatus:(summary:{status:string;runId:string|null})=>void;section:TrainingSection;onSectionChange:(section:TrainingSection)=>void}){
 const [loaded,setLoaded]=useState(false),[readError,setReadError]=useState(false);
 const [items,setItems]=useState<TrainingView[]>([]),[selected,setSelected]=useState(''),[draft,setDraft]=useState<TrainingView|null>(null);
 const [wall,setWall]=useState(''),[gpu,setGpu]=useState(''),[unit,setUnit]=useState(''),[retries,setRetries]=useState('0'),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
 const [gpuSetting,setGpuSetting]=useState<GpuSettingsView|null>(null),[device,setDevice]=useState(''),[verification,setVerification]=useState<TrainingView['plan']['input_verification']>('sha256_cached');
 const gpuRef=useRef<GpuSettingsView|null>(null),executionEdited=useRef(false);
 const generation=useRef(0);
 const latestItems=useRef(items),latestCid=useRef(cid);latestItems.current=items;latestCid.current=cid;
 const loader=useMemo(()=>createRefreshScheduler(async()=>{if(latestCid.current!==cid)return;const epoch=generation.current;const [v,gpu]=await Promise.all([formalApi<TrainingView[]>('/conversations/'+cid+'/training'),formalApi<GpuSettingsView>('/conversations/'+cid+'/gpu-settings').catch(()=>null)]).catch(e=>{if(epoch===generation.current&&latestCid.current===cid){setLoaded(true);setReadError(true);}throw e;});if(epoch===generation.current&&latestCid.current===cid){setLoaded(true);setReadError(false);if(gpu&&gpu.gpu_uuid!==gpuRef.current?.gpu_uuid&&!executionEdited.current&&!v.some(item=>['queued','running','waiting_resource','stopping'].includes(item.status)))setDevice(gpu.gpu_uuid||'');gpuRef.current=gpu;setGpuSetting(gpu);setItems(old=>JSON.stringify(old)===JSON.stringify(v)?old:v);}}),[cid]);
 const load=()=>loader.request();
 useEffect(()=>{generation.current++;setLoaded(false);setReadError(false);setItems([]);setDraft(null);setSelected('');let live=true;void load().catch(()=>{});let lastPoll=Date.now();const refresh=()=>{lastPoll=Date.now();void loader.poll().catch(()=>{});};
 const timer=setInterval(()=>{const active=!latestItems.current.length||latestItems.current.some(v=>!['completed','cancelled'].includes(v.status));if(live&&document.visibilityState==='visible'&&(active||Date.now()-lastPoll>=30000))refresh();},4000);
 const visible=()=>{if(document.visibilityState==='visible')refresh();};document.addEventListener('visibilitychange',visible);
 return()=>{live=false;generation.current++;clearInterval(timer);document.removeEventListener('visibilitychange',visible);};},[cid,loader]);
 useEffect(()=>{if(items.length&&!items.some(v=>v.id===selected))choose(items.find(v=>['queued','running','waiting_resource','stopping'].includes(v.status))||items.find(v=>v.status==='draft')||items[0]);},[items,selected]);
 const display=items.find(v=>v.id===selected)||items.find(v=>['queued','running','waiting_resource','stopping'].includes(v.status))||items.find(v=>v.status==='draft')||items[0];
 useEffect(()=>{onStatus({status:display?.status||'',runId:display?.run_id||null});},[display?.status,display?.run_id,onStatus]);
 function choose(v:TrainingView){setNotice('');executionEdited.current=false;const executing=['queued','running','waiting_resource','stopping','completed','cancelled'].includes(v.status);setDevice(executing?v.plan.gpu_uuid||'':gpuRef.current?.gpu_uuid||v.plan.gpu_uuid||'');setVerification(executing?v.plan.input_verification:'sha256_cached');setSelected(v.id);setDraft(v);setError('');const b=v.budget||v.plan.proposed_budget;setWall(b?String(hours(b.max_wall_seconds)):'');setGpu(b?String(hours(b.max_gpu_seconds)):v.plan.gpu_uuid?'':'0');setUnit(b?String(hours(b.max_unit_seconds)):'');setRetries(b?String(b.max_attempts_per_unit-1):'0');}
 async function act(action:TrainingDecision['action']){
  if(!draft||readOnly||busy)return;const epoch=generation.current;setBusy(true);setError('');setNotice('');let submitted:TrainingBudget|undefined;
  try{const previous=draft.budget||draft.plan.proposed_budget;
   const seconds=(text:string,old:number|undefined)=>old!==undefined&&text===String(hours(old))?old:Number(text)*3600;
   const budget:TrainingBudget={max_wall_seconds:seconds(wall,previous?.max_wall_seconds),max_gpu_seconds:seconds(gpu,previous?.max_gpu_seconds),max_unit_seconds:seconds(unit,previous?.max_unit_seconds),max_attempts_per_unit:Number(retries)+1};submitted=budget;
   if(['authorize','budget','resume'].includes(action)&&(!Number.isFinite(budget.max_wall_seconds)||budget.max_wall_seconds<=0||!Number.isFinite(budget.max_gpu_seconds)||budget.max_gpu_seconds<0||!Number.isFinite(budget.max_unit_seconds)||budget.max_unit_seconds<=0||budget.max_unit_seconds>budget.max_wall_seconds||!Number.isInteger(budget.max_attempts_per_unit)||budget.max_attempts_per_unit<1||budget.max_attempts_per_unit>10))throw new Error('请填写有效预算：单元时长不能超过累计上限，重试次数为 0–9 的整数。');
   const body:TrainingDecision={expected_revision:draft.revision,request_key:'training_'+requestId().replaceAll('-',''),action,...(['authorize','resume'].includes(action)&&draft.attempts.some(a=>a.status==='unknown')?{acknowledge_unknown:true}:{}),...(['authorize','budget','resume'].includes(action)?{budget}:{}),...(action==='authorize'?{execution:{gpu_uuid:device||null,gpu_selection_revision:gpuSetting?.revision??0,input_verification:verification||'sha256_cached'}}:{})};
   const v=await formalApi<TrainingView>('/conversations/'+cid+'/training/'+draft.id,{method:'POST',body:JSON.stringify(body)});if(epoch!==generation.current)return;choose(v);if(action==='budget')setNotice(['stopped','failed','budget_exhausted','ready','needs_reconciliation'].includes(v.status)?'预算已保存，训练尚未启动。':'预算已保存。');await load();
  }catch(e){if(epoch!==generation.current)return;const message=e instanceof Error?e.message:String(e);
   // A dispatch failure can follow a committed budget decision. Refresh that
   // revision, while preserving unsaved inputs when validation wrote nothing.
   let saved=false,dispatched=false;
   try{const latest=await formalApi<TrainingView[]>('/conversations/'+cid+'/training');if(epoch!==generation.current)return;setItems(latest);const fresh=latest.find(x=>x.id===draft.id);if(fresh&&fresh.revision!==draft.revision){saved=Boolean(fresh.budget&&submitted&&Object.entries(submitted).every(([k,value])=>fresh.budget?.[k as keyof TrainingBudget]===value));dispatched=Boolean(saved&&fresh.run_id&&fresh.run_id!==draft.run_id);choose(fresh);}}catch{/* The regular refresh retains the last visible snapshot. */}
   if(epoch!==generation.current)return;if(dispatched&&action==='resume'){setNotice('已核对到新的训练运行，预算已保存。');return;}setError((saved&&action==='resume'?'预算已保存，但训练未能启动。':'')+(errors[message]||message));
  }finally{setBusy(false);}
 }
 const current=items.find(x=>x.id===selected)||draft;
 const gpuPilot=current?.plan.purpose==='gpu_pilot';
 const stale=Boolean(current&&draft&&current.revision!==draft.revision);
 const active=current&&['queued','running','waiting_resource','stopping'].includes(current.status);
 const windowAttempts=current?.attempts.filter(a=>(a.attempt_window_id??null)===(current.attempt_window?.id??null))||[];
 const maxWindowAttempts=Math.max(0,...(current?.plan.units||[]).map(u=>windowAttempts.filter(a=>a.unit_id===u.id).length));
 const exhausted=Boolean(current?.budget&&current.plan.units.some(u=>!current.attempts.some(a=>a.unit_id===u.id&&a.status==='completed'&&a.scope_digest===current.scope_digest)&&windowAttempts.filter(a=>a.unit_id===u.id).length>=current.budget!.max_attempts_per_unit));
 const executionChanged=Boolean(draft&&((device||null)!==draft.plan.gpu_uuid||verification!==draft.plan.input_verification));
 const reviewAgain=(exhausted||executionChanged)&&!active&&current?.status!=='draft';
 const unknown=current?.attempts.some(a=>a.status==='unknown');
 const planningOnly=Boolean(current?.planning?.execution_preparation_required);
 const completedUnits=current?.plan.units.filter(u=>current.attempts.some(a=>a.unit_id===u.id&&a.status==='completed'&&a.scope_digest===current.scope_digest)).length||0;
 const evaluationOnly=Boolean(current?.plan.units.some(u=>u.phase==='evaluate')&&current.plan.units.filter(u=>u.phase==='fit').every(u=>current.attempts.some(a=>a.unit_id===u.id&&a.status==='completed'&&a.scope_digest===current.scope_digest)));
 const reviewedRecovery=current?.events.find(e=>e.kind==='holdout_retry_reviewed'||e.kind==='holdout_retry_consumed');
 const executingAttempt=current?.attempts.find(a=>a.status==='running'&&a.run_id===current.run_id&&a.scope_digest===current.scope_digest);
 const executingUnit=current?.plan.units.find(u=>u.id===executingAttempt?.unit_id);

 if(!items.length&&!error)return <section className="training-inline" aria-label="训练方案与预算">{!loaded?<p role="status">正在读取训练方案…</p>:readError?<div role="alert"><p>训练方案读取失败，请重试。</p><button type="button" className="outline-button" onClick={()=>{void load().catch(()=>{});}}>重新读取</button></div>:<p className="training-empty">{section==='history'?'当前会话暂无执行记录。':section==='budget'?'登记训练方案后可设置预算。':'当前会话尚未登记训练方案。'}</p>}</section>;
 const fit=draft?.plan.units.filter(x=>x.phase==='fit').length||0,evaluate=draft?.plan.units.filter(x=>x.phase==='evaluate').length||0;
 return <section className="training-inline" aria-label="训练方案与预算">
  <div className="training-experiment-header">
  {items.length===1&&draft&&<h3>{draft.plan.title}</h3>}
  {items.length>1&&<label className="training-picker"><span>实验</span><ExperimentPicker items={items} value={selected} disabled={busy} statusLabel={status=>labels[status]||status} onChange={id=>{const item=items.find(v=>v.id===id);if(item)choose(item);}}/></label>}
  {current&&<ExperimentIdentity statusLabel={labels[current.status]||current.status} item={current} items={items} onChoose={id=>{const item=items.find(v=>v.id===id);if(item)choose(item);}}/>}
  {draft&&current&&<div className="training-summary-meta"><span>{gpuPilot?`${fit} 个性能测量单元`:`${fit} 个训练 · ${evaluate} 个评估`}</span></div>}
  </div>
  {draft&&current&&<>
   {planningOnly&&<p className="training-note" role="status">规划草案已登记，执行配置仍是父模型模板。请先在研究对话中完成实现并准备执行方案，再单独审核训练。</p>}
   <GpuPilotNotice view={current}/>
   <div className="training-live-progress"><div><strong>矩阵已完成 {completedUnits} / {current.plan.units.length} 个单元</strong><span>当前执行范围</span></div><progress aria-label="训练矩阵完成进度" value={completedUnits} max={current.plan.units.length}/>{executingUnit?<p>当前执行：{executingUnit.label}</p>:current.status==='waiting_resource'?<p>正在等待计算资源，尚未进入下一个训练单元。</p>:current.status==='running'?<p>执行器已启动，正在准备或切换单元。</p>:null}{current.attempts.length>0&&<button type="button" className="text-link" onClick={()=>onSectionChange('history')}>查看执行记录</button>}</div>
   <div className="training-module" hidden={section!=='plan'}>
    <div className="training-plan-grid">
     <section className="training-card"><h4>执行范围</h4><dl><div><dt>方式</dt><dd>{draft.plan.gpu_uuid?'单 GPU 顺序执行':'CPU 顺序执行'}</dd></div><div><dt>输入校验</dt><dd>{draft.plan.input_verification==='sha256_cached'?'复用已校验摘要 + 单元前后文件变更监测':draft.plan.input_verification==='sha256_per_run'?'每次运行 SHA-256 + 单元前后文件变更监测':'每单元前后 SHA-256'}</dd></div><div><dt>内存上限</dt><dd>{draft.plan.memory_gib??16} GiB</dd></div><div><dt>开发输入</dt><dd>{draft.plan.inputs?.filter(f=>f.role==='development').length||0} 份</dd></div><div><dt>封存输入</dt><dd>{draft.plan.inputs?.filter(f=>f.role==='sealed').length||0} 份</dd></div></dl></section>
     <section className="training-card"><h4>评估范围</h4><p>{gpuPilot?'仅登记的训练子样本，不读取验证或封存测试特征。':draft.plan.evaluation==='development_only'?'仅训练与验证，不读取封存测试。':draft.plan.evaluation==='previously_exposed'?'包含已暴露数据的评估，不作为独立盲测。':'完成全部训练单元后进行留出评估，保留测试暴露记录。'}</p>{draft.plan.gpu_uuid&&<details className="training-device"><summary>训练设备</summary><p>{draft.plan.gpu_uuid}</p></details>}</section>
    </div>
    <details className="training-matrix"><summary>实验矩阵（{draft.plan.units.length} 个单元）</summary><p>{draft.plan.protocol}</p><ul>{draft.plan.units.map(u=><li key={u.id}><strong>{u.label}</strong><span>{u.phase==='fit'?'训练':'评估'}{Object.keys(u.parameters||{}).length>0&&' · '+Object.entries(u.parameters||{}).map(([k,v])=>k+'='+String(v)).join('，')}</span></li>)}</ul></details>
    <footer><button type="button" onClick={()=>onSectionChange('budget')}>{draft.status==='draft'&&!readOnly?'设置预算并确认':'查看训练预算'}</button>{current.attempts.length>0&&<button type="button" onClick={()=>onSectionChange('history')}>查看执行记录</button>}</footer>
   </div>
   <div className="training-module" hidden={section!=='budget'}>
    <fieldset disabled={busy||readOnly||stale||Boolean(active)}><legend>本次执行设置</legend>
     <div className="training-fields"><label><span>训练设备</span><ComposerSelect label="训练设备" variant="form" value={device} disabled={busy||readOnly||stale||Boolean(active)} options={[{value:'',label:'CPU'},...(gpuSetting?.gpu_uuid?[{value:gpuSetting.gpu_uuid,label:`会话所选显卡 · ${gpuSetting.gpu_name||gpuSetting.gpu_uuid}`}]:[]),...(draft.plan.gpu_uuid&&draft.plan.gpu_uuid!==gpuSetting?.gpu_uuid?[{value:draft.plan.gpu_uuid,label:'原方案显卡 · '+draft.plan.gpu_uuid}]:[])]} onChange={v=>{setNotice('');executionEdited.current=true;setDevice(v);}}/></label>
     <label><span>输入校验</span><ComposerSelect label="输入校验" variant="form" value={verification||'sha256_each_use'} disabled={busy||readOnly||stale||Boolean(active)} options={[{value:'sha256_cached',label:'复用已校验摘要（推荐）'},{value:'sha256_per_run',label:'每次运行重新校验'},{value:'sha256_each_use',label:'每个单元前后全量校验'}]} onChange={v=>{setNotice('');executionEdited.current=true;setVerification(v as typeof verification);}}/></label></div>
     <p className="training-note">{verification==='sha256_cached'?'首次全量校验后复用 SHA-256；每个单元前后核对文件身份、大小及修改时间，变动则重新校验。适用于数据稳定且文件系统元数据可信的存储。':verification==='sha256_per_run'?'每次启动时对用到的文件完整校验一次，同次运行的后续单元复核文件变更。':'每个单元执行前后都完整读取文件计算 SHA-256，大量文件时会增加等待。'}</p>
     {executionChanged&&<p className="training-notice">设备或校验方式将随本次审核生效；历史记录保留，新执行范围会重新运行矩阵。</p>}
    </fieldset>
    <fieldset disabled={busy||readOnly||stale||planningOnly}><legend>{gpuPilot?'GPU 性能预实验的独立预算':'本实验训练预算'}</legend>{!active&&draft.status!=='draft'&&<p className="training-note">修改后点击“保存预算并继续训练”，一次提交并启动；“仅保存预算”不会启动训练。</p>}<p className="training-note">执行与 GPU 时长按实验累计；重试次数按人工审核轮次计算。</p>
     <div className="training-fields"><label>累计执行时长（小时）<input type="number" min="0.0001" step="any" value={wall} onChange={e=>{setNotice('');setWall(e.target.value);}}/><span>已用 {hours(current.used_wall_seconds)} 小时</span></label><label>累计 GPU 时长（GPU·小时）<input type="number" min="0" step="any" value={gpu} disabled={!device} onChange={e=>{setNotice('');setGpu(e.target.value);}}/><span>已用 {hours(current.used_gpu_seconds)} GPU·小时</span></label><label>单元最长执行时间（小时）<input type="number" min="0.0001" step="any" value={unit} onChange={e=>{setNotice('');setUnit(e.target.value);}}/></label><label>每轮每单元最多重试次数<input type="number" min="0" max="9" step="1" value={retries} onChange={e=>{setNotice('');setRetries(e.target.value);}}/><span>另含首次执行；重新审核后从零计次</span></label></div>
    </fieldset>
    <p className="training-note">本次审核内，单元最高已用 {maxWindowAttempts} / {current.budget?.max_attempts_per_unit??Number(retries)+1} 次；历史累计 {current.attempts.length} 次尝试。</p>
    <div className="training-consequences"><p>停止生成或 Agent 额度用完不会停止已授权训练；达到训练上限则停止并保留结果。</p>
     {(draft.status==='draft'||reviewAgain)&&<p>本次审核后，每单元尝试次数从零开始，历史失败与累计耗时保留。</p>}
     {draft.status==='draft'&&evaluationOnly&&!executionChanged&&<p>已完成的训练会直接复用。{reviewedRecovery?.kind==='holdout_retry_reviewed'?'已有一次评估重试审核，原测试暴露记录会保留。':'确认后执行尚未完成的评估。'}</p>}
     {draft.status==='draft'&&(!evaluationOnly||executionChanged)&&<p>{gpuPilot?'本次确认仅授权训练子样本上的性能测量、独立预算及范围内修复，不会启动正式 epoch。':'开始训练将授权当前矩阵、资源、预算及范围内的修复重试；持续模式按原项目额度接续核验，科学审核独立进行。'}</p>}
     {unknown&&<p>旧执行结果未知。请核对日志与产物；重新尝试会保留旧预留消耗并创建新记录。</p>}
    </div>
    {!stale&&!readOnly&&<footer>{draft.status==='draft'?<button type="button" className="primary-button" disabled={busy||!current.approval_ready||!wall||!unit||(Boolean(device)&&!gpu)} onClick={()=>void act('authorize')}>{gpuPilot?'开始 GPU 性能预实验':evaluationOnly&&!executionChanged?'按此方案开始评估':'按此方案开始训练'}</button>:<>
     <button type="button" disabled={busy||!wall||!unit} onClick={()=>void act('budget')}>仅保存预算</button>
     {active?<button type="button" className="primary-button" disabled={busy||current.status==='stopping'} onClick={()=>void act('stop')}>停止训练</button>:['stopped','failed','budget_exhausted','ready','needs_reconciliation'].includes(current.status)&&<button type="button" className="primary-button" disabled={busy||!current.approval_ready} onClick={()=>void act(reviewAgain?'authorize':'resume')}>{reviewAgain?(executionChanged?'按新设置审核并开始':'审核方案并重新计次'):current.status==='needs_reconciliation'?'保存预算并核对后重试':(gpuPilot?'保存预算并继续预实验':evaluationOnly?'保存预算并继续评估':'保存预算并继续训练')}</button>}
    </>}</footer>}
   </div>
   <div className="training-module" hidden={section!=='history'}>
    {current.attempts.length>0?<ol className="training-attempts" aria-label="执行记录">{current.attempts.map(a=><li key={String(a.id)}><strong>{String(a.unit_id)}</strong><span className={'status-text status-'+statusTone(String(a.status))}>{labels[String(a.status)]||String(a.status)}</span><span className="training-attempt-time">{Number(a.charged_seconds??a.observed_seconds??0).toFixed(1)} 秒 · {(a.attempt_window_id??null)===(current.attempt_window?.id??null)?'本轮':'历史'}</span>{Boolean(a.error)&&<p className="status-text status-danger">{errors[String(a.error).split(':')[0]]||String(a.error)}</p>}</li>)}</ol>:<p className="training-empty">暂无执行记录</p>}
   </div>
   {!current.approval_ready&&current.status==='draft'&&(!current.gpu_pilot_status||current.gpu_pilot_status.ready===true)&&<p className="training-notice">Agent 正在完成方案准备，本轮结束后可确认启动。</p>}
   {current.error&&<p role="alert" className="status-text status-danger">{errors[current.error.split(':')[0]]||current.error}</p>}
  </>}
  {stale&&current&&<div className="training-stale"><p role="status">方案或预算已更新，载入最新版本后再操作。</p><button type="button" disabled={busy} onClick={()=>choose(current)}>载入最新方案</button></div>}
  {notice&&<p role="status" className="training-notice">{notice}</p>}
  {error&&<p role="alert" className="status-text status-danger">{error}</p>}
 </section>;
}
