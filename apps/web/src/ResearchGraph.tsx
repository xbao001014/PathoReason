import {useEffect,useId,useMemo,useRef,useState} from 'react';
import {createPortal} from 'react-dom';
import {ComposerSelect} from './ComposerSelect';
import {statusTone} from './status';
import {subscribeResearchGraph,refreshResearchGraph} from './researchGraphFeed';
import type {GraphNode,GraphSnapshot} from './researchGraphFeed';
import './research-graph.css';

const kinds:Record<string,string>={baseline:'基线',hypothesis:'假设',plan:'方案',experiment:'实验',review:'复盘',decision:'决策',knowledge:'研究记忆'};
const states:Record<string,string>={draft:'草案',registered:'已登记',queued:'排队中',running:'运行中',waiting_resource:'等待资源',stopping:'正在停止',completed:'已完成',failed:'执行失败',stopped:'已停止',paused:'已暂停',cancelled:'已取消',budget_exhausted:'训练额度耗尽',needs_reconciliation:'待核对',unknown:'未知'};
const evidence:Record<string,string>={unverified:'证据未核验',verified:'来源已核验',missing:'证据缺失',changed:'证据已变化',comparison_mismatch:'比较不匹配'};
const assessments:Record<string,string>={not_assessed:'尚未评价',preliminary_support:'初步支持',not_supported:'不支持',indeterminate:'不可判定',needs_confirmation:'需要确认'};
const contentNames:Record<string,string>={observation:'观测事实',explanation:'机制解释',competing_explanations:'竞争解释',discriminating_question:'判别问题',baseline_relevance:'与主基线的关系',differences:'与历史方案的区别',changed:'改变项',fixed:'固定项',controls:'对照',readouts:'机制读数',expected_seconds:'预计耗时',stop_conditions:'分支停止条件',observations:'新观测',evidence_validity:'证据有效性',hypothesis_change:'假设变化',missing_controls:'缺少的对照',next_questions:'后续问题',expected_information:'预期减少的不确定性',deferred:'暂缓方向',statement:'知识条目',category:'类别',applicability:'适用条件',supersedes:'修订来源',conclusion:'原始复盘',next_action:'下一动作',selected:'所选方案',level:'记忆层级',method_kind:'方法定位',action:'所选动作',parent_model:'父模型及比较单元',claim_scope:'判读范围',attribution:'归因',matched_controls:'匹配对照',matched_slots_verified:'种子与划分的必要匹配'};
const seconds=(v:unknown)=>typeof v==='number'?v>=3600?`${(v/3600).toFixed(1)} 小时`:`${Math.ceil(v/60)} 分钟`:'未记录';
type Position={x:number;y:number};

const valueLabels:Record<string,string>={measurement_failure:'测量或读数失效',engineering_failure:'工程执行失败',comparison_mismatch:'比较不匹配',incomplete:'证据不完整',valid:'可用于当前配置判读',routine_optimization:'常规优化',known_mechanism_adaptation:'已知机制适配',mechanism_hypothesis:'待验证机制假设',experiment:'实验记录',branch:'分支总结',cumulative:'累计记忆',observation:'观测',implementation_issue:'实现问题',comparison_limit:'比较限制',configuration:'当前配置',method_effect:'方法效应',mechanism:'机制',seed_noise:'种子噪声',none:'不作归因',deepen:'深化',add_control:'补充对照',repair_measurement:'修复测量',confirm:'确认',backtrack:'回到父方向',explore:'探索新分支'};
function describe(value:unknown):string{if(typeof value==='string')return valueLabels[value]||value;if(value==null)return '未记录';if(Array.isArray(value))return value.map(describe).join('；');if(typeof value==='object')return Object.entries(value).map(([k,v])=>`${k}：${describe(v)}`).join('；');return String(value);}
function NodeFacts({node}:{node:GraphNode}){const f=node.facts as {metric?:{mean:number};delta?:number|null;actual_seconds?:number;estimated_seconds?:number;current?:{last_epoch?:number|null};needs_review?:boolean};return <>
 <div className="research-node-status"><span className={'status-text status-'+statusTone(node.execution_state)}>{states[node.execution_state]}</span><span>{evidence[node.evidence_state]}</span><span>{assessments[node.assessment]}</span></div>
 {f.metric&&<p>验证指标 {f.metric.mean.toFixed(4)}{f.delta!=null?` · Δ ${f.delta>=0?'+':''}${f.delta.toFixed(4)}`:node.type==='experiment'?' · 不作基线差值比较':''}</p>}
 {f.actual_seconds!=null&&<p>已用 {seconds(f.actual_seconds)}{f.estimated_seconds!=null?` · 计划 ${seconds(f.estimated_seconds)}`:''}</p>}
 {f.current?.last_epoch!=null&&<p>已上报 Epoch {f.current.last_epoch}</p>}{f.needs_review&&<p>待复盘</p>}
 </>;}

