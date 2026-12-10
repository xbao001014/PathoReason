import {useEffect,useLayoutEffect,useId,useMemo,useRef,useState,type ReactNode} from 'react';
import {createPortal} from 'react-dom';
import {ReadState} from './ReadState';
import {ComposerSelect} from './ComposerSelect';
import {statusTone} from './status';
import {subscribeResearchGraph,refreshResearchGraph} from './researchGraphFeed';
import type {GraphNode,GraphSnapshot} from './researchGraphFeed';
import './research-graph.css';
import {graphFocus} from './researchGraphFocus';
import {graphLayout,historicalGraphEdge,NODE_WIDTH,NODE_HEIGHT} from './researchGraphLayout';

const kinds:Record<string,string>={baseline:'基线',hypothesis:'假设',plan:'方案',experiment:'实验',review:'复盘',decision:'决策',knowledge:'研究记忆'};
const states:Record<string,string>={draft:'草案',registered:'已登记',queued:'排队中',running:'运行中',waiting_resource:'等待资源',stopping:'正在停止',completed:'已完成',failed:'执行失败',stopped:'已停止',paused:'已暂停',cancelled:'已取消',budget_exhausted:'训练额度耗尽',needs_reconciliation:'待核对',unknown:'未知'};
const evidence:Record<string,string>={unverified:'证据未核验',verified:'来源已核验',missing:'证据缺失',changed:'证据已变化',comparison_mismatch:'比较不匹配'};
const assessments:Record<string,string>={not_assessed:'尚未评价',preliminary_support:'初步支持',not_supported:'不支持',indeterminate:'不可判定',needs_confirmation:'需要确认'};
const contentNames:Record<string,string>={observation:'观测事实',explanation:'机制解释',competing_explanations:'竞争解释',discriminating_question:'判别问题',baseline_relevance:'与主基线的关系',differences:'与历史方案的区别',changed:'改变项',fixed:'固定项',controls:'对照',readouts:'机制读数',expected_seconds:'预计耗时',stop_conditions:'分支停止条件',observations:'新观测',evidence_validity:'证据有效性',hypothesis_change:'假设变化',missing_controls:'缺少的对照',next_questions:'后续问题',expected_information:'预期减少的不确定性',deferred:'暂缓方向',statement:'知识条目',category:'类别',applicability:'适用条件',supersedes:'修订来源',conclusion:'原始复盘',next_action:'下一动作',selected:'所选方案',level:'记忆层级',method_kind:'方法定位',action:'所选动作',parent_model:'父模型及比较单元',claim_scope:'判读范围',attribution:'归因',matched_controls:'匹配对照',matched_slots_verified:'种子与划分的必要匹配'};
const seconds=(v:unknown)=>typeof v==='number'?v>=3600?`${(v/3600).toFixed(1)} 小时`:`${Math.ceil(v/60)} 分钟`:'未记录';
type Position={x:number;y:number};
const relations:Record<string,string>={derives:'派生',supports:'支持',questions:'质疑',reuses:'复用',needs_evidence:'待补证据',supersedes:'修订'};

const valueLabels:Record<string,string>={measurement_failure:'测量或读数失效',engineering_failure:'工程执行失败',comparison_mismatch:'比较不匹配',incomplete:'证据不完整',valid:'可用于当前配置判读',routine_optimization:'常规优化',known_mechanism_adaptation:'已知机制适配',mechanism_hypothesis:'待验证机制假设',experiment:'实验记录',branch:'分支总结',cumulative:'累计记忆',observation:'观测',implementation_issue:'实现问题',comparison_limit:'比较限制',configuration:'当前配置',method_effect:'方法效应',mechanism:'机制',seed_noise:'种子噪声',none:'不作归因',deepen:'深化',add_control:'补充对照',repair_measurement:'修复测量',confirm:'确认',backtrack:'回到父方向',explore:'探索新分支'};
function describe(value:unknown):string{if(typeof value==='string')return valueLabels[value]||value;if(value==null)return '未记录';if(Array.isArray(value))return value.map(describe).join('；');if(typeof value==='object')return Object.entries(value).map(([k,v])=>`${k}：${describe(v)}`).join('；');return String(value);}
function CompactFacts({node}:{node:GraphNode}){const f=node.facts as {metric?:{mean:number};delta?:number|null;current?:{last_epoch?:number|null};needs_review?:boolean};return <div className="research-compact-facts">{f.metric&&<span className="research-node-metric">{f.metric.mean.toFixed(4)}{f.delta!=null&&<small>Δ {f.delta>=0?'+':''}{f.delta.toFixed(4)}</small>}</span>}<div className="research-compact-state"><span className={'status-text status-'+statusTone(node.execution_state)}>{states[node.execution_state]}</span>{['changed','missing','comparison_mismatch'].includes(node.evidence_state)&&<span className="status-text status-warning">{evidence[node.evidence_state]}</span>}{f.needs_review?<span>待复盘</span>:node.assessment!=='not_assessed'?<span>{assessments[node.assessment]}</span>:null}{f.current?.last_epoch!=null&&<span>Epoch {f.current.last_epoch}</span>}</div></div>;}
function NodeFacts({node}:{node:GraphNode}){const f=node.facts as {metric?:{mean:number};delta?:number|null;actual_seconds?:number;estimated_seconds?:number;current?:{last_epoch?:number|null};needs_review?:boolean};return <>
 <div className="research-node-status"><span className={'status-text status-'+statusTone(node.execution_state)}>{states[node.execution_state]}</span><span>{evidence[node.evidence_state]}</span><span>{assessments[node.assessment]}</span></div>
 {f.metric&&<p>验证指标 {f.metric.mean.toFixed(4)}{f.delta!=null?` · Δ ${f.delta>=0?'+':''}${f.delta.toFixed(4)}`:node.type==='experiment'?' · 不作基线差值比较':''}</p>}
 {f.actual_seconds!=null&&<p>已用 {seconds(f.actual_seconds)}{f.estimated_seconds!=null?` · 计划 ${seconds(f.estimated_seconds)}`:''}</p>}
 {f.current?.last_epoch!=null&&<p>已上报 Epoch {f.current.last_epoch}</p>}{f.needs_review&&<p>待复盘</p>}
 </>;}

