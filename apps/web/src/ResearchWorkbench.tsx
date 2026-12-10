import {useEffect,useMemo,useRef,useState,type KeyboardEvent,type ReactNode} from 'react';
import {ReadState} from './ReadState';
import {ComposerSelect} from './ComposerSelect';
import {statusTone} from './status';
import './researchWorkbench.css';
import {TrainingProgress} from './TrainingProgress';
import {LegacyResults} from './LegacyResults';
import {BaselineResults,type BaselineReport} from './BaselineResults';
import {LegacyHistory} from './Provenance';
import {WorkbenchOutcomes,type Outcomes} from './WorkbenchOutcomes';
import {InnovationResearchOverview} from './InnovationResearchOverview';
import {proposalGroups as groupProposals,type InnovationProposal,type InnovationFocus} from './innovationResearchLinks';

type Artifact={id:string;title:string;media_type:string;path:string;sha256:string;size_bytes:number};
type Turn={id:string;conversation_id:string;created_at:string;user_text:string;association?:string};
type Diff={field:string;before:string;after:string};
type Plan={objective:string;models:string[];seeds:number[];fits:number|null;folds:number|null;validation_method:string;split_status:string;split_counts:string;change_summary:string;artifact_id?:string};
type Version={label:string;artifacts:Artifact[];summary:string;status_claim:string;turn:Turn|null;diff:Diff[];plan:Plan|null;order:number;association:string};
type Family={id:string;task_id:string;title:string;stage_id:string;basis:string;versions:Version[];latest_order:number};
type Proposal=InnovationProposal;
type Result={model:string;seed:number;val_best:number|null;test:Record<string,number>;artifact_id:string;state:string;plan_binding:string};
type Task={id:string;title:string;kind:string;basis:string;parent_task_id:string|null;code_revision:number|null;snapshots:{id:string;scope:string;execution_ready:false}[];plan:Plan|null;family_ids:string[];focus_stage:string;stages:{id:string;title:string;status:string;label:string;material_count:number}[];innovations:Proposal[];reported_results:Result[];exposures:{artifact_id:string;text:string}[];execution_state:string};
type Change={id:string;task_id:string;family_id:string;title:string;kind:string;turn:Turn;artifact_ids:string[];diff:Diff[];order:number};
type Snapshot={baseline_results?:BaselineReport[];outcomes?:Outcomes|null;schema_version:string;project_id:string;revision:string;observed_at:string;default_task_id:string;tasks:Task[];families:Family[];changes:Change[];activity:(Turn&{status:string})[];notices:string[];artifact_count:number};
type Props={pid:string;innovationFocus?:InnovationFocus;projectTitle?:string;studySummary?:ReactNode;canDiscuss:boolean;onArtifact:(id:string)=>void;onTurn:(turn:Turn)=>void;onDiscuss:(text:string,ids:string[])=>void;onTrainingConversation:(cid:string)=>void};
type Tab='overview'|'materials'|'history';
const tabs:[Tab,string][]=[['overview','概览'],['materials','成果文件'],['history','修订记录']];
const fmt=(a:Artifact)=>a.media_type==='application/json'?'JSON':a.media_type==='text/csv'?'CSV':a.media_type==='application/pdf'?'PDF':a.media_type.startsWith('image/')?'图件':'可读报告';
const localTime=(s:string)=>new Date(s).toLocaleString('zh-CN',{hour12:false});
const modelKey=(s:string)=>s.toLowerCase().replace(/[^a-z0-9]/g,'');
function Badge({children,status='unknown'}:{children:ReactNode;status?:string}){return <span className={'status-badge status-'+statusTone(status)}>{children}</span>;}
function readable(value:unknown):string{if(value==null)return '—';if(typeof value==='string')return value;return JSON.stringify(value,null,2);}
function DiffTable({rows}:{rows:Diff[]}){return rows.length?<div className="rw-table-scroll"><table><thead><tr><th>变化项</th><th>此前文件</th><th>此版文件</th></tr></thead><tbody>{rows.map(r=><tr key={r.field}><th>{r.field}</th><td>{r.before||'未记录'}</td><td>{r.after||'未记录'}</td></tr>)}</tbody></table></div>:<p className="rw-muted">此项没有可自动比较的结构化字段；可查看原文件与来源对话。</p>;}

