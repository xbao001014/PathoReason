import type {GraphNode,GraphSnapshot} from './researchGraphFeed';
import {historicalGraphEdge} from './researchGraphLayout';

// A reading lens over recorded, version-bound derivations. Evidence links and
// old revisions cannot silently become current ancestry or scientific support.
export function graphFocus(nodes:Map<string,GraphNode>,edges:GraphSnapshot['edges'],selected:string){
 const upstream=new Set<string>(),downstream=new Set<string>(),edgeIds=new Set<string>(),related=new Set<string>();
 if(!nodes.has(selected))return {upstream,downstream,edgeIds,related};
 const incoming=new Map<string,GraphSnapshot['edges']>(),outgoing=new Map<string,GraphSnapshot['edges']>();
 for(const edge of edges){if(edge.relation!=='derives'||historicalGraphEdge(edge,nodes))continue;
  incoming.set(edge.target_id,[...(incoming.get(edge.target_id)||[]),edge]);
  outgoing.set(edge.source_id,[...(outgoing.get(edge.source_id)||[]),edge]);
 }
 function walk(adjacency:typeof incoming,result:Set<string>,direction:'source_id'|'target_id'){
  const seen=new Set([selected]),pending=[selected];
  while(pending.length){for(const edge of adjacency.get(pending.pop()!)||[]){edgeIds.add(edge.id);const id=edge[direction];if(seen.has(id))continue;seen.add(id);result.add(id);pending.push(id);}}
 }
 walk(incoming,upstream,'source_id');walk(outgoing,downstream,'target_id');
 related.add(selected);for(const id of upstream)related.add(id);for(const id of downstream)related.add(id);
 return {upstream,downstream,edgeIds,related};
}