type ResearchGraphProps={cid:string;loopId?:string;onConversation:(cid:string)=>void;onArtifact:(id:string)=>void;embedded?:boolean;selectedNodeId?:string|null;onSelectNode?:(id:string|null)=>void;onSnapshot?:(snapshot:GraphSnapshot|null)=>void;renderRelated?:(node:GraphNode)=>ReactNode};
export function ResearchGraphPanel({cid,loopId,onConversation,onArtifact,embedded=false,selectedNodeId,onSelectNode,onSnapshot,renderRelated}:ResearchGraphProps){
 const viewport=useRef<HTMLDivElement>(null),listViewport=useRef<HTMLDivElement>(null),detailFocus=useRef<HTMLElement>(null),selectionFocus=useRef<HTMLElement|null>(null),selectionNeedsFocus=useRef(false),titleId=useId();
 const [snapshot,setSnapshot]=useState<GraphSnapshot|null>(null),[error,setError]=useState(''),[selected,setSelected]=useState(''),[detail,setDetail]=useState<{node:GraphNode;versions:GraphNode[];has_more?:boolean;next_before?:number|null}|null>(null),[detailError,setDetailError]=useState('');
 const [refreshing,setRefreshing]=useState(false),[historyOpen,setHistoryOpen]=useState(false),[historyRefresh,setHistoryRefresh]=useState(0);
 const [query,setQuery]=useState(''),[type,setType]=useState(''),[state,setState]=useState(''),[assessment,setAssessment]=useState(''),[semantic,setSemantic]=useState(false),[list,setList]=useState(()=>embedded||matchMedia('(max-width:700px)').matches),[follow,setFollow]=useState(false),[zoom,setZoom]=useState(1),[collapsed,setCollapsed]=useState<Set<string>>(new Set()),[limit,setLimit]=useState(100),[acknowledged,setAcknowledged]=useState<Set<string>>(new Set());
 const [preview,setPreview]=useState(''),[branchOnly,setBranchOnly]=useState(false),[motion,setMotion]=useState(false),[pageVisible,setPageVisible]=useState(()=>!document.hidden),[cameraTarget,setCameraTarget]=useState<{id:string}|null>(null);
 const [fullscreen,setFullscreen]=useState(false),[fullscreenFilters,setFullscreenFilters]=useState(false),[panning,setPanning]=useState(false),[canvasSize,setCanvasSize]=useState({width:640,height:440});
 const [mount]=useState(()=>document.createElement('div'));
 const inlineHost=useRef<HTMLDivElement>(null),fullDialog=useRef<HTMLDialogElement>(null),fullscreenToggle=useRef<HTMLButtonElement>(null),wasFullscreen=useRef(false),previousList=useRef(false);
 const readingCenter=useRef<{x:number;y:number}|null>(null),mountedViewport=useRef<HTMLDivElement|null>(null);
 const padX=canvasSize.width/2,padY=canvasSize.height/2;
 useLayoutEffect(()=>{mount.className='research-graph-mount';inlineHost.current?.appendChild(mount);return()=>mount.remove();},[mount]);
 useLayoutEffect(()=>{
  if(!fullscreen&&!wasFullscreen.current)return;wasFullscreen.current=fullscreen;
  const dialog=fullDialog.current!,host=inlineHost.current!,root=document.documentElement,previousOverflow=root.style.overflow;
  if(fullscreen){dialog.appendChild(mount);dialog.showModal();root.style.overflow='hidden';}else{host.appendChild(mount);}
  let nextFrame=0;const frame=requestAnimationFrame(()=>{nextFrame=requestAnimationFrame(()=>{const v=viewport.current,c=readingCenter.current;if(v&&c)v.scrollTo({left:c.x*zoom,top:c.y*zoom,behavior:'instant'});if(fullscreen)v?.focus({preventScroll:true});else fullscreenToggle.current?.focus({preventScroll:true});});});
  return()=>{cancelAnimationFrame(frame);cancelAnimationFrame(nextFrame);if(dialog.open)dialog.close();if(host.isConnected)host.appendChild(mount);root.style.overflow=previousOverflow;};
 },[fullscreen,mount]);
 useLayoutEffect(()=>{const v=viewport.current;if(!v)return;const update=()=>setCanvasSize(old=>old.width===v.clientWidth&&old.height===v.clientHeight?old:{width:v.clientWidth,height:v.clientHeight});update();const observer=new ResizeObserver(update);observer.observe(v);return()=>observer.disconnect();},[list,fullscreen,snapshot?.loop_id]);
 // Half-viewport margins preserve the world center when the viewport changes.
 // Initialize once after the first snapshot and its measured margins are ready.
 useLayoutEffect(()=>{const v=viewport.current;if(!v||mountedViewport.current===v||Math.abs(padX-v.clientWidth/2)>1||Math.abs(padY-v.clientHeight/2)>1)return;v.scrollTo({left:padX,top:padY,behavior:'instant'});mountedViewport.current=v;},[padX,padY,list,snapshot?.loop_id]);
 function toggleFullscreen(){const v=viewport.current;const position=selected?positions.current.get(selected):undefined;readingCenter.current=v?{x:(v.scrollLeft-padX+v.clientWidth/2)/zoom,y:(v.scrollTop-padY+v.clientHeight/2)/zoom}:position?{x:position.x+NODE_WIDTH/2,y:position.y+NODE_HEIGHT/2}:null;setCameraTarget(null);setPreview('');setPanning(false);pan.current=null;if(!fullscreen){previousList.current=list;setList(false);setFullscreenFilters(false);}else setList(previousList.current);setFullscreen(v=>!v);}
 const restoringFocus=useRef(false);
 useEffect(()=>{const update=()=>setPageVisible(!document.hidden);document.addEventListener('visibilitychange',update);return()=>document.removeEventListener('visibilitychange',update);},[]);
 const pan=useRef<{x:number;y:number;left:number;top:number}|null>(null);
 const positions=useRef(new Map<string,Position>()),layoutLoop=useRef(''),first=useRef(true);
 useEffect(()=>subscribeResearchGraph(cid,result=>{setError(result.error);setRefreshing(result.refreshing);if(!result.snapshot){setSnapshot(null);return;}if(result.snapshot){const next=result.snapshot;setSnapshot(old=>old?.loop_id===next.loop_id&&old.graph_revision>next.graph_revision?old:next);
  if(first.current){first.current=false;setAcknowledged(new Set(next.nodes.map(n=>n.id)));if(next.nodes.length>80)setCollapsed(new Set(next.nodes.filter(n=>n.type==='hypothesis').map(n=>n.id)));}
 }} ,loopId),[cid,loopId]);
 useEffect(()=>{onSnapshot?.(snapshot);},[snapshot,onSnapshot]);
 useEffect(()=>{setLimit(100);},[query,type,state,assessment]);
 useEffect(()=>{setSelected('');setPreview('');setBranchOnly(false);setCameraTarget(null);setDetail(null);if(snapshot){setAcknowledged(new Set(snapshot.nodes.map(n=>n.id)));if(snapshot.nodes.length>80)setCollapsed(new Set(snapshot.nodes.filter(n=>n.type==='hypothesis').map(n=>n.id)));}},[snapshot?.loop_id]);
 const nodes=snapshot?.nodes||[],nodeMap=useMemo(()=>new Map(nodes.map(n=>[n.id,n])),[nodes]);
 const children=useMemo(()=>{const map=new Map<string,string[]>();for(const n of nodes)if(n.parent_id)map.set(n.parent_id,[...(map.get(n.parent_id)||[]),n.id]);return map;},[nodes]);
 const focusId=selected||preview,focus=useMemo(()=>graphFocus(nodeMap,snapshot?.edges||[],focusId),[nodeMap,snapshot?.edges,focusId]);
 const nodeRole=(id:string)=>id===focusId?'selected':focus.upstream.has(id)?'upstream':focus.downstream.has(id)?'downstream':focusId?'other':'';
 const roleName=(id:string)=>id===selected?'选中':id===preview&&!selected?'预览':focus.upstream.has(id)?'上游':focus.downstream.has(id)?'后续':'';
 const visible=useMemo(()=>nodes.filter(n=>{if(branchOnly&&selected&&!focus.related.has(n.id))return false;if(type&&n.type!==type||state&&n.execution_state!==state||assessment&&n.assessment!==assessment)return false;
  if(query&&!`${n.title} ${n.public_summary} ${n.id}`.toLocaleLowerCase().includes(query.toLocaleLowerCase()))return false;
  if(query||type||state||assessment)return true;
  let parent=n.parent_id;const seen=new Set<string>();while(parent&&!seen.has(parent)){seen.add(parent);if(collapsed.has(parent))return false;parent=nodeMap.get(parent)?.parent_id||null;}return true;
 }),[nodes,nodeMap,collapsed,query,type,state,assessment,branchOnly,selected,focus]);
 if(snapshot&&layoutLoop.current!==snapshot.loop_id){positions.current.clear();layoutLoop.current=snapshot.loop_id;}
 positions.current=graphLayout(nodes,positions.current);
 const width=Math.max(640,...visible.map(n=>(positions.current.get(n.id)?.x||0)+NODE_WIDTH+32)),height=Math.max(440,...visible.map(n=>(positions.current.get(n.id)?.y||0)+NODE_HEIGHT+32));
 const chosen=selected?nodeMap.get(selected):undefined,shown=detail?.node.id===selected&&detail.node.revision>=(chosen?.revision||0)?detail.node:chosen;
 const newlyAdded=nodes.filter(n=>!acknowledged.has(n.id));
 function choose(id:string,notify=true){if(!nodeMap.has(id))return;selectionFocus.current=document.activeElement as HTMLElement;selectionNeedsFocus.current=notify;setSelected(id);setPreview('');setCameraTarget({id});if(notify)onSelectNode?.(id);}
 function clearFocus(notify=true){setSelected('');setPreview('');setBranchOnly(false);setCameraTarget(null);const view=viewport.current;if(view)view.scrollTo({left:view.scrollLeft,top:view.scrollTop,behavior:'instant'});if(notify){onSelectNode?.(null);restoringFocus.current=true;selectionFocus.current?.focus({preventScroll:true});restoringFocus.current=false;}}
 const locate=(id:string|null|undefined,notify=true)=>{if(!id||!nodeMap.has(id))return;setQuery('');setType('');setState('');setAssessment('');setLimit(Math.max(100,nodes.findIndex(n=>n.id===id)+1));choose(id,notify);const node=nodeMap.get(id)!;setCollapsed(old=>{const next=new Set(old);let p=node.parent_id;const seen=new Set<string>();while(p&&!seen.has(p)){seen.add(p);next.delete(p);p=nodeMap.get(p)?.parent_id||null;}return next;});};
 useEffect(()=>{if(selectedNodeId===undefined)return;if(selectedNodeId===null){if(selected)clearFocus(false);}else if(nodeMap.has(selectedNodeId)&&selected!==selectedNodeId)locate(selectedNodeId,false);},[selectedNodeId,nodes]);
 useEffect(()=>{if(!cameraTarget)return;let frame=0;const firstFrame=requestAnimationFrame(()=>{frame=requestAnimationFrame(()=>{
  const behavior=matchMedia('(prefers-reduced-motion:reduce)').matches?'instant':'smooth';
  if(list){const view=listViewport.current,row=view&&[...view.querySelectorAll<HTMLElement>('[data-node-id]')].find(n=>n.dataset.nodeId===cameraTarget.id);if(view&&row)view.scrollTo({top:view.scrollTop+row.getBoundingClientRect().top-view.getBoundingClientRect().top-12,behavior});return;}
  const p=positions.current.get(cameraTarget.id),view=viewport.current;if(!p||!view)return;view.scrollTo({left:(p.x+NODE_WIDTH/2)*zoom,top:(p.y+NODE_HEIGHT/2)*zoom,behavior});
 });});return()=>{cancelAnimationFrame(firstFrame);cancelAnimationFrame(frame);};},[cameraTarget,list]);
 function previewNode(id:string){if(!selected&&!restoringFocus.current)setPreview(id);}
 function focusBranch(){setBranchOnly(v=>!v);setQuery('');setType('');setState('');setAssessment('');setCollapsed(old=>new Set([...old].filter(id=>!focus.related.has(id))));setCameraTarget({id:selected});}
 useEffect(()=>{if(follow&&snapshot?.current_node_id)locate(snapshot.current_node_id);},[snapshot?.current_node_id,follow]);
 useEffect(()=>{if(!selected||embedded&&!selectionNeedsFocus.current)return;const stacked=embedded&&!fullscreen?(inlineHost.current?.clientWidth||window.innerWidth)<950:window.innerWidth<=900;detailFocus.current?.focus({preventScroll:!stacked});if(embedded&&stacked&&!fullscreen)detailFocus.current?.scrollIntoView({block:'start'});},[selected]);
 useEffect(()=>{setHistoryOpen(false);setDetail(null);setDetailError('');},[selected]);
 useEffect(()=>{if(!selected||!historyOpen)return;let live=true;const controller=new AbortController();setDetail(null);setDetailError('');
  fetch('/api/v2/conversations/'+encodeURIComponent(cid)+'/innovation-loop/graph/nodes/'+encodeURIComponent(selected)+(loopId?'?loop_id='+encodeURIComponent(loopId):''),{signal:controller.signal,cache:'no-store'}).then(async r=>{if(!r.ok)throw new Error('节点详情读取失败，请重新选择节点。');return r.json();}).then(value=>{if(live&&value.node.id===selected)setDetail(value);}).catch(e=>{if(live&&e.name!=='AbortError')setDetailError(e.message);});
  return()=>{live=false;controller.abort();};
 },[cid,loopId,selected,chosen?.revision,historyOpen,historyRefresh]);
 function toggle(id:string){setCollapsed(old=>{const next=new Set(old);next.has(id)?next.delete(id):next.add(id);return next;});}
 function fit(){if(viewport.current){setZoom(Math.max(.25,Math.min(1,viewport.current.clientWidth/width)));viewport.current.scrollTo({left:padX,top:padY});}}
 const visibleIds=new Set(visible.map(n=>n.id));
 const graph=<section className={'research-graph'+(embedded?' is-embedded':'')+(fullscreen?' is-fullscreen':'')+(fullscreenFilters?' show-fullscreen-filters':'')+(motion&&pageVisible?' has-flow-motion':'')} data-focus-node={focusId||undefined} aria-labelledby={titleId} onKeyDown={e=>{if(!e.defaultPrevented&&e.key==='Escape'){if(selected){e.preventDefault();e.stopPropagation();clearFocus();}else if(fullscreen){e.preventDefault();e.stopPropagation();toggleFullscreen();}}}}>
  <header className="research-graph-heading"><div><span className="map-eyebrow">{embedded?'方向、实验与复盘':'02 · 自主研究'}</span><h2 id={titleId}>研究图谱</h2></div></header>
  {error&&<ReadState state="error" label="暂时无法读取研究图谱" detail={error} busy={refreshing} onRetry={()=>refreshResearchGraph(cid,loopId)} retryLabel="重试" compact/>}
  {!snapshot&&!error&&<ReadState label="正在读取研究图谱…"/>}
  {snapshot&&refreshing&&!error&&<ReadState state="refreshing" label="正在核对最新状态…" compact/>}
  {snapshot&&<>
   {snapshot.loop_state==='finishing'&&snapshot.loop_reason==='time_exhausted'&&<p role="status">预算已到，当前实验继续完成；不再启动新运行或模型复盘。</p>}
   {snapshot.loop_state==='time_exhausted'&&<p>研究预算已耗尽，已有实验和未完成复盘保留。</p>}
   {snapshot.strategy==='planning'&&<p>项目方案树 · 方案与草案可独立登记，训练需另行准备和授权。</p>}
   <div className="research-graph-tools">
    <label className="research-search">搜索节点<input type="search" value={query} onChange={e=>setQuery(e.target.value)} placeholder="问题、结果或节点名称"/></label>
    <ComposerSelect variant="form" label="节点类型" value={type} options={[{value:'',label:'全部类型'},...Object.entries(kinds).map(([value,label])=>({value,label}))]} onChange={setType}/>
    <details className="research-extra-filters"><summary>更多筛选{state||assessment?' · 已启用':''}</summary><div>
    <ComposerSelect variant="form" label="执行状态" value={state} options={[{value:'',label:'全部执行状态'},...Object.entries(states).map(([value,label])=>({value,label}))]} onChange={setState}/>
    <ComposerSelect variant="form" label="科研判断" value={assessment} options={[{value:'',label:'全部科研判断'},...Object.entries(assessments).map(([value,label])=>({value,label}))]} onChange={setAssessment}/>
    </div></details>
   </div>
   <div className="research-graph-actions">
    <div className="research-content-actions" role="group" aria-label="图谱内容导航">
     <button type="button" onClick={()=>onConversation(cid)}>返回研究对话 ↗</button>
     {fullscreen&&<button type="button" aria-expanded={fullscreenFilters} onClick={()=>setFullscreenFilters(v=>!v)}>筛选节点</button>}
     {snapshot.current_node_id&&<button type="button" onClick={()=>locate(snapshot.current_node_id)}>当前实验</button>}
     <button type="button" onClick={()=>locate(snapshot.best_node_id)}>最好可比结果</button>
     {selected&&<button type="button" onClick={()=>locate(selected)}>定位选中节点</button>}
     {newlyAdded.length>0&&<button type="button" onClick={()=>{setAcknowledged(new Set(nodes.map(n=>n.id)));locate(newlyAdded.at(-1)?.id);}}>新增 {newlyAdded.length} 个节点</button>}
     {selected&&<><button type="button" aria-pressed={branchOnly} onClick={focusBranch}>{branchOnly?'恢复全图':'只看此分支'}</button><button type="button" onClick={()=>clearFocus()}>取消聚焦</button></>}
     <label><input type="checkbox" checked={semantic} onChange={e=>setSemantic(e.target.checked)}/>证据关系</label>
    </div>
    <div className="research-view-actions" role="group" aria-label="图谱功能设置">
     {snapshot.current_node_id&&<label><input type="checkbox" checked={follow} onChange={e=>setFollow(e.target.checked)}/>跟随当前分支</label>}
     {!list&&<><button type="button" aria-pressed={motion} title="沿已记录派生关系展示阅读方向" onClick={()=>setMotion(v=>!v)}>流向动效</button>
      <div className="research-zoom-controls" role="group" aria-label="图谱缩放"><button type="button" aria-label="缩小图谱" onClick={()=>setZoom(v=>Math.max(.25,v-.15))}>−</button><span>{Math.round(zoom*100)}%</span><button type="button" aria-label="放大图谱" onClick={()=>setZoom(v=>Math.min(2,v+.15))}>＋</button><button type="button" onClick={fit}>适应宽度</button></div>
     </>}
     <button type="button" onClick={()=>setList(v=>!v)}>{list?'切换画布':'切换列表'}</button>
     <button type="button" ref={fullscreenToggle} className="research-fullscreen-toggle" onClick={toggleFullscreen} aria-label={fullscreen?'退出全屏画布':'全屏展示研究图谱'}><span aria-hidden="true">{fullscreen?'⤡':'⛶'}</span>{fullscreen?'退出全屏':'全屏画布'}</button>
    </div>
   </div>
   <div className="research-flow-guide"><span><i aria-hidden="true">↓</i> 派生方向</span><span><i aria-hidden="true">◎</i> 选中查看上下游</span>{semantic&&<span className="research-history-key">┄ 证据 / 历史关系</span>}</div>
   {selected&&chosen&&<div className="research-focus-bar" aria-label="选中分支" role="status"><div><span className="research-focus-label">当前焦点</span><strong>{chosen.title}</strong><span className="research-focus-count">已记录上游 {focus.upstream.size} · 后续 {focus.downstream.size}</span></div></div>}
   <div className={'research-graph-body'+(shown?' has-detail':'')}>
    {list?<div className="research-list-frame"><div ref={listViewport} className="research-graph-list research-graph-scroll"><ol aria-label="研究图谱节点列表">{visible.slice(0,limit).map(n=><li key={n.id} data-node-id={n.id} data-focus-role={nodeRole(n.id)}>
      <button type="button" className="research-node-select" aria-pressed={selected===n.id} onFocus={()=>previewNode(n.id)} onBlur={()=>setPreview('')} onClick={()=>choose(n.id)}><span>{kinds[n.type]} · {n.title}</span>{roleName(n.id)&&<span className="research-focus-role">{roleName(n.id)}</span>}</button>
      <NodeFacts node={n}/><p>{n.public_summary}</p>{!n.parent_known&&<p>历史父方向未记录</p>}{n.parent_id&&<p>上级：{nodeMap.get(n.parent_id)?.title||'来源未记录'}</p>}
      {!!children.get(n.id)?.length&&<button type="button" aria-expanded={!collapsed.has(n.id)} onClick={()=>toggle(n.id)}>{collapsed.has(n.id)?'展开分支':'折叠分支'}</button>}
     </li>)}</ol>{visible.length>limit&&<button type="button" onClick={()=>setLimit(v=>v+100)}>加载更多节点（还有 {visible.length-limit} 个）</button>}</div></div>:
     <div className="research-canvas-frame"><div className={'research-graph-viewport research-graph-scroll'+(panning?' is-panning':'')} ref={viewport} tabIndex={0} aria-label="研究图谱画布，在节点外的空白处拖动，或使用滚动与方向键" onPointerDown={e=>{
      const v=e.currentTarget,r=v.getBoundingClientRect();if(e.pointerType!=='mouse'||e.button!==0||(e.target as Element).closest('.research-graph-node,button,input,a')||e.clientX>=r.left+v.clientLeft+v.clientWidth||e.clientY>=r.top+v.clientTop+v.clientHeight)return;
      setCameraTarget(null);v.scrollTo({left:v.scrollLeft,top:v.scrollTop,behavior:'instant'});setPreview('');pan.current={x:e.clientX,y:e.clientY,left:v.scrollLeft,top:v.scrollTop};setPanning(true);v.setPointerCapture(e.pointerId);v.focus({preventScroll:true});e.preventDefault();
     }} onPointerMove={e=>{if(pan.current){e.currentTarget.scrollLeft=pan.current.left+pan.current.x-e.clientX;e.currentTarget.scrollTop=pan.current.top+pan.current.y-e.clientY;}}} onPointerUp={e=>{pan.current=null;setPanning(false);if(e.currentTarget.hasPointerCapture(e.pointerId))e.currentTarget.releasePointerCapture(e.pointerId);}} onPointerCancel={()=>{pan.current=null;setPanning(false);}} onLostPointerCapture={()=>{pan.current=null;setPanning(false);}}>
      <div style={{width:width*zoom+2*padX,height:height*zoom+2*padY,position:'relative'}}><div className="research-graph-stage" style={{width,height,left:padX,top:padY,transform:`scale(${zoom})`}}>
       <svg width={width} height={height} aria-hidden="true"><defs><pattern id={titleId+'-grid'} width="24" height="24" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r="1" className="research-grid-dot"/></pattern><marker id={titleId+'-focus-arrow'} viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 1 1 L 8 5 L 1 9" className="research-focus-arrow"/></marker><marker id={titleId+'-arrow'} viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse"><path d="M 1 1 L 8 5 L 1 9" className="research-arrow"/></marker></defs><rect width={width} height={height} fill={'url(#'+titleId+'-grid)'}/>{snapshot.edges.filter(e=>visibleIds.has(e.source_id)&&visibleIds.has(e.target_id)&&((e.relation==='derives'&&!historicalGraphEdge(e,nodeMap))||semantic)).map(e=>{const a=positions.current.get(e.source_id),b=positions.current.get(e.target_id);if(!a||!b)return null;const historical=historicalGraphEdge(e,nodeMap),trunk=e.relation==='derives'&&!historical,highlighted=focus.edgeIds.has(e.id);let x=a.x+NODE_WIDTH/2,y=a.y+NODE_HEIGHT,tx=b.x+NODE_WIDTH/2,ty=b.y,path=`M ${x} ${y} C ${x} ${y+36},${tx} ${ty-36},${tx} ${ty-5}`;
       if(!trunk&&a.x!==b.x){const right=a.x<b.x;x=a.x+(right?NODE_WIDTH:0);y=a.y+NODE_HEIGHT/2;tx=b.x+(right?0:NODE_WIDTH);ty=b.y+NODE_HEIGHT/2;const offset=right?36:-36;path=`M ${x} ${y} C ${x+offset} ${y},${tx-offset} ${ty},${tx} ${ty}`;}
       let labelX=(x+tx)/2+8,labelY=(y+ty)/2-8;
       if(historical&&a.y===b.y){x=a.x+NODE_WIDTH/2;y=a.y;tx=b.x+NODE_WIDTH/2;ty=b.y;const lane=Math.max(18,a.y-24);path=`M ${x} ${y} L ${x} ${lane} L ${tx} ${lane} L ${tx} ${ty-5}`;labelX=(x+tx)/2-90;labelY=lane-6;}
       const label=(historical?'历史':'')+(relations[e.relation]||e.relation)+(historical?` · v${e.source_revision} → v${e.target_revision}`:'');return <g key={e.id} className={(trunk?'research-trunk':'research-semantic')+(highlighted?' is-highlighted':focusId?' is-unrelated':'')} data-relation-state={historical?'historical':'current'}><path markerEnd={'url(#'+titleId+(highlighted||trunk&&!focusId?'-focus-arrow)':'-arrow)')} d={path}/>{trunk&&(!focusId||highlighted)&&<path className="research-flow-trace" d={path}/>}{!trunk&&<text x={labelX} y={labelY}>{label}</text>}</g>;})}</svg>
       {visible.map(n=>{const p=positions.current.get(n.id)!;return <article key={n.id} data-node-id={n.id} data-focus-role={nodeRole(n.id)} onPointerEnter={e=>{if(e.pointerType==='mouse'&&!pan.current)previewNode(n.id);}} onPointerLeave={()=>setPreview('')} className={'research-graph-node'+(selected===n.id?' is-selected':'')+(snapshot.current_node_id===n.id?' is-current':'')} style={{left:p.x,top:p.y}}>
        <div className="research-node-type"><span className="research-kind-mark" aria-hidden="true">{({baseline:'◇',hypothesis:'?',plan:'▤',experiment:'▷',review:'≋',decision:'⑂',knowledge:'▧'} as Record<string,string>)[n.type]}</span>{kinds[n.type]}{n.disposition==='deferred'?' · 已暂缓':''}</div><button type="button" className="research-node-select" title={n.title} aria-label={'查看'+n.title} aria-pressed={selected===n.id} onFocus={()=>previewNode(n.id)} onBlur={()=>setPreview('')} onClick={()=>choose(n.id)}>{n.title}</button>
        {roleName(n.id)&&<span className="research-focus-role">{roleName(n.id)}</span>}<p className="research-node-summary">{n.public_summary}</p><CompactFacts node={n}/>
        {!!children.get(n.id)?.length&&<button type="button" aria-expanded={!collapsed.has(n.id)} onClick={()=>toggle(n.id)}>{collapsed.has(n.id)?'展开分支':'折叠分支'}</button>}
       </article>;})}
      </div></div>
     </div></div>}
    {shown&&<div className="research-detail-frame"><aside ref={detailFocus} tabIndex={-1} className="research-graph-detail research-graph-scroll" aria-label="节点详情"><div className="research-detail-heading"><h3>{shown.title}</h3><button type="button" onClick={()=>clearFocus()}>收起详情</button></div><NodeFacts node={shown}/><p>{shown.public_summary}</p>{!shown.parent_known&&<p>历史父方向未记录</p>}
     {renderRelated?.(shown)}
     <dl>{Object.entries(shown.content).filter(([k])=>k!=='kind'&&k!=='parent_ref').map(([k,v])=><div key={k}><dt>{contentNames[k]||k}</dt><dd>{k==='expected_seconds'?seconds(v):describe(v)}</dd></div>)}</dl>
     {shown.limitations.length>0&&<><h4>限制与未排除的解释</h4><ul>{shown.limitations.map((v,i)=><li key={i}>{v}</li>)}</ul></>}
     <h4>来源与版本</h4><p>{shown.origin==='agent'?'研究 Agent 记录':'宿主事实投影'} · 节点版本 {shown.revision} · {shown.assessment_by?'科研评价来自研究 Agent':'未新增科研评价'}</p>
     <ul>{shown.source_refs.map((r,i)=><li key={i}>{r.kind}：{r.kind==='node'?<button type="button" onClick={()=>locate(r.id)}>{nodeMap.get(r.id)?.title||r.id}</button>:r.kind==='artifact'?<button type="button" onClick={()=>onArtifact(r.id)}>查看产物 ↗</button>:<span>{r.id}</span>}{r.revision!=null?` · v${r.revision}`:''}{r.sha256&&<span className="research-source-sha"> SHA256 {r.sha256}</span>}</li>)}</ul>
     {semantic&&<><h4>证据关联</h4><ul>{snapshot.edges.filter(e=>(e.relation!=='derives'||historicalGraphEdge(e,nodeMap))&&(e.source_id===shown.id||e.target_id===shown.id)).map(e=><li key={e.id}>{historicalGraphEdge(e,nodeMap)?'历史':''}{relations[e.relation]||e.relation}：{e.public_summary}（v{e.source_revision} → v{e.target_revision}）</li>)}</ul></>}
     {shown.type==='experiment'&&<details><summary>实验计划、运行与尝试</summary><pre>{JSON.stringify(shown.facts,null,2)}</pre></details>}
     <details key={selected} onToggle={e=>{if(e.currentTarget.open)setHistoryOpen(true);}}><summary>修订历史{detail?`（${detail.versions.length}）`:""}</summary>{historyOpen&&!detail&&!detailError&&<ReadState label="正在读取修订历史…" compact/>}{detailError&&<ReadState state="error" label="修订历史读取未完成" detail={detailError} onRetry={()=>setHistoryRefresh(v=>v+1)} compact/>}{detail&&<>{detail.versions.map(v=><div key={v.revision}><strong>v{v.revision}</strong><p>{v.public_summary}</p><p>{v.limitations.join('；')}</p></div>)}{detail.has_more&&<button type="button" onClick={()=>{const id=selected;fetch('/api/v2/conversations/'+encodeURIComponent(cid)+'/innovation-loop/graph/nodes/'+encodeURIComponent(id)+'?before='+detail.next_before+(loopId?'&loop_id='+encodeURIComponent(loopId):''),{cache:'no-store'}).then(async r=>{if(!r.ok)throw new Error('旧版本读取失败');return r.json();}).then(value=>setDetail(old=>old?.node.id===id?{...old,versions:[...old.versions,...value.versions],has_more:value.has_more,next_before:value.next_before}:old)).catch(e=>setDetailError(e.message));}}>查看更早版本</button>}</>}</details>
    </aside></div>}
   </div>
   {!visible.length&&<p role="status">没有匹配的节点。</p>}
   <footer>{nodes.length} 个节点 · 图谱修订 {snapshot.graph_revision}</footer>
  </>}
 </section>;
 return <><div className="research-graph-host" ref={inlineHost}/><dialog className="research-graph-fullscreen" ref={fullDialog} aria-labelledby={titleId} onCancel={e=>{e.preventDefault();if(selected)clearFocus();else toggleFullscreen();}}/>{createPortal(graph,mount)}</>;
}
