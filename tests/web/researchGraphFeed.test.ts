import assert from 'node:assert/strict';
import test from 'node:test';
import {applyGraphChanges,subscribeResearchGraph,type GraphReadState,type GraphSnapshot,type GraphChanges} from '../../apps/web/src/researchGraphFeed';
import {readSnapshots} from '../../apps/web/src/readCache';
const snapshot=()=>({loop_id:'loop_a',project_id:'prj_a',graph_revision:3,nodes:[{id:'n',revision:1,title:'Original'}],edges:[]} as unknown as GraphSnapshot);
const batch=(extra:Partial<GraphChanges>={})=>({loop_id:'loop_a',after:3,graph_revision:4,reset_required:false,has_more:false,meta:{loop_state:'finishing'},changes:[{revision:4,kind:'node',value:{id:'n',revision:2,title:'Updated'}}],...extra}) as GraphChanges;
test('contiguous changes update one node without duplicating or changing project identity',()=>{
 const previous=snapshot(),next=applyGraphChanges(previous,batch({meta:{project_id:'wrong',loop_id:'wrong',loop_state:'finishing'}}))!;
 assert.equal(previous.nodes[0].title,'Original');assert.equal(next.nodes.length,1);assert.equal(next.nodes[0].revision,2);assert.equal(next.loop_state,'finishing');assert.equal(next.project_id,'prj_a');assert.equal(next.loop_id,'loop_a');
});
test('wrong loop, missing cursor and stale node revisions force a new snapshot',()=>{
 for(const changes of [batch({loop_id:'loop_b'}),batch({after:2}),batch({reset_required:true}),batch({changes:[{revision:5,kind:'node',value:{id:'n',revision:2}}]}),batch({graph_revision:5})])assert.equal(applyGraphChanges(snapshot(),changes),null);
 const current=snapshot();current.nodes[0].revision=8;assert.equal(applyGraphChanges(current,batch()),null);
});
test('paged cursor stops at the last applied event and metadata-only updates keep graph revision',()=>{
 assert.equal(applyGraphChanges(snapshot(),batch({has_more:true,graph_revision:20}))!.graph_revision,4);
 assert.equal(applyGraphChanges(snapshot(),batch({changes:[],graph_revision:3}))!.graph_revision,3);
});


test('reopening reuses bounded memory, revalidates by cursor and removes revoked snapshots',async()=>{
 const saved={fetch:globalThis.fetch,document:globalThis.document,EventSource:globalThis.EventSource};
 const listeners=new Map();const requests:string[]=[];let response:((value:Response)=>void)|undefined;
 class Source{static OPEN=1;readyState=1;onopen:any;onmessage:any;onerror:any;close(){}}
 globalThis.EventSource=Source as any;
 globalThis.document={visibilityState:'visible',addEventListener:(key:string,f:any)=>listeners.set(key,f),removeEventListener:(key:string)=>listeners.delete(key)} as any;
 const first={...snapshot(),nodes:[{...snapshot().nodes[0],execution_state:'completed'}],loop_state:'time_exhausted'} as GraphSnapshot;
 globalThis.fetch=(async(url:any)=>{requests.push(String(url));if(requests.length===1)return new Response(JSON.stringify(first));return await new Promise<Response>(resolve=>{response=resolve;});}) as any;
 const tick=()=>new Promise<void>(resolve=>setImmediate(resolve));let stop=()=>{};
 try{
  readSnapshots.clear();let latest:GraphReadState|undefined;
  stop=subscribeResearchGraph('memory-fixture',value=>{latest=value;});await tick();
  assert.equal(latest!.snapshot!.graph_revision,3);stop();
  stop=subscribeResearchGraph('memory-fixture',value=>{latest=value;});
  assert.equal(latest!.snapshot!.graph_revision,3);assert.equal(latest!.refreshing,true);
  assert.equal(requests.length,2);assert.ok(requests[1].endsWith('/changes?after=3'));
  response!(new Response(JSON.stringify(batch({changes:[],graph_revision:3}))));await tick();
  assert.equal(latest!.refreshing,false);stop();
  stop=subscribeResearchGraph('memory-fixture',value=>{latest=value;});
  response!(new Response('{}',{status:404}));await tick();
  assert.equal(latest!.snapshot,null);assert.equal(readSnapshots.get('research-graph:memory-fixture'),undefined);
 }finally{stop();readSnapshots.clear();Object.assign(globalThis,saved);}
});

test('late responses cannot restore an invalidated graph cache',async()=>{
 const saved={fetch:globalThis.fetch,document:globalThis.document,EventSource:globalThis.EventSource};
 class Source{static OPEN=1;readyState=1;onopen:any;onmessage:any;onerror:any;close(){}}
 globalThis.EventSource=Source as any;globalThis.document={visibilityState:'hidden',addEventListener(){},removeEventListener(){}} as any;
 let response:((value:Response)=>void)|undefined;let calls=0;
 globalThis.fetch=(async()=>{calls++;return await new Promise<Response>(resolve=>{response=resolve;});}) as any;
 let stop=()=>{};
 try{
  readSnapshots.clear();stop=subscribeResearchGraph('late-fixture',()=>{});readSnapshots.clear();
  response!(new Response(JSON.stringify(snapshot())));await new Promise<void>(resolve=>setImmediate(resolve));
  assert.equal(readSnapshots.get('research-graph:late-fixture'),undefined);
  assert.equal(calls,2); // Revalidate immediately; a periodic timer must not defer this retry.
 }finally{stop();readSnapshots.clear();Object.assign(globalThis,saved);}
});
