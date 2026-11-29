import type {GraphSnapshot as RawSnapshot,GraphNode as RawNode,GraphEdge as RawEdge,GraphChanges as RawChanges} from './generated';
export type GraphNode=Required<RawNode>;
export type GraphSnapshot=Required<Omit<RawSnapshot,'nodes'|'edges'>>&{nodes:GraphNode[];edges:Required<RawEdge>[]};
export type GraphChanges=Required<RawChanges>;

export type GraphReadState={snapshot:GraphSnapshot|null;error:string};
type Listener=(state:GraphReadState)=>void;
const feeds=new Map<string,ReturnType<typeof createFeed>>();
const base=(cid:string)=>'/api/v2/conversations/'+encodeURIComponent(cid)+'/innovation-loop/graph';
async function read<T>(url:string,signal:AbortSignal):Promise<T>{const r=await fetch(url,{signal,cache:'no-store'});if(!r.ok)throw new Error('研究图谱读取失败，请重试。');return r.json();}

export function applyGraphChanges(snapshot:GraphSnapshot,batch:GraphChanges):GraphSnapshot|null{
 if(batch.reset_required||batch.loop_id!==snapshot.loop_id||batch.after!==snapshot.graph_revision)return null;
 const nodes=new Map(snapshot.nodes.map(n=>[n.id,n])),edges=new Map(snapshot.edges.map(e=>[e.id,e]));let revision=snapshot.graph_revision;
 for(const event of batch.changes){if(typeof event.revision!=='number'||event.revision!==revision+1)return null;revision=event.revision;
  const value=event.value as GraphSnapshot['nodes'][number]&GraphSnapshot['edges'][number];
  if(event.kind==='node'){if((nodes.get(value.id)?.revision||0)>value.revision)return null;nodes.set(value.id,value);}
  else if(event.kind==='edge'){if((edges.get(value.id)?.revision||0)>value.revision)return null;edges.set(value.id,value);}
  else return null;
 }
 if(!batch.has_more&&revision!==batch.graph_revision)return null;
 return {...snapshot,...batch.meta,loop_id:snapshot.loop_id,project_id:snapshot.project_id,graph_revision:revision,nodes:[...nodes.values()],edges:[...edges.values()]} as GraphSnapshot;
}

function createFeed(cid:string){
 const listeners=new Set<Listener>();let state:GraphReadState={snapshot:null,error:''},source:EventSource|undefined,timer:ReturnType<typeof setTimeout>|undefined,pending:Promise<void>|undefined,disposed=false;
 const controller=new AbortController();
 function publish(){for(const callback of listeners)callback(state);}
 async function refresh(){
  if(disposed)return;if(pending)return pending;
  pending=(async()=>{try{
   if(!state.snapshot)state={snapshot:await read<GraphSnapshot>(base(cid),controller.signal),error:''};
   else{
    let snapshot=state.snapshot;
    for(let page=0;page<20;page++){
     const batch=await read<GraphChanges>(base(cid)+'/changes?after='+snapshot.graph_revision,controller.signal);
     const next=applyGraphChanges(snapshot,batch);
     if(!next){snapshot=await read<GraphSnapshot>(base(cid),controller.signal);break;}
     snapshot=next;if(!batch.has_more)break;
    }
    state={snapshot,error:''};
   }
   if(!disposed)publish();
  }catch(error){if(!disposed&&(error as Error).name!=='AbortError'){state={...state,error:(error as Error).message};publish();}}
  finally{pending=undefined;}})();return pending;
 }
 function schedule(delay=5000){clearTimeout(timer);timer=setTimeout(async()=>{
  if(document.visibilityState==='visible')await refresh();
  const active=state.snapshot?.nodes.some(n=>['queued','running','waiting_resource'].includes(n.execution_state));
  if(!disposed)schedule(active||state.error||source?.readyState!==EventSource.OPEN?5000:20000);
 },delay);}
 source=new EventSource('/api/v1/conversations/'+encodeURIComponent(cid)+'/events?live=true');
 source.onmessage=()=>schedule(300);source.onopen=()=>{void refresh();};source.onerror=()=>schedule(1000);
 const visible=()=>{if(document.visibilityState==='visible')void refresh();};document.addEventListener('visibilitychange',visible);
 void refresh();schedule();
 return {subscribe(callback:Listener){listeners.add(callback);callback(state);return()=>{listeners.delete(callback);if(!listeners.size){disposed=true;controller.abort();source?.close();clearTimeout(timer);document.removeEventListener('visibilitychange',visible);feeds.delete(cid);}};},refresh};
}

export function subscribeResearchGraph(cid:string,callback:Listener){let feed=feeds.get(cid);if(!feed){feed=createFeed(cid);feeds.set(cid,feed);}return feed.subscribe(callback);}
export function refreshResearchGraph(cid:string){return feeds.get(cid)?.refresh();}
