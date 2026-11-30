import assert from 'node:assert/strict';
import test from 'node:test';
import {graphFocus} from '../../apps/web/src/researchGraphFocus';
import type {GraphNode,GraphSnapshot} from '../../apps/web/src/researchGraphFeed';
const node=(id:string,parent_id:string|null=null,revision=1)=>({id,parent_id,revision}) as GraphNode;
const edge=(source:string,target:string,extra={})=>({id:source+'-'+target,source_id:source,target_id:target,source_revision:1,target_revision:1,relation:'derives',...extra}) as GraphSnapshot['edges'][number];
test('focus follows the complete current branch without sweeping in sibling experiments',()=>{
 const nodes=new Map([node('base'),node('hyp','base'),node('plan','hyp'),node('exp','plan'),node('review','exp'),node('sibling','base'),node('isolated')].map(n=>[n.id,n]));
 const edges=[edge('base','hyp'),edge('hyp','plan'),edge('plan','exp'),edge('exp','review'),edge('base','sibling')];
 const focus=graphFocus(nodes,edges,'plan');
 assert.deepEqual([...focus.upstream],['hyp','base']);assert.deepEqual([...focus.downstream],['exp','review']);
 assert.deepEqual([...focus.edgeIds].sort(),['base-hyp','exp-review','hyp-plan','plan-exp']);
 assert.equal(focus.related.has('sibling'),false);assert.equal(focus.related.has('isolated'),false);assert.equal(focus.related.has('plan'),true);
});
test('a removed parent or outdated revision cannot enter current focus even when endpoints remain',()=>{
 const nodes=new Map([node('base'),node('hyp',null,2),node('plan','hyp'),node('exp','plan')].map(n=>[n.id,n]));
 const edges=[edge('base','hyp'),edge('base','hyp',{id:'rewritten',target_revision:2}),edge('hyp','plan'),edge('plan','exp'),edge('base','plan',{relation:'supports'}),edge('missing','hyp')];
 const focus=graphFocus(nodes,edges,'plan');assert.deepEqual([...focus.related],['plan','exp']);assert.deepEqual([...focus.edgeIds],['plan-exp']);
 edges.push(edge('hyp','plan',{id:'updated',source_revision:2}));
 assert.deepEqual([...graphFocus(nodes,edges,'plan').upstream],['hyp']);
});
test('evidence relations cannot create ancestry, and absent selections produce no route',()=>{
 const nodes=new Map([node('a'),node('b')].map(n=>[n.id,n]));
 const focus=graphFocus(nodes,[edge('a','b',{relation:'questions'})],'a');assert.deepEqual([...focus.related],['a']);assert.equal(focus.edgeIds.size,0);
 assert.equal(graphFocus(nodes,[],'deleted').related.size,0);
});
test('long paths and malformed cycles terminate without counting the focus as its own ancestor',()=>{
 const nodes=new Map([node('a','b'),node('b','a')].map(n=>[n.id,n]));const focus=graphFocus(nodes,[edge('a','b'),edge('b','a')],'a');
 assert.deepEqual([...focus.upstream],['b']);assert.deepEqual([...focus.downstream],['b']);
 const chain=Array.from({length:1005},(_,i)=>node('n'+i,i?'n'+(i-1):null));
 assert.equal(graphFocus(new Map(chain.map(n=>[n.id,n])),chain.slice(1).map((n,i)=>edge('n'+i,n.id)),'n1004').upstream.size,1004);
});
