import {readSnapshots} from './readCache';
import type {GraphSnapshot as RawSnapshot,GraphNode as RawNode,GraphEdge as RawEdge,GraphChanges as RawChanges} from './generated';
export type GraphNode=Required<RawNode>;
export type GraphSnapshot=Required<Omit<RawSnapshot,'nodes'|'edges'>>&{nodes:GraphNode[];edges:Required<RawEdge>[]};
export type GraphChanges=Required<RawChanges>;

export type GraphReadState={snapshot:GraphSnapshot|null;error:string;refreshing:boolean;updatedAt:number};
type CachedGraph={snapshot:GraphSnapshot;updatedAt:number};
class GraphReadError extends Error{constructor(public status:number){super('研究图谱读取失败，请重试。');}}
type Listener=(state:GraphReadState)=>void;
const feeds=new Map<string,ReturnType<typeof createFeed>>();
const base=(cid:string)=>'/api/v2/conversations/'+encodeURIComponent(cid)+'/innovation-loop/graph';
async function read<T>(url:string,signal:AbortSignal):Promise<T>{const r=await fetch(url,{signal,cache:'no-store'});if(!r.ok)throw new GraphReadError(r.status);return r.json();}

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

function createFeed(cid:string,loopId?:string){
 const key=cid+(loopId?':'+loopId:'');
 const url=(path='',params='')=>base(cid)+path+(loopId||params?'?'+(loopId?'loop_id='+encodeURIComponent(loopId)+(params?'&':''):'')+params:'');
 const cacheKey='research-graph:'+key;let cacheEpoch=readSnapshots.epoch;const cached=readSnapshots.get<CachedGraph>(cacheKey);
 const listeners=new Set<Listener>();let state:GraphReadState={snapshot:cached?.snapshot||null,error:'',refreshing:true,updatedAt:cached?.updatedAt||0},source:EventSource|undefined,timer:ReturnType<typeof setTimeout>|undefined,pending:Promise<void>|undefined,disposed=false;
 const controller=new AbortController();let lastRunningSignal=0;
 function publish(){for(const callback of listeners)callback(state);}
 async function refresh(){
  if(disposed)return;if(pending)return pending;
  if(cacheEpoch!==readSnapshots.epoch){cacheEpoch=readSnapshots.epoch;state={snapshot:null,error:'',refreshing:true,updatedAt:0};}
  const epoch=cacheEpoch;let invalidated=false;state={...state,refreshing:true};publish();
  pending=(async()=>{try{
   let snapshot=state.snapshot;
   if(!snapshot)snapshot=await read<GraphSnapshot>(url(),controller.signal);
   else{
    for(let page=0;page<20;page++){
     const batch=await read<GraphChanges>(url('/changes','after='+snapshot.graph_revision),controller.signal);
     const next=applyGraphChanges(snapshot,batch);
     if(!next){snapshot=await read<GraphSnapshot>(url(),controller.signal);break;}
     snapshot=next;if(!batch.has_more)break;
    }
   }
   if(disposed)return;
   if(epoch!==readSnapshots.epoch){invalidated=true;return;}
   state={snapshot,error:'',refreshing:false,updatedAt:Date.now()};
   readSnapshots.set(cacheKey,{snapshot,updatedAt:state.updatedAt},epoch);publish();
  }catch(error){if(!disposed&&(error as Error).name!=='AbortError'){
   if(error instanceof GraphReadError&&[403,404,410].includes(error.status)){readSnapshots.clear();cacheEpoch=readSnapshots.epoch;state={snapshot:null,error:'',refreshing:false,updatedAt:0};}
   state={...state,refreshing:false,error:(error as Error).message};publish();}}
  finally{pending=undefined;if(invalidated&&!disposed)queueMicrotask(()=>void refresh());}})();return pending;
 }
 function schedule(delay=5000){clearTimeout(timer);timer=setTimeout(async()=>{
  if(document.visibilityState==='visible')await refresh();
  const active=state.snapshot?.loop_state==='active'||state.snapshot?.nodes.some(n=>['queued','running','waiting_resource'].includes(n.execution_state));
  if(!disposed)schedule(active||state.error||source?.readyState!==EventSource.OPEN?5000:20000);
 },delay);}
 source=new EventSource('/api/v1/conversations/'+encodeURIComponent(cid)+'/events?live=true');
 source.onmessage=event=>{try{const payload=JSON.parse(event.data).payload;
  if(payload&&payload.kind==='turn_status'&&['running','queued'].includes(payload.turn_status)){
   if(Date.now()-lastRunningSignal<5000)return;lastRunningSignal=Date.now();
  }
 }catch{}schedule(300);};source.onopen=()=>{void refresh();};source.onerror=()=>schedule(1000);
 const visible=()=>{if(document.visibilityState==='visible')void refresh();};document.addEventListener('visibilitychange',visible);
 void refresh();schedule();
 return {subscribe(callback:Listener){listeners.add(callback);callback(state);return()=>{listeners.delete(callback);if(!listeners.size){disposed=true;controller.abort();source?.close();clearTimeout(timer);document.removeEventListener('visibilitychange',visible);feeds.delete(key);}};},refresh};
}

export function subscribeResearchGraph(cid:string,callback:Listener,loopId?:string){const key=cid+(loopId?':'+loopId:'');let feed=feeds.get(key);if(!feed){feed=createFeed(cid,loopId);feeds.set(key,feed);}return feed.subscribe(callback);}
export function refreshResearchGraph(cid:string,loopId?:string){return feeds.get(cid+(loopId?':'+loopId:''))?.refresh();}
