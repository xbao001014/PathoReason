import type {GraphNode,GraphSnapshot} from './researchGraphFeed';
export const NODE_WIDTH=272,NODE_HEIGHT=160,COLUMN_GAP=48,ROW_GAP=72;
export type GraphPosition={x:number;y:number};
// Existing coordinates survive telemetry and appended nodes. Missing parents
// remain separate roots; layout never invents an evidential relationship.
export function graphLayout(nodes:GraphNode[],previous=new Map<string,GraphPosition>()){
 const positions=new Map(previous),byId=new Map(nodes.map(n=>[n.id,n])),depths=new Map<string,number>();
 function depth(id:string){if(depths.has(id))return depths.get(id)!;const chain:string[]=[],seen=new Set<string>();let current:string|null=id;
  while(current&&byId.has(current)&&!depths.has(current)&&!seen.has(current)){chain.push(current);seen.add(current);current=byId.get(current)!.parent_id;}
  let d=current&&depths.has(current)?depths.get(current)!+1:0;
  for(const value of chain.reverse())depths.set(value,d++);return depths.get(id)!;
 }
 const occupied=new Map<number,Set<number>>();
 for(const [id,p] of positions){if(!byId.has(id))continue;const row=Math.round((p.y-32)/(NODE_HEIGHT+ROW_GAP));if(!occupied.has(row))occupied.set(row,new Set());occupied.get(row)!.add(Math.round((p.x-32)/(NODE_WIDTH+COLUMN_GAP)));}
 let root=0;
 for(const n of [...nodes].sort((a,b)=>depth(a.id)-depth(b.id))){if(positions.has(n.id))continue;const row=depth(n.id),parent=n.parent_id?positions.get(n.parent_id):undefined;
  let column=parent?Math.round((parent.x-32)/(NODE_WIDTH+COLUMN_GAP)):root++;
  if(!occupied.has(row))occupied.set(row,new Set());while(occupied.get(row)!.has(column))column++;
  occupied.get(row)!.add(column);positions.set(n.id,{x:32+column*(NODE_WIDTH+COLUMN_GAP),y:32+row*(NODE_HEIGHT+ROW_GAP)});
 }
 return positions;
}

// Edges bind exact node versions. A retained old edge is history, not a
// current parent merely because its endpoint IDs still exist on the canvas.
export function historicalGraphEdge(edge:GraphSnapshot['edges'][number],nodes:Map<string,GraphNode>){
 const source=nodes.get(edge.source_id),target=nodes.get(edge.target_id);
 return !source||!target||source.revision!==edge.source_revision||target.revision!==edge.target_revision||(edge.relation==='derives'&&target.parent_id!==source.id);
}
