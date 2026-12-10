import {useEffect,useRef,useState} from 'react';
import {ReadState} from './ReadState';
import {PaperGuidancePanel} from './PaperGuidance';
import {ComposerSelect} from './ComposerSelect';
import {ResearchGraphPanel} from './ResearchGraph';
import {statusTone} from './status';
import {readSnapshots} from './readCache';
import type {ResearchMapView as RawMapView,MapStage as RawMapStage} from './generated';
type MapStage=Required<RawMapStage>;
type ResearchMapView=Required<Omit<RawMapView,'stages'>>&{stages:MapStage[]};
import './research-map.css';

const loopLabels:Record<string,string>={active:'研究中',paused:'已暂停',pausing:'正在暂停',finishing:'正在完成当前实验',completed:'已结束',target_met:'目标已达到',time_exhausted:'预算已用完',cancelled:'已取消',blocked:'遇到阻塞',waiting_input:'待回复'};
const stageLabels:Record<string,string>={active:'进行中',ready:'待交接',completed:'阶段已交付',unknown:'尚无阶段回执',source_changed:'来源已变化',source_needed:'待补充来源',preparing:'准备中',awaiting_adoption:'待采用方案',adopted:'已采用方案',revision_requested:'待修订',received:'已接收来源'};
const stageQuestions:Record<string,string>={data:'研究什么，证据来自哪里？',baseline:'以什么模型和协议作为起点？',innovation:'哪些假设值得验证与深入？',analysis:'证据支持什么，还有哪些限制？',manuscript:'如何组织结论与研究交付？'};
type Props={onInnovation?:(loopId:string,nodeId:string)=>void;paperGuided?:boolean;structuredWorkbench?:boolean;pid:string;projectTitle:string;onConversation:(cid:string,turnId?:string)=>void;onArtifact:(id:string)=>void};
export function ResearchMap({pid,projectTitle,onConversation,onArtifact,onInnovation,structuredWorkbench=false,paperGuided=false}:Props){
 const key='research-map:'+pid;
 const [snapshot,setSnapshot]=useState<ResearchMapView|null>(()=>readSnapshots.get<ResearchMapView>(key)||null),[error,setError]=useState(''),[loading,setLoading]=useState(false),[refresh,setRefresh]=useState(0);
 const [section,setSection]=useState<'flow'|'graph'>('flow'),[selectedStage,setSelectedStage]=useState(''),[selectedLoop,setSelectedLoop]=useState(''),[materialLimit,setMaterialLimit]=useState(20);
 const stageTrigger=useRef<HTMLElement|null>(null),detail=useRef<HTMLElement>(null);
 useEffect(()=>{
  let live=true,pending=false;let controller:AbortController|undefined;
  async function update(){if(pending||document.hidden)return;pending=true;controller=new AbortController();const timeout=setTimeout(()=>controller?.abort(),20000);const epoch=readSnapshots.epoch;setLoading(true);
   try{const r=await fetch('/api/v2/research-projects/'+encodeURIComponent(pid)+'/research-map',{signal:controller.signal,cache:'no-store'});if(!r.ok){if([403,404,410].includes(r.status)&&live){readSnapshots.clear();setSnapshot(null);}throw new Error('研究脉络读取失败，请重试。');}const next:ResearchMapView=await r.json();if(next.project_id!==pid||next.schema_version!=='pathoreason.research-map/1')throw new Error('项目身份不匹配，请重新读取。');if(live&&epoch===readSnapshots.epoch){setSnapshot(next);readSnapshots.set(key,next,epoch);setError('');}}
   catch(e){if(live)setError((e as Error).name==='AbortError'?'读取超时，已保留最后记录。':(e as Error).message);}
   finally{clearTimeout(timeout);pending=false;if(live)setLoading(false);}
  }
  void update();const timer=setInterval(update,30000),visible=()=>{if(!document.hidden)void update();};document.addEventListener('visibilitychange',visible);
  return()=>{live=false;controller?.abort();clearInterval(timer);document.removeEventListener('visibilitychange',visible);};
 },[pid,key,refresh]);
 const data=snapshot?.project_id===pid?snapshot:null,stages=data?.stages||[],loops=data?.loops||[];
 const chosen=stages.find(s=>s.id===selectedStage),loop=loops.find(l=>l.id===selectedLoop)||loops[0];
 useEffect(()=>{setMaterialLimit(20);if(selectedStage)detail.current?.focus({preventScroll:true});},[selectedStage]);
 function chooseStage(s:MapStage){stageTrigger.current=document.activeElement as HTMLElement;setSelectedStage(s.id);}
 function tabsKey(e:React.KeyboardEvent<HTMLDivElement>){if(['ArrowLeft','ArrowRight','Home','End'].includes(e.key)){e.preventDefault();const next=e.key==='Home'?'flow':e.key==='End'?'graph':section==='flow'?'graph':'flow';setSection(next);document.getElementById('research-map-tab-'+next)?.focus();}}
 return <section className={'workbench research-map'+(structuredWorkbench?' rw-layout':'')} aria-label="研究脉络"><div className="workbench-content research-map-content">
  <header className="research-map-header"><div><p className="map-eyebrow">{projectTitle}</p><h1>研究脉络</h1></div><button className="map-refresh" disabled={loading} onClick={()=>setRefresh(v=>v+1)} aria-label="刷新研究脉络">{loading?'读取中…':'刷新'}</button></header>
  <div className="research-map-tabs" role="tablist" aria-label="研究脉络视图" onKeyDown={tabsKey}>{([{id:'flow',title:'研究流程',number:'01'},{id:'graph',title:'自主研究图谱',number:'02'}] as const).map(t=><button role="tab" id={'research-map-tab-'+t.id} aria-controls={'research-map-section-'+t.id} aria-selected={section===t.id} tabIndex={section===t.id?0:-1} key={t.id} onClick={()=>setSection(t.id)}><span aria-hidden="true">{t.number}</span>{t.title}{t.id==='graph'&&loops.length>0&&<small>{loops.length}</small>}</button>)}</div>
  {error&&<ReadState className="map-error" state="error" label="暂时无法读取研究脉络" detail={error} busy={loading} onRetry={()=>setRefresh(v=>v+1)}/>}
  {!data&&!error&&<ReadState label="正在读取项目流程与研究记录…"/>}
  {data&&section==='flow'&&<section className="map-flow-panel" role="tabpanel" id="research-map-section-flow" aria-labelledby="research-map-tab-flow" tabIndex={0}>
   {paperGuided&&<PaperGuidancePanel pid={pid}/>}<div className="map-section-heading"><div><span className="map-eyebrow">01 · 项目全程</span><h2>整体研究流程</h2></div><span className="map-legend"><i aria-hidden="true"/>当前阶段</span></div>
   <ol className="map-stage-flow" aria-label="项目研究流程">{stages.map((s,i)=><li key={s.id} className={(s.current?' is-current':'')+(s.id===selectedStage?' is-selected':'')}>
    <button onClick={()=>chooseStage(s)} aria-label={'查看'+s.title+'的对话与产物'} aria-pressed={s.id===selectedStage}><div className="map-stage-top"><span className="map-stage-number">{String(i+1).padStart(2,'0')}</span><span className={'status-text status-'+statusTone(s.state)}>{stageLabels[s.state]||'状态待核对'}</span></div><h3>{s.title}</h3><p>{stageQuestions[s.id]}</p><div className="map-stage-links"><span>{s.conversations.length} 对话</span><span>{s.materials.length} 产物</span><span aria-hidden="true">↗</span></div></button>
   </li>)}</ol>
   {chosen?<aside className="map-stage-detail" ref={detail} tabIndex={-1} aria-label={chosen.title+'来源'} onKeyDown={e=>{if(e.key==='Escape'){setSelectedStage('');stageTrigger.current?.focus();}}}><header><div><span className="map-eyebrow">{chosen.current?'当前阶段':'阶段来源'}</span><h3>{chosen.title}</h3></div><button aria-label="收起阶段来源" onClick={()=>{setSelectedStage('');stageTrigger.current?.focus();}}>收起</button></header>{chosen.summary&&<p className="map-stage-summary">{chosen.summary}</p>}<div className="map-source-columns"><section><h4>返回对话</h4>{chosen.conversations.length?<ul>{chosen.conversations.map((c,i)=><li key={c.id+':'+c.turn_id+':'+i}><button onClick={()=>onConversation(c.id,c.turn_id||undefined)}>{c.title}<span>{c.archived?'已归档 · ':''}{c.turn_id?'定位来源回合':'打开对话'} ↗</span></button></li>)}</ul>:<p className="map-empty">尚无已关联对话。</p>}</section><section><h4>查看产物</h4>{chosen.materials.length?<><ul>{chosen.materials.slice(0,materialLimit).map(m=><li key={m.id}><button onClick={()=>onArtifact(m.id)}>{m.title}<span>{m.basis} ↗</span></button></li>)}</ul>{chosen.materials.length>materialLimit&&<button onClick={()=>setMaterialLimit(v=>v+20)}>显示更多（还有 {chosen.materials.length-materialLimit} 项）</button>}</>:<p className="map-empty">尚无已关联产物。</p>}</section></div></aside>:<div className="map-flow-empty"><svg width="32" height="32" viewBox="0 0 32 32" fill="none" aria-hidden="true"><path d="M16 3v9M6 21v-9h20v9M16 12v9" stroke="currentColor" strokeWidth="1.5"/><rect x="2" y="21" width="8" height="8" rx="2" stroke="currentColor"/><rect x="12" y="21" width="8" height="8" rx="2" stroke="currentColor"/><rect x="22" y="21" width="8" height="8" rx="2" stroke="currentColor"/></svg><p>选择阶段，查看对应对话与产物</p></div>}
  </section>}
  {data&&section==='graph'&&<section role="tabpanel" id="research-map-section-graph" aria-labelledby="research-map-tab-graph" tabIndex={0}>
   {loops.length>0&&<div className="map-loop-picker"><ComposerSelect variant="form" label="自主研究记录" value={loop?.id||''} options={loops.map((l,i)=>({value:l.id,label:`第 ${loops.length-i} 次 · ${l.title} · ${loopLabels[l.state]||l.state}`}))} onChange={setSelectedLoop}/>{loop&&<span className={'status-text status-'+statusTone(loop.state)}>{loopLabels[loop.state]||loop.state}</span>}</div>}
   {loop?<ResearchGraphPanel key={pid+':'+loop.id} cid={loop.conversation_id} loopId={loop.id} onConversation={onConversation} onArtifact={onArtifact} renderRelated={onInnovation?node=><div className="rw-buttons"><button className="outline-button" onClick={()=>onInnovation(loop.id,node.id)}>在创新方案中查看关联证据</button></div>:undefined}/>:<div className="map-no-graph"><h2>自主研究图谱</h2><p>当前项目还没有自主研究记录。</p></div>}
  </section>}
  {data&&data.notices.length>0&&<details className="map-notices"><summary>来源核对提示（{data.notices.length}）</summary><ul>{data.notices.map((n,i)=><li key={i}>{n}</li>)}</ul></details>}
 </div></section>;
}