export function ResearchWorkbench({pid,innovationFocus,projectTitle,studySummary,canDiscuss,onArtifact,onTurn,onDiscuss,onTrainingConversation}:Props){
 const [snapshot,setSnapshot]=useState<Snapshot|null>(null),[error,setError]=useState(''),[loading,setLoading]=useState(true),[refresh,setRefresh]=useState(0);
 const [taskId,setTaskId]=useState(''),[tab,setTab]=useState<Tab>('overview'),[stage,setStage]=useState(''),[search,setSearch]=useState(''),[fileScope,setFileScope]=useState('stage'),[scope,setScope]=useState('baseline'),[runsOpen,setRunsOpen]=useState(false);
 const [detail,setDetail]=useState<{title:string;body:ReactNode}|null>(null),[allHistory,setAllHistory]=useState(false),[proposalId,setProposalId]=useState('');
 const dialog=useRef<HTMLDialogElement>(null),returnFocus=useRef<HTMLElement|null>(null),runDialog=useRef<HTMLDialogElement>(null),runReturnFocus=useRef<HTMLElement|null>(null);
 const navigation=useRef<HTMLDivElement>(null),navigationCard=useRef<HTMLDivElement>(null),stickyMarker=useRef<HTMLSpanElement>(null),stageContext=useRef<HTMLElement>(null),stuck=useRef(false);
 const [navigationStuck,setNavigationStuck]=useState(false),[navigationHeight,setNavigationHeight]=useState<number>();
 const [runExperimentId,setRunExperimentId]=useState('');
 useEffect(()=>{setSnapshot(null);setTaskId('');setTab('overview');setStage('');setFileScope('stage');setSearch('');setDetail(null);setRunsOpen(false);setLoading(true);setError('');},[pid]);
 useEffect(()=>{
  let live=true,pending=false;let controller:AbortController|null=null;
  async function poll(){if(pending||document.hidden)return;pending=true;setLoading(true);controller=new AbortController();const timeout=setTimeout(()=>controller?.abort(),60000);
   try{const r=await fetch('/api/v2/research-projects/'+encodeURIComponent(pid)+'/research-workbench',{signal:controller.signal});if(!r.ok)throw new Error('研究状态读取失败，请稍后重试');const data:Snapshot=await r.json();if(!live)return;if(data.project_id!==pid||data.schema_version!=='pathoreason.research-workbench/1')throw new Error('研究状态身份不匹配');setSnapshot(data);setError('');}
   catch(e){if(live)setError((e as Error).name==='AbortError'?'更新超时，当前显示最后记录':(e as Error).message);}
   finally{clearTimeout(timeout);pending=false;if(live)setLoading(false);}
  }
  poll();const timer=setInterval(poll,5000);document.addEventListener('visibilitychange',poll);
  return()=>{live=false;controller?.abort();clearInterval(timer);document.removeEventListener('visibilitychange',poll);};
 },[pid,refresh]);
 useEffect(()=>{if(detail){returnFocus.current=document.activeElement as HTMLElement;dialog.current?.showModal();}else if(dialog.current?.open)dialog.current.close();},[detail]);
 useEffect(()=>{if(runsOpen){runReturnFocus.current=document.activeElement as HTMLElement;runDialog.current?.showModal();}else if(runDialog.current?.open)runDialog.current.close();},[runsOpen]);
 const data=snapshot?.project_id===pid?snapshot:null;
 const task=data?.tasks.find(t=>t.id===taskId)||data?.tasks.find(t=>t.id===data.default_task_id)||data?.tasks[0];
 const families=data?.families.filter(f=>task?.family_ids.includes(f.id))||[];
 const changes=data?.changes.filter(c=>task?.kind==='project_outcomes'||c.task_id===task?.id)||[];
 const viewedStage=task?.stages.find(s=>s.id===stage)||task?.stages.find(s=>s.id===task.focus_stage)||task?.stages[0];
 const stageFamilies=families.filter(f=>f.stage_id===viewedStage?.id);
 const stageFamilyIds=new Set(stageFamilies.map(f=>f.id));
 const stageChanges=changes.filter(c=>stageFamilyIds.has(c.family_id));
 const proposalGroups=useMemo(()=>groupProposals(task?.innovations||[],families),[task,data?.families]);
 const selectedProposal=proposalGroups.find(p=>p.key===proposalId)||proposalGroups[0];
 useEffect(()=>{if(innovationFocus&&task?.stages.some(s=>s.id==='innovation')){setStage('innovation');setTab('overview');setFileScope('stage');setSearch('');}},[innovationFocus?.requestId,Boolean(task)]);
 const navigationReady=Boolean(task&&viewedStage);
 useEffect(()=>{
  const card=navigationCard.current,marker=stickyMarker.current,root=navigation.current?.closest<HTMLElement>('.workbench');
  if(!card||!marker||!root)return;
  stuck.current=false;setNavigationStuck(false);setNavigationHeight(card.getBoundingClientRect().height);
  // Keep the expanded footprint so compacting the pinned card never jumps the content.
  let observer:IntersectionObserver|undefined,topMargin=-1;
  function observePosition(){
   const margin=(parseFloat(getComputedStyle(root!).paddingTop)||0)+(parseFloat(getComputedStyle(navigation.current!).top)||0)+2;
   if(margin===topMargin)return;topMargin=margin;observer?.disconnect();
   observer=new IntersectionObserver(([entry])=>{
    const next=!entry.isIntersecting&&entry.boundingClientRect.top<(entry.rootBounds?.top??0);
    stuck.current=next;setNavigationStuck(next);
   },{root,rootMargin:`-${margin}px 0px 0px 0px`,threshold:0});
   observer.observe(marker!);
  }
  const resize=new ResizeObserver(()=>{if(!stuck.current)setNavigationHeight(card.getBoundingClientRect().height);observePosition();});
  resize.observe(card);resize.observe(root);observePosition();
  return()=>{resize.disconnect();observer?.disconnect();};
 },[pid,navigationReady]);
 useEffect(()=>{
  const list=navigationCard.current?.querySelector<HTMLElement>('.rw-stages');if(!list)return;
  function revealViewedStage(){
   const selected=list?.querySelector<HTMLElement>('[aria-current=page]');if(!list||!selected||list.scrollWidth<=list.clientWidth)return;
   const bounds=list.getBoundingClientRect(),active=selected.getBoundingClientRect();
   if(active.left<bounds.left+3)list.scrollLeft+=active.left-bounds.left-3;
   else if(active.right>bounds.right-3)list.scrollLeft+=active.right-bounds.right+3;
  }
  const resize=new ResizeObserver(revealViewedStage);resize.observe(list);revealViewedStage();
  return()=>resize.disconnect();
 },[navigationReady,navigationStuck,viewedStage?.id,task?.id]);
 function selectTask(id:string){setTaskId(id);setStage('');setTab('overview');setFileScope('stage');setProposalId('');setSearch('');setDetail(null);setRunsOpen(false);setAllHistory(false);}
 function navigateStage(id:string){
  setStage(id);setTab('overview');setFileScope('stage');setSearch('');setAllHistory(false);
  if(stuck.current)requestAnimationFrame(()=>{
   const root=navigation.current?.closest<HTMLElement>('.workbench'),card=navigationCard.current,context=stageContext.current;
   if(!root||!card||!context)return;
   const inset=(parseFloat(getComputedStyle(navigation.current!).top)||0)+(parseFloat(getComputedStyle(root).paddingTop)||0);
   root.scrollTo({top:root.scrollTop+context.getBoundingClientRect().top-root.getBoundingClientRect().top-card.getBoundingClientRect().height-inset-16,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});
  });
 }
 function tabKey(event:KeyboardEvent<HTMLButtonElement>){const index=tabs.findIndex(([id])=>id===tab);const next=event.key==='Home'?0:event.key==='End'?tabs.length-1:event.key==='ArrowRight'?(index+1)%tabs.length:event.key==='ArrowLeft'?(index+tabs.length-1)%tabs.length:-1;if(next<0)return;event.preventDefault();setTab(tabs[next][0]);event.currentTarget.parentElement?.querySelectorAll<HTMLButtonElement>('[role=tab]')[next]?.focus();}
 function discuss(intent:string,ids:string[]=[]){if(!task)return;const references=ids.length?ids:task.plan?.artifact_id?[task.plan.artifact_id]:[];onDiscuss(`关于研究工作台中的「${task.title}」：${intent}\n请以所附原始材料和当前授权为准；历史展示分组不代表方案已采纳或训练已获批准。`,references);}
 function openVersion(f:Family,v:Version){setDetail({title:f.title+(v.label?' · v'+v.label:''),body:<><p className="rw-muted">{v.association} · 采纳与执行绑定尚未核对</p>{v.summary&&<p>{v.summary}</p>}{v.status_claim&&<p>文件状态声明：<code>{v.status_claim}</code></p>}<DiffTable rows={v.diff}/><div className="rw-buttons">{v.artifacts.map(a=><button key={a.id} onClick={()=>{setDetail(null);onArtifact(a.id);}}>{fmt(a)} · {a.title}</button>)}</div>{v.turn&&<div className="rw-source"><blockquote>{v.turn.user_text}</blockquote><p className="rw-caption">首次可见引用 · {localTime(v.turn.created_at)}</p><button className="outline-button" onClick={()=>{setDetail(null);onTurn(v.turn!);}}>打开来源对话</button></div>}<details><summary>文件身份与归属依据</summary><p>{f.basis}</p>{v.artifacts.map(a=><div key={a.id}><p>{a.path}</p><code>{a.sha256}</code></div>)}</details></>});}
 function familyRow(f:Family){const v=f.versions[0];return <article className="rw-family" key={f.id}><div className="rw-family-heading"><div><h3>{f.title}</h3><p className="rw-caption">{f.versions.length} 个版本标记 · {v.artifacts.length} 份格式/来源文件 · {f.basis}</p></div><button className="outline-button" onClick={()=>openVersion(f,v)}>查看最新文件</button></div>{v.summary&&<p className="rw-excerpt">{v.summary}</p>}<div className="rw-buttons">{v.artifacts.map(a=><button className="quiet-button" key={a.id} onClick={()=>onArtifact(a.id)}>{fmt(a)}</button>)}{v.diff.length>0&&<button className="text-link" onClick={()=>openVersion(f,v)}>比较前后差异</button>}</div>{f.versions.length>1&&<details><summary>历史版本与原始记录</summary><ol className="rw-versions">{f.versions.slice(1).map((old,i)=><li key={old.order}><div><strong>{old.label?'v'+old.label:'历史记录 '+(i+1)}</strong><p>{old.summary||old.artifacts.map(a=>a.title).join(' / ')}</p></div><button onClick={()=>openVersion(f,old)}>查看</button></li>)}</ol></details>}</article>;}
 function historyRows(limit?:number){const grouped=new Map<string,Change[]>();for(const c of stageChanges)grouped.set(c.turn.id,[...(grouped.get(c.turn.id)||[]),c]);const rows=[...grouped.values()];return <>{(limit?rows.slice(0,limit):rows).map(group=><article className="rw-event" key={group[0].turn.id}><header><h3>{group[0].turn.user_text||'研究材料更新'}</h3><time>{localTime(group[0].turn.created_at)}</time></header>{group.map(c=><div key={c.id} className="rw-event-change"><p>{c.title}</p>{c.diff.length>0&&<div className="rw-diff-tags">{c.diff.map(d=><span key={d.field}>{d.field}已变化</span>)}</div>}<div className="rw-buttons"><button className="text-link" onClick={()=>{const f=families.find(f=>f.id===c.family_id);const v=f?.versions.find(v=>v.order===c.order);if(f&&v)openVersion(f,v);}}>查看材料与差异</button></div></div>)}<button className="outline-button" onClick={()=>onTurn(group[0].turn)}>打开来源对话</button></article>)}{!rows.length&&<div className="rw-empty">尚无可追溯的对话关联；原材料仍可从成果文件查看。</div>}</>;}
 function planCard(){return task?.plan?<section className="rw-card"><header><h2>报告方案依据</h2><Badge>最新文件 · 采纳待核对</Badge></header><dl className="rw-facts-list"><dt>比较模型</dt><dd>{task.plan.models.join(' / ')||'未记录'}</dd><dt>计划训练</dt><dd>{task.plan.fits??'—'} 次 · {task.plan.seeds.length||'—'} 个种子</dd><dt>验证协议</dt><dd>{task.plan.validation_method||'未记录'}</dd><dt>划分声明</dt><dd>{task.plan.split_status||'未记录'}</dd></dl>{task.plan.change_summary&&<p className="rw-excerpt">{task.plan.change_summary}</p>}<button className="outline-button" onClick={()=>onArtifact(task.plan!.artifact_id!)}>查看方案原文</button><details><summary>研究目标与划分记录</summary><p>{task.plan.objective}</p><pre>{task.plan.split_counts||'尚无结构化划分人数'}</pre></details></section>:<section className="rw-card"><h2>方案关联</h2><p className="rw-muted">尚无已关联的结构化比较方案。任务登记和源码快照不等于方案采用或训练就绪。</p></section>;}
 function innovationOverview(report:ReactNode){return <InnovationResearchOverview pid={pid} focus={innovationFocus} groups={proposalGroups} selectedReportKey={selectedProposal?.key||''} onSelectReport={setProposalId} report={report} families={families} outcomes={projectOutcomes} onArtifact={onArtifact} onConversation={onTrainingConversation} onExperiment={id=>{setRunExperimentId(id);setRunsOpen(true);}} onAnalysis={()=>navigateStage('analysis')} onCompare={proposalGroups.length>1?()=>setDetail({title:'创新候选比较',body:<div className="rw-table-scroll"><table><thead><tr><th>候选</th><th>研究缺口</th><th>机制与反证</th><th>选择理由</th></tr></thead><tbody>{proposalGroups.map(({key,latest:p})=><tr key={key}><th>{p.title}</th><td>{p.gap||'待补充'}</td><td>{p.mechanism}<p>{p.falsification}</p></td><td>{p.selection_reason||'未记录'}</td></tr>)}</tbody></table></div>}):undefined}/>;}
 function innovations(){if(!proposalGroups.length)return innovationOverview(<><section className="rw-card rw-hero"><header><h2>创新方案</h2><Badge>尚未关联</Badge></header><p>当前任务尚无已登记的结构化创新方案。原始材料仍保留在成果文件中。</p><button className="primary-button" disabled={!canDiscuss} onClick={()=>discuss('请结合已有基线证据梳理创新方向，明确研究缺口、候选机制、相关工作差异与反证设计。先形成方案，不启动新的训练。')}>讨论创新方向</button></section><section className="rw-card"><h2>从研究问题到验证证据</h2><div className="rw-two"><div><h3>假设与候选</h3><p>基线问题、来源文献、候选差异与选择理由。</p></div><div><h3>方法与验证</h3><p>结构变化、原始基线、移除/区分对照、实际运行及反证。</p></div></div></section></>);
 const p=selectedProposal!.latest;
 return innovationOverview(<section className="rw-card"><header><h2>{p.title}</h2><Badge>方案报告 · 未独立审核</Badge></header><h3>研究缺口与假设</h3><p>{p.gap}</p><p>{p.hypothesis}</p><div className="rw-method"><span>{p.baseline||'基线待定义'}</span><span aria-hidden="true">→</span><span>{p.mechanism||'方法变化待补充'}</span><span aria-hidden="true">→</span><span>预测与评价</span></div><dl className="rw-facts-list"><dt>反证条件</dt><dd>{p.falsification||'待补充'}</dd><dt>实现与成本</dt><dd>{p.implementation||'待补充'}</dd><dt>选择理由</dt><dd>{p.selection_reason||'尚未记录'}</dd></dl><h3>验证条件</h3>{p.conditions.length?<div className="rw-table-scroll"><table><thead><tr><th>条件</th><th>检验问题</th><th>判定依据</th></tr></thead><tbody>{p.conditions.map((c,i)=><tr key={i}><td>{readable(c.title||c.id)}</td><td>{readable(c.question)}</td><td>{readable(c.criterion)}</td></tr>)}</tbody></table></div>:<p className="rw-muted">尚未登记结构化对照设计</p>}<div className="rw-buttons"><button onClick={()=>onArtifact(p.artifact_id)}>查看方案原文</button>{p.evidence_artifact_ids.map(id=><button key={id} onClick={()=>onArtifact(id)}>查看关联证据</button>)}<button disabled={!canDiscuss} onClick={()=>discuss('请针对所附创新方案提出修订，并保留原方案及验证边界。',[p.artifact_id])}>讨论修订</button></div><details><summary>来源与历次修订</summary>{p.source_refs.map((s,i)=><p key={i}>{/^https?:\/\//.test(s)?<a href={s} target="_blank" rel="noreferrer">{s}</a>:s}</p>)}{selectedProposal!.rows.map(x=><button key={x.artifact_id} onClick={()=>onArtifact(x.artifact_id)}>{x.revision} · {x.title}</button>)}</details></section>);
 }
 function runs(){if(!task)return null;const reported=task.reported_results,plan=task.plan;
 const cells=new Map<string,Result[]>();for(const r of reported){const k=modelKey(r.model)+':'+r.seed;cells.set(k,[...(cells.get(k)||[]),r]);}
 const show=(r:Result)=>setDetail({title:r.model+' · 种子 '+r.seed,body:<><Badge>报告数值 · 未独立核验</Badge><p>验证最优值：{r.val_best??'未记录'}</p><dl className="rw-facts-list">{Object.entries(r.test).map(([k,v])=><div key={k}><dt>测试 {k}</dt><dd>{v}</dd></div>)}</dl><p>此材料尚未绑定平台运行回执及冻结方案，位置仅按模型名与种子匹配。不能据此判定正式矩阵单元已完成。</p><button onClick={()=>{setDetail(null);onArtifact(r.artifact_id);}}>查看原始报告</button></>});
 return <><div className="rw-buttons"><button className={scope==='baseline'?'primary-button':'outline-button'} onClick={()=>setScope('baseline')}>基线实验</button><button className={scope==='innovation'?'primary-button':'outline-button'} onClick={()=>setScope('innovation')}>创新实验</button></div>{scope==='innovation'?<section className="rw-card"><h2>创新实验与消融</h2><p className="rw-muted">已登记实验统一在上方实时矩阵展示。候选方案中的设计和历史证据可从创新方案查看，不将历史基线结果计为创新实验完成。</p><button onClick={()=>{navigateStage('innovation');setRunsOpen(false);}}>查看创新方案</button></section>:<><section className="rw-card"><header><h2>历史方案与报告矩阵</h2><Badge>历史报告 · 未独立核验</Badge></header><p className="rw-muted">{plan?.fits??'—'} 个计划单元 · {reported.length} 条结果报告。按模型/种子对照展示，方案归属仍需运行回执核对。</p>{plan?.models.length&&plan?.seeds.length?<div className="rw-table-scroll"><table className="rw-matrix"><thead><tr><th>模型</th>{plan.seeds.map(s=><th key={s}>{s}</th>)}</tr></thead><tbody>{plan.models.map(m=><tr key={m}><th>{m}</th>{plan.seeds.map(s=>{const rows=cells.get(modelKey(m)+':'+s)||[];return <td key={s}>{rows.length?<button onClick={()=>show(rows[0])}>{rows.length>1?`${rows.length} 条报告 · 待区分`:'验证 '+(rows[0].val_best?.toFixed(4)??'有报告')}</button>:<span className="rw-unknown" title="未取得该单元的运行证据">—</span>}</td>})}</tr>)}</tbody></table></div>:<div className="rw-empty">尚无可展示的完整计划矩阵。</div>}<p className="rw-caption">— 表示未知；不等于未开始或失败。历史 smoke 与对齐检查不累计为正式矩阵完成数。</p></section>{reported.length>0&&<section className="rw-card"><h2>结果报告明细</h2><div className="rw-table-scroll"><table><thead><tr><th>模型</th><th>种子</th><th>验证最佳值</th><th>测试 AUC</th><th>测试 QWK</th><th>依据</th></tr></thead><tbody>{reported.map((r,i)=><tr key={r.artifact_id+':'+i}><th>{r.model}</th><td>{r.seed}</td><td>{r.val_best??'—'}</td><td>{r.test.macro_auc??'—'}</td><td>{r.test.qwk??'—'}</td><td><button onClick={()=>show(r)}>报告</button></td></tr>)}</tbody></table></div>{task.exposures.map((x,i)=><p className="rw-exposure" key={i}>测试使用记录（报告）：{x.text}</p>)}</section>}</>}<section className="rw-card"><h2>代码与执行版本</h2>{task.code_revision!=null?<><p>任务代码修订 {task.code_revision} · {task.snapshots.length} 份源码快照</p><p className="rw-muted">此处保留任务源码快照记录；实际执行使用的冻结快照与环境见实时实验的执行身份。</p></>:<p className="rw-muted">此历史展示分组尚未关联已登记的任务代码仓库与运行快照。</p>}</section></>;
 }
 if(loading&&!data&&!error)return <section className="workbench rw"><ReadState label="正在读取研究状态与材料关系…"/></section>;
 if(!data||!task||!viewedStage)return <section className="workbench rw"><ReadState state={error?'error':'empty'} label={error?'暂时无法读取研究工作台':'暂无研究记录'} detail={error||undefined} busy={loading} onRetry={()=>setRefresh(x=>x+1)}/></section>;
 const projectOutcomes=task.kind==='project_outcomes'?data.outcomes:null;
 const legacy=projectOutcomes?.origin==='legacy_archive',matrix=projectOutcomes?.legacy_matrix;
 const progressTask=data.tasks.find(t=>t.kind==='project_outcomes');
 const progressStage=progressTask?.stages.find(s=>s.id===progressTask.focus_stage);
 const stageIndex=task.stages.findIndex(s=>s.id===viewedStage.id);
 const latest=stageFamilies.find(f=>f.versions[0]?.artifacts.some(a=>a.media_type==='text/markdown'))||stageFamilies[0];
 const filteredFamilies=(fileScope==='project'?data.families:fileScope==='unassigned'?data.families.filter(f=>f.stage_id==='unassigned'):fileScope==='task'?families:stageFamilies).filter(f=>JSON.stringify(f).toLowerCase().includes(search.toLowerCase()));
 const historyCount=new Set(stageChanges.map(c=>c.turn.id)).size;
 const outcomeProps={pid,outcomes:projectOutcomes!,families,onArtifact,onConversation:onTrainingConversation,onTab:(next:'analysis'|'manuscript')=>navigateStage(next==='manuscript'?'delivery':'analysis')};
 function stageOverview(){
  if(viewedStage!.id==='innovation')return legacy&&matrix?<LegacyResults matrix={matrix} mode="innovation" onArtifact={onArtifact}/>:innovations();
  if(viewedStage!.id==='analysis'&&projectOutcomes)return <WorkbenchOutcomes key={pid+':analysis'} {...outcomeProps} mode="analysis"/>;
  if(viewedStage!.id==='delivery'&&projectOutcomes)return <WorkbenchOutcomes key={pid+':delivery'} {...outcomeProps} mode="manuscript"/>;
  return <>
   {viewedStage!.id==='baseline'&&Boolean(data!.baseline_results?.length)&&<BaselineResults reports={data!.baseline_results!} onArtifact={onArtifact} onConversation={onTrainingConversation}/>}
   {legacy&&matrix&&['baseline','innovation_runs'].includes(viewedStage!.id)&&<LegacyResults matrix={matrix} mode="overview" onArtifact={onArtifact}/>}
   <section className="rw-card rw-hero">
    <header><h3>{latest?'本阶段最新成果':'本阶段尚未登记成果'}</h3><span className="rw-caption">{viewedStage!.material_count} 份关联文件，含历史版本</span></header>
    {latest?<><h2>{latest.title}</h2>{latest.versions[0].summary&&<p className="rw-excerpt">{latest.versions[0].summary}</p>}<div className="rw-buttons"><button className="primary-button" onClick={()=>{const a=latest.versions[0].artifacts.find(a=>a.media_type==='text/markdown')||latest.versions[0].artifacts[0];if(a)onArtifact(a.id);}}>查看最新成果</button><button className="outline-button" onClick={()=>setTab('materials')}>全部成果文件</button></div></>:<p>已登记的成果会显示在这里，可切换其他阶段查看已有材料。</p>}
    {['baseline','innovation_runs'].includes(viewedStage!.id)&&<button className="outline-button" onClick={()=>setRunsOpen(true)}>查看实验运行</button>}
   </section>
   {viewedStage!.id==='plan'&&task!.plan&&planCard()}
   {viewedStage!.id==='preparation'&&<section className="rw-card"><h3>代码与执行版本</h3><p>{task!.code_revision!=null?`任务代码修订 ${task!.code_revision} · ${task!.snapshots.length} 份源码快照`:'尚未关联任务代码与源码快照。'}</p><p className="rw-caption">冻结版本与执行身份可在顶部“实验运行”查看。</p></section>}
   {stageFamilies.length>1&&<section className="rw-card"><header><h3>优先阅读</h3><button className="text-link" onClick={()=>setTab('materials')}>全部文件</button></header>{stageFamilies.filter(f=>f.id!==latest?.id).slice(0,2).map(familyRow)}</section>}
  </>;
 }
 return <section className="workbench rw rw-workbench"><div className="workbench-content rw-content">
  <div className="rw-page-header">
  <header className="rw-heading"><div><p className="rw-caption">研究工作台</p><h1>{projectTitle||task.title}</h1>{task.kind!=='project_outcomes'&&<p className="rw-muted">{task.title}</p>}</div><div className="rw-heading-actions"><div className="rw-task-select"><ComposerSelect label="切换研究任务" variant="form" value={task.id} options={data.tasks.map(t=>({value:t.id,label:t.title}))} onChange={selectTask}/></div><button className="outline-button" aria-haspopup="dialog" onClick={()=>setRunsOpen(true)}>实验运行</button></div></header>
  <div className="rw-sync" role="status"><span>{error?'更新中断 · 最后记录':'已同步'} {localTime(data.observed_at)}</span><span>Agent：{data.activity.length?'有 '+data.activity.length+' 个活动回合':'当前无活动回合'}</span><button className="text-link" onClick={()=>setRefresh(x=>x+1)}>刷新</button></div>
  {error&&<ReadState state="error" label="更新中断，已保留最后记录" detail={error} busy={loading} onRetry={()=>setRefresh(x=>x+1)} compact/>}
  <span ref={stickyMarker} className="rw-sticky-marker" aria-hidden="true"/></div>
  <div ref={navigation} className={'rw-stage-navigation'+(navigationStuck?' is-stuck':'')} style={{minHeight:navigationHeight}}><div ref={navigationCard} className="rw-navigation-card">
  <div className="rw-progress-summary"><div><span className="rw-caption">研究进度</span><strong>{progressStage?.title||'尚无平台阶段记录'}</strong>{progressStage&&<Badge status={progressStage.status}>{progressStage.label}</Badge>}</div>{progressStage&&progressStage.id!==viewedStage.id&&<button className="text-link" onClick={()=>navigateStage(progressStage.id)}>定位研究进度</button>}</div>
  <nav className="rw-stages" aria-label="研究阶段，选择查看范围">{task.stages.map((s,i)=><button key={s.id} className={viewedStage.id===s.id?'selected':''} aria-current={viewedStage.id===s.id?'page':undefined} aria-label={`${String(i+1).padStart(2,'0')} ${s.title}${viewedStage.id===s.id?'，当前查看':''}${progressStage?.id===s.id?'，研究进度：'+progressStage.label:''}，${s.material_count}份关联文件`} onClick={()=>navigateStage(s.id)}><strong><span className="rw-stage-index">{String(i+1).padStart(2,'0')}</span>{s.title}</strong><small>{s.material_count} 份文件</small>{progressStage?.id===s.id&&<span className={'rw-stage-progress status-text status-'+statusTone(progressStage.status)}>研究进度</span>}</button>)}</nav>
  </div></div>
  <section ref={stageContext} className="rw-stage-context" aria-labelledby="rw-stage-heading"><div><p className="rw-caption">正在查看</p><h2 id="rw-stage-heading">{String(stageIndex+1).padStart(2,'0')} · {viewedStage.title}</h2></div><span className="rw-caption">{viewedStage.material_count} 份关联文件</span></section>
  <div className="rw-tabs" role="tablist" aria-label={viewedStage.title+'阶段内容'}>{tabs.map(([id,label])=><button key={id} id={'rw-tab-'+id} role="tab" aria-selected={tab===id} aria-controls="rw-stage-panel" tabIndex={tab===id?0:-1} className={tab===id?'selected':''} onKeyDown={tabKey} onClick={()=>setTab(id)}>{label}</button>)}</div>
  <div className="rw-panel" id="rw-stage-panel" role="tabpanel" aria-labelledby={'rw-tab-'+tab} tabIndex={0}>
   {tab==='overview'?stageOverview():tab==='history'?<>
    {viewedStage.id==='delivery'&&projectOutcomes&&<WorkbenchOutcomes key={pid+':delivery-history'} {...outcomeProps} mode="history"/>}
    <section className="rw-card"><header><h3>{viewedStage.title} · 修订记录</h3><span className="rw-caption">文件变化与来源对话</span></header>{legacy&&viewedStage.id==='delivery'&&<LegacyHistory pid={pid}/>}<div key={viewedStage.id}>{historyRows(allHistory?undefined:8)}</div>{historyCount>8&&<button onClick={()=>setAllHistory(v=>!v)}>{allHistory?'收起较早记录':'展开全部记录'}</button>}</section>
   </>:<>
    <div className="rw-filters"><div><ComposerSelect label="文件查看范围" variant="form" value={fileScope} options={[{value:'stage',label:'当前阶段'},{value:'task',label:'本任务全部阶段'},{value:'project',label:'全项目全部文件'},{value:'unassigned',label:'阶段待归类'}]} onChange={setFileScope}/></div><label><span className="sr-only">搜索研究材料</span><input aria-label="搜索研究材料" value={search} onChange={e=>setSearch(e.target.value)} placeholder="搜索标题或文件名"/></label></div>
    <section className="rw-card" aria-label="成果文件列表">{filteredFamilies.map(familyRow)}{!filteredFamilies.length&&<div className="rw-empty">{search?'没有匹配的成果文件，可修改搜索条件。':'当前范围尚无关联文件。可切换文件查看范围查找其他材料。'}</div>}</section>
   </>}
  </div>
  {studySummary&&<details className="rw-card"><summary>项目预算与验收边界</summary>{studySummary}</details>}
  {data.notices.length>0&&<details className="rw-card"><summary>部分材料需要核对（{data.notices.length}）</summary>{data.notices.map((n,i)=><p key={i}>{n}</p>)}</details>}
 </div>
 <dialog ref={runDialog} className="rw-dialog rw-run-dialog rw" aria-labelledby="rw-run-title" onCancel={()=>setRunsOpen(false)} onClose={()=>{setRunsOpen(false);setRunExperimentId('');runReturnFocus.current?.focus();}}><header><div><h2 id="rw-run-title">实验运行</h2><p className="rw-caption">{task.title} · {legacy?'历史记录':'独立执行状态'}</p></div><button className="outline-button" aria-label="关闭实验运行" onClick={()=>setRunsOpen(false)}>关闭</button></header><div className="rw-panel rw-run-body">{runsOpen&&(legacy?matrix?<LegacyResults matrix={matrix} mode="runs" onArtifact={onArtifact}/>:<p>暂无可展示的历史实验矩阵。</p>:<><TrainingProgress key={pid+task.id} pid={pid} initialExperimentId={runExperimentId} taskId={!runExperimentId&&task.kind==='registered_task'?task.id:undefined} onOpen={()=>{}} onConversation={cid=>{setRunsOpen(false);onTrainingConversation(cid);}}/><details className="rw-card"><summary>历史方案、报告矩阵与源码记录</summary>{runs()}</details></>)}</div></dialog>
 <dialog ref={dialog} className="rw-dialog" aria-labelledby="rw-detail-title" onCancel={()=>setDetail(null)} onClose={()=>{setDetail(null);returnFocus.current?.focus();}}><header><h2 id="rw-detail-title">{detail?.title}</h2><button className="outline-button" aria-label="关闭详情" onClick={()=>setDetail(null)}>关闭</button></header><div>{detail?.body}</div></dialog>
 </section>;
}