export function ResearchGraphDialog({cid,onClose}:{cid:string;onClose:()=>void}){
 const dialog=useRef<HTMLDialogElement>(null),viewport=useRef<HTMLDivElement>(null),detailFocus=useRef<HTMLElement>(null),selectionFocus=useRef<HTMLElement|null>(null),returnFocus=useRef(document.activeElement as HTMLElement|null),titleId=useId();
 const [snapshot,setSnapshot]=useState<GraphSnapshot|null>(null),[error,setError]=useState(''),[selected,setSelected]=useState(''),[detail,setDetail]=useState<{node:GraphNode;versions:GraphNode[];has_more?:boolean;next_before?:number|null}|null>(null),[detailError,setDetailError]=useState('');
 const [refreshing,setRefreshing]=useState(false),[historyOpen,setHistoryOpen]=useState(false);
 const [query,setQuery]=useState(''),[type,setType]=useState(''),[state,setState]=useState(''),[assessment,setAssessment]=useState(''),[semantic,setSemantic]=useState(false),[list,setList]=useState(()=>matchMedia('(max-width:700px)').matches),[follow,setFollow]=useState(false),[zoom,setZoom]=useState(1),[collapsed,setCollapsed]=useState<Set<string>>(new Set()),[limit,setLimit]=useState(100),[acknowledged,setAcknowledged]=useState<Set<string>>(new Set());
 const positions=useRef(new Map<string,Position>()),layoutLoop=useRef(''),first=useRef(true);
 useEffect(()=>{dialog.current?.showModal();return()=>returnFocus.current?.focus();},[]);
 useEffect(()=>subscribeResearchGraph(cid,result=>{setError(result.error);setRefreshing(result.refreshing);if(!result.snapshot){setSnapshot(null);return;}if(result.snapshot){const next=result.snapshot;setSnapshot(old=>old?.loop_id===next.loop_id&&old.graph_revision>next.graph_revision?old:next);
  if(first.current){first.current=false;setAcknowledged(new Set(next.nodes.map(n=>n.id)));if(next.nodes.length>80)setCollapsed(new Set(next.nodes.filter(n=>n.type==='hypothesis').map(n=>n.id)));}
 }}),[cid]);
 useEffect(()=>{setLimit(100);},[query,type,state,assessment]);
 useEffect(()=>{setSelected('');setDetail(null);if(snapshot){setAcknowledged(new Set(snapshot.nodes.map(n=>n.id)));if(snapshot.nodes.length>80)setCollapsed(new Set(snapshot.nodes.filter(n=>n.type==='hypothesis').map(n=>n.id)));}},[snapshot?.loop_id]);
 const nodes=snapshot?.nodes||[],nodeMap=useMemo(()=>new Map(nodes.map(n=>[n.id,n])),[nodes]);
 const children=useMemo(()=>{const map=new Map<string,string[]>();for(const n of nodes)if(n.parent_id)map.set(n.parent_id,[...(map.get(n.parent_id)||[]),n.id]);return map;},[nodes]);
 const visible=useMemo(()=>nodes.filter(n=>{if(type&&n.type!==type||state&&n.execution_state!==state||assessment&&n.assessment!==assessment)return false;
  if(query&&!`${n.title} ${n.public_summary} ${n.id}`.toLocaleLowerCase().includes(query.toLocaleLowerCase()))return false;
  if(query||type||state||assessment)return true;
  let parent=n.parent_id;const seen=new Set<string>();while(parent&&!seen.has(parent)){seen.add(parent);if(collapsed.has(parent))return false;parent=nodeMap.get(parent)?.parent_id||null;}return true;
 }),[nodes,nodeMap,collapsed,query,type,state,assessment]);
 if(snapshot&&layoutLoop.current!==snapshot.loop_id){positions.current.clear();layoutLoop.current=snapshot.loop_id;}
 let row=Math.max(-1,...[...positions.current.values()].map(p=>(p.y-24)/360));
 for(const n of nodes){if(positions.current.has(n.id))continue;const parent=n.parent_id?positions.current.get(n.parent_id):undefined;const siblings=n.parent_id?children.get(n.parent_id)||[]:[];
  positions.current.set(n.id,{x:parent?parent.x+360:24,y:parent&&siblings[0]===n.id?parent.y:++row*360+24});}
 const width=Math.max(700,...visible.map(n=>(positions.current.get(n.id)?.x||0)+330)),height=Math.max(400,...visible.map(n=>(positions.current.get(n.id)?.y||0)+340));
 const chosen=selected?nodeMap.get(selected):undefined,shown=detail?.node.id===selected&&detail.node.revision>=(chosen?.revision||0)?detail.node:chosen;
 const newlyAdded=nodes.filter(n=>!acknowledged.has(n.id));
 const locate=(id:string|null|undefined)=>{if(!id)return;setSelected(id);const node=nodeMap.get(id);if(!node)return;setCollapsed(old=>{const next=new Set(old);let p=node.parent_id;const seen=new Set<string>();while(p&&!seen.has(p)){seen.add(p);next.delete(p);p=nodeMap.get(p)?.parent_id||null;}return next;});setTimeout(()=>{const position=positions.current.get(id);if(position)viewport.current?.scrollTo({left:position.x*zoom-30,top:position.y*zoom-30,behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'instant':'smooth'});},0);};
 useEffect(()=>{if(follow&&snapshot?.current_node_id)locate(snapshot.current_node_id);},[snapshot?.current_node_id,follow]);
 useEffect(()=>{if(selected)detailFocus.current?.focus({preventScroll:window.innerWidth>900});},[selected]);
 useEffect(()=>{setHistoryOpen(false);setDetail(null);setDetailError('');},[selected]);
 useEffect(()=>{if(!selected||!historyOpen)return;let live=true;const controller=new AbortController();setDetail(null);setDetailError('');
  fetch('/api/v2/conversations/'+encodeURIComponent(cid)+'/innovation-loop/graph/nodes/'+encodeURIComponent(selected),{signal:controller.signal,cache:'no-store'}).then(async r=>{if(!r.ok)throw new Error('节点详情读取失败，请重新选择节点。');return r.json();}).then(value=>{if(live&&value.node.id===selected)setDetail(value);}).catch(e=>{if(live&&e.name!=='AbortError')setDetailError(e.message);});
  return()=>{live=false;controller.abort();};
 },[cid,selected,chosen?.revision,historyOpen]);
 function toggle(id:string){setCollapsed(old=>{const next=new Set(old);next.has(id)?next.delete(id):next.add(id);return next;});}
 function fit(){if(viewport.current){setZoom(Math.max(.25,Math.min(1,viewport.current.clientWidth/width)));viewport.current.scrollTo({left:0,top:0});}}
 function choose(id:string){selectionFocus.current=document.activeElement as HTMLElement;setSelected(id);}
 const visibleIds=new Set(visible.map(n=>n.id));
 return createPortal(<dialog ref={dialog} className="research-graph-dialog" aria-labelledby={titleId} onCancel={e=>{e.preventDefault();onClose();}} onKeyDown={e=>{if(e.key==='Escape'){e.preventDefault();e.stopPropagation();onClose();}}}>
  <header><div><h2 id={titleId}>研究图谱</h2><p>问题、实验、证据与下一步决策</p></div><button type="button" onClick={onClose} aria-label="关闭研究图谱">关闭</button></header>
  {error&&<p role="alert" className="status-text status-danger">{error}<button type="button" onClick={()=>void refreshResearchGraph(cid)}>重试</button></p>}
  {!snapshot&&<p role="status">正在读取研究图谱…</p>}
  {snapshot&&refreshing&&<p role="status">已显示上次读取的图谱，正在核对最新状态…</p>}
  {snapshot&&<>
   {snapshot.loop_state==='finishing'&&snapshot.loop_reason==='time_exhausted'&&<p role="status">预算已到，当前实验继续完成；不再启动新运行或模型复盘。</p>}
   {snapshot.loop_state==='time_exhausted'&&<p>研究预算已耗尽，已有实验和未完成复盘保留。</p>}
   <div className="research-graph-tools">
    <label className="research-search">搜索节点<input type="search" value={query} onChange={e=>setQuery(e.target.value)} placeholder="问题、结果或节点名称"/></label>
    <ComposerSelect variant="form" label="节点类型" value={type} options={[{value:'',label:'全部类型'},...Object.entries(kinds).map(([value,label])=>({value,label}))]} onChange={setType}/>
    <ComposerSelect variant="form" label="执行状态" value={state} options={[{value:'',label:'全部执行状态'},...Object.entries(states).map(([value,label])=>({value,label}))]} onChange={setState}/>
    <ComposerSelect variant="form" label="科研判断" value={assessment} options={[{value:'',label:'全部科研判断'},...Object.entries(assessments).map(([value,label])=>({value,label}))]} onChange={setAssessment}/>
   </div>
   <div className="research-graph-actions"><button type="button" onClick={()=>setList(v=>!v)}>{list?'切换画布':'切换列表'}</button><button type="button" disabled={!snapshot.current_node_id} onClick={()=>locate(snapshot.current_node_id)}>当前实验</button><button type="button" onClick={()=>locate(snapshot.best_node_id)}>最好可比结果</button><button type="button" disabled={!selected} onClick={()=>locate(selected)}>定位选中节点</button>
    <label><input type="checkbox" checked={semantic} onChange={e=>setSemantic(e.target.checked)}/>证据关系</label><label><input type="checkbox" checked={follow} onChange={e=>setFollow(e.target.checked)}/>跟随当前分支</label>
    {newlyAdded.length>0&&<button type="button" onClick={()=>{setAcknowledged(new Set(nodes.map(n=>n.id)));locate(newlyAdded.at(-1)?.id);}}>新增 {newlyAdded.length} 个节点</button>}
    {!list&&<><button type="button" aria-label="缩小图谱" onClick={()=>setZoom(v=>Math.max(.25,v-.15))}>−</button><span>{Math.round(zoom*100)}%</span><button type="button" aria-label="放大图谱" onClick={()=>setZoom(v=>Math.min(2,v+.15))}>＋</button><button type="button" onClick={fit}>适应视口</button></>}
   </div>
   <div className={'research-graph-body'+(shown?' has-detail':'')}>
    {list?<div className="research-graph-list"><ol aria-label="研究图谱节点列表">{visible.slice(0,limit).map(n=><li key={n.id} data-node-id={n.id}>
      <button type="button" className="research-node-select" aria-pressed={selected===n.id} onClick={()=>choose(n.id)}><span>{kinds[n.type]} · {n.title}</span></button>
      <NodeFacts node={n}/><p>{n.public_summary}</p>{!n.parent_known&&<p>历史父方向未记录</p>}{n.parent_id&&<p>上级：{nodeMap.get(n.parent_id)?.title||'来源未记录'}</p>}
      {!!children.get(n.id)?.length&&<button type="button" aria-expanded={!collapsed.has(n.id)} onClick={()=>toggle(n.id)}>{collapsed.has(n.id)?'展开分支':'折叠分支'}</button>}
     </li>)}</ol>{visible.length>limit&&<button type="button" onClick={()=>setLimit(v=>v+100)}>加载更多节点（还有 {visible.length-limit} 个）</button>}</div>:
     <div className="research-graph-viewport" ref={viewport} tabIndex={0} aria-label="研究图谱画布，可滚动；切换列表查看等价内容">
      <div style={{width:width*zoom,height:height*zoom}}><div className="research-graph-stage" style={{width,height,transform:`scale(${zoom})`}}>
       <svg width={width} height={height} aria-hidden="true">{snapshot.edges.filter(e=>visibleIds.has(e.source_id)&&visibleIds.has(e.target_id)&&(e.relation==='derives'||semantic)).map(e=>{const a=positions.current.get(e.source_id),b=positions.current.get(e.target_id);if(!a||!b)return null;return <g key={e.id} className={e.relation==='derives'?'research-trunk':'research-semantic'}><path d={`M ${a.x+300} ${a.y+95} C ${a.x+330} ${a.y+95},${b.x-30} ${b.y+95},${b.x} ${b.y+95}`}/>{e.relation!=='derives'&&<text x={(a.x+b.x+300)/2} y={(a.y+b.y)/2+85}>{e.relation}</text>}</g>;})}</svg>
       {visible.map(n=>{const p=positions.current.get(n.id)!;return <article key={n.id} data-node-id={n.id} className={'research-graph-node'+(selected===n.id?' is-selected':'')} style={{left:p.x,top:p.y}}>
        <div className="research-node-type">{kinds[n.type]}{n.disposition==='deferred'?' · 已暂缓':''}</div><button type="button" className="research-node-select" aria-label={'查看'+n.title} aria-pressed={selected===n.id} onClick={()=>choose(n.id)}>{n.title}</button>
        <p className="research-node-summary">{n.public_summary}</p><NodeFacts node={n}/>{!n.parent_known&&<p>历史父方向未记录</p>}
        {!!children.get(n.id)?.length&&<button type="button" aria-expanded={!collapsed.has(n.id)} onClick={()=>toggle(n.id)}>{collapsed.has(n.id)?'展开分支':'折叠分支'}</button>}
       </article>;})}
      </div></div>
     </div>}
    {!visible.length&&<p role="status">没有匹配的节点。</p>}
    {shown&&<aside ref={detailFocus} tabIndex={-1} className="research-graph-detail" aria-label="节点详情"><div className="research-detail-heading"><h3>{shown.title}</h3><button type="button" onClick={()=>{setSelected('');selectionFocus.current?.focus();}}>收起详情</button></div><NodeFacts node={shown}/><p>{shown.public_summary}</p>
     <dl>{Object.entries(shown.content).filter(([k])=>k!=='kind'&&k!=='parent_ref').map(([k,v])=><div key={k}><dt>{contentNames[k]||k}</dt><dd>{k==='expected_seconds'?seconds(v):describe(v)}</dd></div>)}</dl>
     {shown.limitations.length>0&&<><h4>限制与未排除的解释</h4><ul>{shown.limitations.map((v,i)=><li key={i}>{v}</li>)}</ul></>}
     <h4>来源与版本</h4><p>{shown.origin==='agent'?'研究 Agent 记录':'宿主事实投影'} · 节点版本 {shown.revision} · {shown.assessment_by?'科研评价来自研究 Agent':'未新增科研评价'}</p>
     <ul>{shown.source_refs.map((r,i)=><li key={i}>{r.kind}：{r.kind==='node'?<button type="button" onClick={()=>locate(r.id)}>{nodeMap.get(r.id)?.title||r.id}</button>:r.kind==='artifact'?<a href={'/api/v1/research-projects/'+encodeURIComponent(shown.project_id)+'/artifacts/'+encodeURIComponent(r.id)+'/content'} target="_blank" rel="noreferrer">{r.id}</a>:<span>{r.id}</span>}{r.revision!=null?` · v${r.revision}`:''}{r.sha256&&<span className="research-source-sha"> SHA256 {r.sha256}</span>}</li>)}</ul>
     {semantic&&<><h4>证据关联</h4><ul>{snapshot.edges.filter(e=>e.relation!=='derives'&&(e.source_id===shown.id||e.target_id===shown.id)).map(e=><li key={e.id}>{e.relation}：{e.public_summary}（v{e.source_revision} → v{e.target_revision}）</li>)}</ul></>}
     {shown.type==='experiment'&&<details><summary>实验计划、运行与尝试</summary><pre>{JSON.stringify(shown.facts,null,2)}</pre></details>}
     <details key={selected} onToggle={e=>{if(e.currentTarget.open)setHistoryOpen(true);}}><summary>修订历史{detail?`（${detail.versions.length}）`:""}</summary>{historyOpen&&!detail&&!detailError&&<p role="status">正在读取修订历史…</p>}{detailError&&<p role="alert">{detailError}</p>}{detail&&<>{detail.versions.map(v=><div key={v.revision}><strong>v{v.revision}</strong><p>{v.public_summary}</p><p>{v.limitations.join('；')}</p></div>)}{detail.has_more&&<button type="button" onClick={()=>{const id=selected;fetch('/api/v2/conversations/'+encodeURIComponent(cid)+'/innovation-loop/graph/nodes/'+encodeURIComponent(id)+'?before='+detail.next_before,{cache:'no-store'}).then(async r=>{if(!r.ok)throw new Error('旧版本读取失败');return r.json();}).then(value=>setDetail(old=>old?.node.id===id?{...old,versions:[...old.versions,...value.versions],has_more:value.has_more,next_before:value.next_before}:old)).catch(e=>setDetailError(e.message));}}>查看更早版本</button>}</>}</details>
    </aside>}
   </div>
   <footer>{nodes.length} 个节点 · 图谱修订 {snapshot.graph_revision} · 查看、筛选和布局不启动研究</footer>
  </>}
 </dialog>,document.body);
}
