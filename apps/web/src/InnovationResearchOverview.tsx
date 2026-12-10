import {useCallback,useEffect,useMemo,useRef,useState,type ReactNode} from 'react';
import {ComposerSelect} from './ComposerSelect';
import {ReadState} from './ReadState';
import {ResearchGraphPanel} from './ResearchGraph';
import {readSnapshots} from './readCache';
import {statusTone} from './status';
import type {GraphNode,GraphSnapshot} from './researchGraphFeed';
import type {ResearchMapView} from './generated';
import type {Outcomes} from './WorkbenchOutcomes';
import {useAnalysisReferences} from './useAnalysisReferences';
import {branchContext,nodeExperimentId,proposalExperimentIds,proposalLinks,reportsForNode,recordedProposalLinks,type ProposalGroup,type ResearchFamily,type InnovationFocus} from './innovationResearchLinks';
import './innovationResearch.css';

type Props={pid:string;focus?:InnovationFocus;groups:ProposalGroup[];selectedReportKey:string;onSelectReport:(key:string)=>void;report:ReactNode;families:ResearchFamily[];outcomes?:Outcomes|null;onArtifact:(id:string)=>void;onConversation:(id:string)=>void;onExperiment:(id:string)=>void;onAnalysis:()=>void;onCompare?:()=>void};
type Selection={kind:'auto'}|{kind:'none'}|{kind:'report';key:string}|{kind:'node';id:string};
type ReportRun={id:string;status:string;plan:{title:string}};
const decisions:Record<string,string>={proposed:'候选',selected:'已选择',deferred:'暂缓',rejected:'未采用'};
const execution:Record<string,string>={draft:'草案',registered:'已登记',queued:'排队中',running:'运行中',waiting_resource:'等待资源',completed:'已完成',failed:'执行失败',stopped:'已停止',paused:'已暂停',cancelled:'已取消',unknown:'状态未知',budget_exhausted:'额度耗尽',needs_reconciliation:'待核对',stopping:'正在停止'};
const assessments:Record<string,string>={not_assessed:'尚未评价',preliminary_support:'初步支持',not_supported:'不支持',indeterminate:'不可判定',needs_confirmation:'需要确认'};
function statement(node:GraphNode){const value=node.content.conclusion||node.content.hypothesis_change||node.content.statement;return typeof value==='string'&&value?value:node.public_summary;}
function recent(nodes:GraphNode[],type:GraphNode['type']){return nodes.filter(n=>n.type===type).sort((a,b)=>b.updated_at.localeCompare(a.updated_at))[0];}

