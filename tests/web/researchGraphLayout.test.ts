import assert from 'node:assert/strict';
import test from 'node:test';
import {graphLayout,historicalGraphEdge,NODE_WIDTH,NODE_HEIGHT} from '../../apps/web/src/researchGraphLayout.ts';
import type {GraphNode} from '../../apps/web/src/researchGraphFeed';
const n=(id:string,parent_id:string|null=null)=>({id,parent_id}) as GraphNode;
test('out of order branches and orphan roots have readable non-overlapping positions',()=>{
 const nodes=[n('child','root'),n('deep','child'),n('sibling','root'),n('root'),n('orphan','missing')],layout=graphLayout(nodes);
 assert.ok(layout.get('child')!.y>layout.get('root')!.y);assert.ok(layout.get('deep')!.y>layout.get('child')!.y);
 for(const a of nodes)for(const b of nodes)if(a.id!==b.id){const p=layout.get(a.id)!,q=layout.get(b.id)!;assert.ok(Math.abs(p.x-q.x)>=NODE_WIDTH||Math.abs(p.y-q.y)>=NODE_HEIGHT);}
});
test('new siblings, long paths and malformed cycles preserve existing coordinates',()=>{
 const initial=graphLayout([n('a'),n('b','a')]);const next=graphLayout([n('a'),n('b','a'),n('c','a'),n('d','c')],initial);
 assert.deepEqual(next.get('a'),initial.get('a'));assert.deepEqual(next.get('b'),initial.get('b'));
 assert.equal(graphLayout([n('x','y'),n('y','x')]).size,2);
 const long=Array.from({length:1005},(_,i)=>n('n'+i,i?'n'+(i-1):null));assert.equal(graphLayout(long).size,1005);
});

test('old version links and removed parents remain history, never current trunk',()=>{
 const nodes=new Map([['parent',{...n('parent'),revision:1}],['child',{...n('child','parent'),revision:1}]]);
 const edge={source_id:'parent',target_id:'child',source_revision:1,target_revision:1,relation:'derives'} as any;
 assert.equal(historicalGraphEdge(edge,nodes),false);
 nodes.set('child',{...n('child'),revision:2});assert.equal(historicalGraphEdge(edge,nodes),true);
 assert.equal(historicalGraphEdge({...edge,target_revision:2},nodes),true);
 nodes.set('child',{...n('child','parent'),revision:2});assert.equal(historicalGraphEdge({...edge,target_revision:2},nodes),false);
});