export function InnovationResearchOverview({pid,focus,groups,selectedReportKey,onSelectReport,report,families,outcomes,onArtifact,onConversation,onExperiment,onAnalysis,onCompare}:Props){
 const [map,setMap]=useState<ResearchMapView|null>(()=>readSnapshots.get<ResearchMapView>('research-map:'+pid)||null),[error,setError]=useState(''),[refresh,setRefresh]=useState(0),[reading,setReading]=useState(false);
 const [loopId,setLoopId]=useState(''),[graphValue,setGraph]=useState<GraphSnapshot|null>(null),[selection,setSelection]=useState<Selection>({kind:'auto'}),[reportOpen,setReportOpen]=useState(false);
 const [reportRuns,setReportRuns]=useState<ReportRun[]>([]),[runsError,setRunsError]=useState(''),[runsReading,setRunsReading]=useState(false);
 const graphHost=useRef<HTMLDivElement>(null),reportHost=useRef<HTMLElement>(null);
 const appliedFocus=useRef<number>();
 const analysisMaterials=useMemo(()=>[...new Map((outcomes?.handoffs.filter(h=>h.stage_id==='analysis').flatMap(h=>h.materials)||[]).map(m=>[m.id,m])).values()],[outcomes]);
 const analysisSources=useAnalysisReferences(pid,analysisMaterials);
 const linkedFamilies=useMemo(()=>{
  const existing=new Set(families.filter(f=>f.stage_id==='analysis').flatMap(f=>f.versions.flatMap(v=>v.artifacts.map(a=>a.id))));
  return [...families,...analysisMaterials.filter(m=>!existing.has(m.id)).map(m=>({id:'analysis-source:'+m.id,title:m.title,stage_id:'analysis',versions:[{label:'交接来源',summary:'',artifacts:[m]}]}))];
 },[families,analysisMaterials]);
 useEffect(()=>{
  let live=true,pending=false;let controller:AbortController|undefined;
  async function update(){if(pending||document.hidden)return;pending=true;setReading(true);controller=new AbortController();const timeout=setTimeout(()=>controller?.abort(),60000);const epoch=readSnapshots.epoch;
   try{const response=await fetch('/api/v2/research-projects/'+encodeURIComponent(pid)+'/research-map',{signal:controller.signal,cache:'no-store'});if(!response.ok){if([403,404,410].includes(response.status)&&live)setMap(null);throw Error('研究记录读取失败，请重试。');}const value:ResearchMapView=await response.json();if(value.project_id!==pid||value.schema_version!=='pathoreason.research-map/1')throw Error('研究记录身份不匹配');if(live&&epoch===readSnapshots.epoch){setMap(value);setError('');readSnapshots.set('research-map:'+pid,value,epoch);}}
   catch(e){if(live)setError((e as Error).name==='AbortError'?'读取超时，已保留最后记录。':(e as Error).message);}
   finally{clearTimeout(timeout);pending=false;if(live)setReading(false);}
  }
  void update();const timer=setInterval(update,30000);document.addEventListener('visibilitychange',update);return()=>{live=false;controller?.abort();clearInterval(timer);document.removeEventListener('visibilitychange',update);};
 },[pid,refresh]);
 const loops=map?.project_id===pid?[...(map.planning_graph?[map.planning_graph]:[]),...map.loops]:[],loop=loops.find(l=>l.id===loopId)||loops[0];
 const loopKeys=loops.map(l=>l.id).join(',');
 useEffect(()=>{if(focus&&loopKeys.split(',').includes(focus.loopId))setLoopId(focus.loopId);},[focus?.requestId,loopKeys]);
 const graph=graphValue?.project_id===pid&&graphValue.loop_id===loop?.id?graphValue:null;
 const receiveGraph=useCallback((value:GraphSnapshot|null)=>setGraph(value?.project_id===pid&&value.loop_id===loop?.id?value:null),[pid,loop?.id]);
 useEffect(()=>{setSelection({kind:'auto'});setReportOpen(false);},[pid]);
 useEffect(()=>{setGraph(null);setSelection(s=>s.kind==='report'?s:{kind:'auto'});},[pid,loop?.id]);
 const selectedGroup=selection.kind==='report'?groups.find(g=>g.key===selection.key):undefined;
 const reportExperimentIds=selectedGroup?proposalExperimentIds(selectedGroup,graph,families):new Set<string>();
 const reportLinks=useMemo(()=>selectedGroup?recordedProposalLinks(selectedGroup,families):[],[selectedGroup,families]);
 const reportExperimentKey=[...reportExperimentIds].sort().join(',');
 useEffect(()=>{
  setReportRuns([]);setRunsError('');if(!reportExperimentKey){setRunsReading(false);return;}
  let live=true,pending=false;let controller:AbortController|undefined;const wanted=new Set(reportExperimentKey.split(','));
  async function update(){if(pending||document.hidden)return;pending=true;setRunsReading(true);controller=new AbortController();const timer=setTimeout(()=>controller?.abort(),60000);
   try{const r=await fetch('/api/v2/research-projects/'+encodeURIComponent(pid)+'/training-progress',{signal:controller.signal,cache:'no-store'});if(!r.ok)throw Error('所引用实验读取失败');const value:{project_id:string;schema_version:string;experiments:ReportRun[]}=await r.json();if(value.project_id!==pid||value.schema_version!=='pathoreason.training-progress/1')throw Error('实验项目身份不匹配');if(live){setReportRuns(value.experiments.filter(e=>wanted.has(e.id)));setRunsError('');}}
   catch(e){if(live)setRunsError((e as Error).name==='AbortError'?'实验记录读取超时':(e as Error).message);}
   finally{clearTimeout(timer);pending=false;if(live)setRunsReading(false);}
  }
  void update();const timer=setInterval(update,20000);document.addEventListener('visibilitychange',update);return()=>{live=false;controller?.abort();clearInterval(timer);document.removeEventListener('visibilitychange',update);};
 },[pid,reportExperimentKey]);
 const links=useMemo(()=>selectedGroup&&graph?proposalLinks(selectedGroup,graph,families):[],[selectedGroup,graph,families]);
 const linkedNodes=graph?graph.nodes.filter(n=>links.some(l=>l.nodeId===n.id)):[];
 const current=graph?.nodes.find(n=>n.id===graph.current_node_id)||(graph&&graph.nodes.filter(n=>['decision','knowledge','review'].includes(n.type)).sort((a,b)=>b.updated_at.localeCompare(a.updated_at))[0])||null;
 const selectedNodeId=selection.kind==='node'?selection.id:selection.kind==='none'?null:selection.kind==='report'?(linkedNodes.length===1?linkedNodes[0].id:null):current?.id;
 const baseline=graph?.nodes.find(n=>n.id===graph.baseline_node_id),lastReview=graph&&recent(graph.nodes,'review'),lastUpdate=graph&&recent(graph.nodes,'knowledge');
 function reveal(host:HTMLElement|null){requestAnimationFrame(()=>host?.scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'auto':'smooth'}));}
 useEffect(()=>{if(!focus||!graph||graph.loop_id!==focus.loopId||appliedFocus.current===focus.requestId||!graph.nodes.some(n=>n.id===focus.nodeId))return;appliedFocus.current=focus.requestId;setSelection({kind:'node',id:focus.nodeId});reveal(graphHost.current);},[focus?.requestId,graph]);
 function chooseReport(group:ProposalGroup,scroll=false){onSelectReport(group.key);setSelection({kind:'report',key:group.key});setReportOpen(false);const source=recordedProposalLinks(group,families).flatMap(l=>l.sources).find(r=>r.kind==='node'&&loops.some(l=>l.id===r.loop_id));if(source?.loop_id)setLoopId(source.loop_id);if(scroll)reveal(reportHost.current);}
 const chooseNode=useCallback((id:string|null)=>{setSelection(id?{kind:'node',id}:{kind:'none'});},[]);
 function locateNode(id:string){setSelection({kind:'node',id});reveal(graphHost.current);}
 function branchDetails(node:GraphNode){
  if(!graph)return null;
  const context=branchContext(graph,node.id,linkedFamilies,analysisSources.references),sources=reportsForNode(groups,graph,node.id,families);
  return <section className="ir-related" aria-label="所选方向的方案、实验与结论">
   {sources.length>0&&<div><h4>关联方案报告</h4><div className="rw-buttons">{sources.map(g=><button key={g.key} className="outline-button" onClick={()=>chooseReport(g,true)}>{g.latest.title} · {g.rows.length} 版</button>)}</div></div>}
   <div><h4>相关实验</h4>{context.experiments.length?<ul className="ir-linked-list">{context.experiments.map(n=><li key={n.id}><div><strong>{n.title}</strong><span className={'status-text status-'+statusTone(n.execution_state)}>{execution[n.execution_state]||n.execution_state}</span></div>{nodeExperimentId(n)&&<button className="outline-button" onClick={()=>onExperiment(nodeExperimentId(n)!)}>查看此实验运行</button>}</li>)}</ul>:<p className="rw-caption">该方向尚无已关联的实验记录。</p>}</div>
   {context.reviews.length>0&&<div><h4>实验复盘与方向调整</h4>{context.reviews.map(n=><article className="ir-conclusion" key={n.id}><header><strong>{n.title}</strong><span>{assessments[n.assessment]||n.assessment}</span></header><p>{statement(n)}</p><button className="text-link" onClick={()=>locateNode(n.id)}>定位复盘节点</button></article>)}</div>}
   {context.updates.length>0&&<div><h4>复盘后的修订与研究记忆</h4>{context.updates.map(n=><article className="ir-conclusion" key={n.id}><strong>{n.title}</strong><p>{statement(n)}</p><button className="text-link" onClick={()=>locateNode(n.id)}>查看修订来源</button></article>)}</div>}
   {context.analyses.length>0&&<div><h4>明确引用此分支的分析材料</h4><div className="rw-buttons">{context.analyses.map(f=><button className="outline-button" key={f.id} onClick={()=>onArtifact(f.versions[0].artifacts[0].id)}>{f.title}</button>)}</div></div>}
   {analysisSources.loading&&<p className="rw-caption" role="status">正在核对分析材料中的实验引用…</p>}
   {analysisSources.failed>0&&<button className="text-link" onClick={analysisSources.retry}>重试读取分析材料引用（{analysisSources.failed}）</button>}
   <button className="text-link" onClick={onAnalysis}>进入分析与验证</button>
  </section>;
 }
 const analysisSummary=outcomes?.handoffs.find(h=>h.stage_id==='analysis');
 return <div className="ir-overview">
  <section className="rw-card ir-intro"><header><div><p className="rw-caption">研究起点、方向选择与后续证据</p><h2>创新方向与选择</h2></div>{graph&&<span className="rw-caption">{graph.nodes.length} 个研究节点 · {graph.strategy==='planning'?'项目方案树':`${map?.loops.length||0} 次自主研究`}</span>}</header>
   <div className="ir-story"><div><h3>从哪里出发</h3><p>{baseline?.title||'以已登记的基线与方案报告为起点'}</p>{baseline&&<button className="text-link" onClick={()=>locateNode(baseline.id)}>查看基线来源</button>}</div><div><h3>{graph?.loop_state==='active'?'当前探索路径':'最近记录的路径'}</h3><p>{current?.title||(reading?'正在读取研究记录…':'方向的选择理由与修订保留在方案报告中。')}</p>{current&&<button className="text-link" onClick={()=>locateNode(current.id)}>定位研究路径</button>}</div></div>
   {lastReview&&<details className="ir-latest-review"><summary>最近一次实验复盘与后续修订</summary><p>{statement(lastReview)}</p><button className="text-link" onClick={()=>locateNode(lastReview.id)}>查看这次尝试与后续方向</button>{lastUpdate&&lastUpdate.updated_at>=lastReview.updated_at&&<div className="ir-conclusion"><strong>{lastUpdate.title}</strong><p>{statement(lastUpdate)}</p><button className="text-link" onClick={()=>locateNode(lastUpdate.id)}>定位后续修订</button></div>}</details>}
  </section>
  <section className="rw-card ir-reports" aria-label="候选方案报告"><header><div><h3>方案报告</h3><p className="rw-caption">保留提出时的依据与历次修订；引用明确的报告可定位到研究树。</p></div>{onCompare&&groups.length>1&&<button className="outline-button" onClick={onCompare}>并排比较</button>}</header>
   {groups.length?<div className="ir-report-grid">{groups.map(g=>{const matches=graph?proposalLinks(g,graph,families):[];return <button key={g.key} className={'ir-report-card'+(selectedGroup?.key===g.key?' is-selected':'')} aria-pressed={selectedGroup?.key===g.key} onClick={()=>chooseReport(g)}><strong>{g.latest.title}</strong><span>{g.rows.length} 版 · 报告状态：{decisions[g.latest.decision]||g.latest.decision}</span><small>{!graph?'来源与修订已保留':matches.length?'有明确的研究节点引用':recordedProposalLinks(g,families).some(l=>l.sources.some(r=>r.kind==='node'))?'已登记研究节点来源':'独立保留的早期方案'}</small></button>;})}</div>:<p className="rw-caption">尚无独立登记的方案报告；自主研究中的方向仍可在下方查看。</p>}
  </section>
  {selectedGroup&&<section className="rw-card ir-report-context" ref={reportHost} aria-label="所选方案报告与研究树的关联"><header><div><p className="rw-caption">方案报告 · {selectedGroup.rows.length} 个保留版本</p><h3>{selectedGroup.latest.title}</h3></div><button className="text-link" onClick={()=>setSelection({kind:'auto'})}>收起报告</button></header><p>{selectedGroup.latest.hypothesis}</p>{selectedGroup.latest.selection_reason&&<div className="ir-reason"><h4>报告中的选择理由</h4><p>{selectedGroup.latest.selection_reason}</p></div>}
   {linkedNodes.length?<div className="ir-bridge"><h4>已登记的研究节点关联</h4><div className="rw-buttons">{linkedNodes.map(n=><button className="outline-button" key={n.id} onClick={()=>locateNode(n.id)}>在研究树定位 · {n.title}</button>)}</div></div>:<p className="rw-caption">尚无可核对的树节点引用，作为独立方案保留。</p>}
   {reportExperimentIds.size>0&&<div className="ir-bridge"><h4>报告引用的实验 · 当前执行记录</h4>{runsReading&&!reportRuns.length&&<ReadState label="正在核对报告中的实验编号…" compact/>}{runsError&&<p className="rw-caption" role="status">{runsError}，可打开实验窗口重试。</p>}<ul className="ir-linked-list">{[...reportExperimentIds].map(id=>{const run=reportRuns.find(r=>r.id===id);return <li key={id}><div><strong>{run?.plan.title||id}</strong>{run&&<span className={'status-text status-'+statusTone(run.status)}>{execution[run.status]||run.status}</span>}</div><button className="outline-button" onClick={()=>onExperiment(id)}>查看此实验运行</button></li>;})}</ul></div>}
   {reportLinks.length>0&&<details className="ir-latest-review"><summary>关联登记记录 · {reportLinks.length}</summary>{reportLinks.map(link=><article className="ir-conclusion" key={link.id}><strong>{link.actor.kind==='manual_reconciliation'?'人工核实补关联':link.actor.kind==='stage_handoff'?'分析交付登记':link.actor.kind==='host_revision'?'来源随节点修订保留':'生成与发布登记'}</strong><p>{link.reason}</p><p className="rw-caption">{new Date(link.recorded_at).toLocaleString()} · {link.relation==='independent'?'独立保留':link.relation==='informs'?'方向来源':`${link.sources.length} 个确切来源`}</p></article>)}</details>}
   {selectedGroup.latest.parent_proposal_ids.length>0&&<div className="rw-buttons">{selectedGroup.latest.parent_proposal_ids.map(id=>{const parents=groups.filter(g=>g.latest.proposal_id===id&&g.latest.task_id===selectedGroup.latest.task_id);return parents.length===1?<button className="text-link" key={id} onClick={()=>chooseReport(parents[0])}>父方案：{parents[0].latest.title}</button>:<span className="rw-caption" key={id}>父方案引用：{id}</span>;})}</div>}
   <div className="rw-buttons"><button className="outline-button" onClick={()=>onArtifact(selectedGroup.latest.artifact_id)}>查看方案源文件</button><button className="text-link" onClick={()=>reveal(graphHost.current)}>浏览研究树</button></div>
   {selectedReportKey===selectedGroup.key&&<details open={reportOpen} onToggle={e=>setReportOpen(e.currentTarget.open)}><summary>方案全文、来源与历次修订</summary><div className="ir-original-report">{report}</div></details>}
  </section>}
  {error&&<ReadState state="error" label="研究记录更新未完成" detail={error} busy={reading} onRetry={()=>setRefresh(v=>v+1)} compact/>}
  {!map&&!error&&<ReadState label="正在读取自主研究记录…"/>}
  <div className="ir-graph-host" ref={graphHost}>
   {loops.length>1&&<div className="ir-loop-select"><ComposerSelect label="研究树记录" variant="form" value={loop?.id||''} options={loops.map(l=>({value:l.id,label:l.id===map?.planning_graph?.id?(l.title||'项目方案树'):`自主研究 · ${l.title}`}))} onChange={setLoopId}/></div>}
   {loop?<ResearchGraphPanel key={pid+':'+loop.id} cid={loop.conversation_id} loopId={loop.id} embedded onSnapshot={receiveGraph} selectedNodeId={selectedNodeId} onSelectNode={chooseNode} renderRelated={branchDetails} onConversation={onConversation} onArtifact={onArtifact}/>:map&&<section className="rw-card"><h3>自主研究树</h3><p className="rw-caption">当前项目尚无自主研究记录，方案报告与来源仍可查看。</p></section>}
  </div>
  <section className="rw-card ir-analysis"><header><div><p className="rw-caption">项目层面的分析汇总</p><h3>分析结论与交接</h3></div><button className="outline-button" onClick={onAnalysis}>进入分析与验证</button></header>{analysisSummary?<><p>{analysisSummary.summary}</p>{analysisSummary.key_findings.length>0&&<details><summary>研究结论与来源材料</summary><ul>{analysisSummary.key_findings.map((text,i)=><li key={i}>{text}</li>)}</ul><div className="rw-buttons">{analysisSummary.materials.map(a=><button className="outline-button" key={a.id} onClick={()=>onArtifact(a.id)}>{a.title}</button>)}</div></details>}</>:<p className="rw-caption">该分支的复盘见节点详情，项目分析报告可从“分析与验证”查看。</p>}</section>
  {!groups.length&&report}
 </div>;
}
