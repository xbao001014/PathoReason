import type {GraphNode,GraphSnapshot} from './researchGraphFeed';
import {graphFocus} from './researchGraphFocus';

export type InnovationProposal={proposal_id:string;task_id?:string;revision:string;title:string;hypothesis:string;gap:string;mechanism:string;baseline:string;selection_reason:string;decision:string;falsification:string;implementation:string;source_refs:string[];evidence_artifact_ids:string[];parent_proposal_ids:string[];conditions:Record<string,unknown>[];artifact_id:string};
export type RecordedResearchLink={id:string;source_sha256:string;relation:string;reason:string;recorded_at:string;actor:{kind:string;turn_id?:string};sources:{kind:string;id:string;loop_id?:string|null;revision?:number|null;sha256?:string|null}[]};
export type ResearchFamily={id:string;title:string;stage_id:string;versions:{label:string;summary:string;order?:number;artifacts:{id:string;title:string;sha256:string;media_type:string;path?:string;registered_order?:number;research_links?:RecordedResearchLink[]}[]}[]};
export type ProposalGroup={key:string;latest:InnovationProposal;rows:InnovationProposal[]};
export type InnovationFocus={loopId:string;nodeId:string;requestId:number};
export type ProposalLink={nodeId:string;reportArtifactId:string;reason:'proposal_artifact'|'experiment_reference'|'registered_provenance'};
export type AnalysisReferences=Map<string,{sha256:string;experimentIds:Set<string>}>;
export function recordedProposalLinks(group:ProposalGroup,families:ResearchFamily[]):RecordedResearchLink[]{
 const ids=new Set(group.rows.map(r=>r.artifact_id));
 return families.flatMap(f=>f.versions.flatMap(v=>v.artifacts.filter(a=>ids.has(a.id)).flatMap(a=>(a.research_links||[]).filter(l=>l.source_sha256===a.sha256))));
}

export function proposalGroups(reports:InnovationProposal[],families:ResearchFamily[]):ProposalGroup[]{
 const order=new Map<string,number>();
 for(const family of families)for(const version of family.versions)for(const artifact of version.artifacts){const rank=artifact.registered_order??version.order;if(rank!=null)order.set(artifact.id,Math.max(order.get(artifact.id)??-Infinity,rank));}
 const groups=new Map<string,InnovationProposal[]>();
 for(const report of reports){const key=JSON.stringify([report.task_id||'',report.proposal_id]);const rows=groups.get(key)||[];if(!rows.some(p=>p.artifact_id===report.artifact_id))rows.push(report);groups.set(key,rows);}
 return [...groups].map(([key,rows])=>{rows.sort((a,b)=>{const x=order.get(a.artifact_id),y=order.get(b.artifact_id);return x!=null&&y!=null?x-y:0;});return {key,rows,latest:rows[rows.length-1]};});
}

export function experimentReferences(text:string):Set<string>{return new Set(text.match(/\bexp_[A-Za-z0-9]+\b/g)||[]);}
export function proposalExperimentIds(group:ProposalGroup,snapshot:GraphSnapshot|null,families:ResearchFamily[]=[]):Set<string>{
 const baseline=snapshot?.nodes.find(n=>n.id===snapshot.baseline_node_id);
 const excluded=new Set([...(baseline?.source_refs.filter(r=>r.kind==='experiment').map(r=>r.id)||[]),...group.rows.flatMap(r=>[...experimentReferences(r.baseline)])]);
 return new Set([...group.rows.flatMap(r=>[...experimentReferences(r.implementation+'\n'+r.source_refs.join('\n'))]),...recordedProposalLinks(group,families).flatMap(l=>l.sources.filter(r=>r.kind==='experiment').map(r=>r.id))].filter(id=>!excluded.has(id)));
}
export function nodeExperimentId(node:GraphNode):string|undefined{
 if(node.type!=='experiment')return;
 const id=node.facts.experiment_id;return typeof id==='string'?id:node.source_refs.find(r=>r.kind==='experiment')?.id;
}

// These links describe recorded references, never a guessed identity or a new
// scientific relationship. Shared evidence and similar titles are not joins.
export function proposalLinks(group:ProposalGroup,snapshot:GraphSnapshot,families:ResearchFamily[]):ProposalLink[]{
 const digests=new Map(families.flatMap(f=>f.versions.flatMap(v=>v.artifacts.map(a=>[a.id,a.sha256] as const))));
 const baseline=snapshot.nodes.find(n=>n.id===snapshot.baseline_node_id);
 const baselineIds=new Set(baseline?.source_refs.filter(r=>r.kind==='experiment').map(r=>r.id)||[]);
 const links:ProposalLink[]=[];
 const recorded=recordedProposalLinks(group,families);
 for(const report of group.rows){
  const ids=experimentReferences(report.implementation+'\n'+report.source_refs.join('\n'));
  for(const id of experimentReferences(report.baseline))ids.delete(id);
  for(const id of baselineIds)ids.delete(id);
  for(const node of snapshot.nodes){
   if(node.project_id!==snapshot.project_id||node.loop_id!==snapshot.loop_id)continue;
   const ref=node.source_refs.find(r=>r.kind==='artifact'&&r.id===report.artifact_id);
   if(ref&&(!ref.sha256||ref.sha256===digests.get(report.artifact_id)))links.push({nodeId:node.id,reportArtifactId:report.artifact_id,reason:'proposal_artifact'});
   else if(ids.has(nodeExperimentId(node)||''))links.push({nodeId:node.id,reportArtifactId:report.artifact_id,reason:'experiment_reference'});
   else if(recorded.some(l=>l.source_sha256===digests.get(report.artifact_id)&&['describes','informs','adapted_from'].includes(l.relation)&&l.sources.some(r=>r.kind==='node'&&r.loop_id===snapshot.loop_id&&r.id===node.id&&r.revision===node.revision||r.kind==='experiment'&&r.id===nodeExperimentId(node)&&(!r.sha256||r.sha256===node.facts.plan_digest))))links.push({nodeId:node.id,reportArtifactId:report.artifact_id,reason:'registered_provenance'});
  }
 }
 return links;
}

export function branchContext(snapshot:GraphSnapshot,nodeId:string,families:ResearchFamily[],references:AnalysisReferences=new Map()){
 const nodes=snapshot.nodes.filter(n=>n.project_id===snapshot.project_id&&n.loop_id===snapshot.loop_id),map=new Map(nodes.map(n=>[n.id,n]));
 const focus=graphFocus(map,snapshot.edges,nodeId),branchIds=new Set([nodeId,...focus.downstream]);
 const branch=nodes.filter(n=>branchIds.has(n.id)),upstream=nodes.filter(n=>focus.upstream.has(n.id));
 let experiments=branch.filter(n=>n.type==='experiment');
 // A review belongs to its recorded upstream experiment, not a sibling run.
 if(!experiments.length){let current=map.get(nodeId);const seen=new Set<string>();while(current?.parent_id&&!seen.has(current.id)){seen.add(current.id);const parent=map.get(current.parent_id);if(!parent||!focus.upstream.has(parent.id))break;if(parent.type==='experiment'){experiments=[parent];break;}current=parent;}}
 const experimentIds=new Set(experiments.map(nodeExperimentId).filter((id):id is string=>Boolean(id)));
 const artifactRefs=new Map(branch.flatMap(n=>n.source_refs.filter(r=>r.kind==='artifact').map(r=>[r.id,r.sha256] as const)));
 const proposalRefs=new Map<string,string>();
 for(const node of branch)if(Array.isArray(node.facts.proposal_refs))for(const ref of node.facts.proposal_refs){
  if(ref&&typeof ref==='object'&&typeof ref.artifact_id==='string'&&typeof ref.sha256==='string')proposalRefs.set(ref.artifact_id,ref.sha256);
 }
 const analyses=families.filter(f=>f.stage_id==='analysis').flatMap(f=>{
  const versions=f.versions.flatMap(v=>{const artifacts=v.artifacts.filter(a=>artifactRefs.has(a.id)&&(!artifactRefs.get(a.id)||artifactRefs.get(a.id)===a.sha256));
   if(artifacts.length)return [{...v,artifacts}];
   const cited=v.artifacts.filter(a=>{const ref=references.get(a.id);return ref?.sha256===a.sha256&&[...ref.experimentIds].some(id=>experimentIds.has(id))||(a.research_links||[]).some(l=>l.source_sha256===a.sha256&&l.relation==='analyses'&&l.sources.some(r=>r.kind==='experiment'&&experiments.some(n=>nodeExperimentId(n)===r.id&&(!r.sha256||r.sha256===n.facts.plan_digest))||r.kind==='node'&&r.loop_id===snapshot.loop_id&&branch.some(n=>n.id===r.id&&n.revision===r.revision)||r.kind==='artifact'&&Boolean(r.sha256)&&proposalRefs.get(r.id)===r.sha256));});
   if(cited.length)return [{...v,artifacts:cited}];
   return [...experimentReferences(v.summary)].some(id=>experimentIds.has(id))?[v]:[];
  });
  return versions.length?[{...f,versions}]:[];
 });
 return {selected:map.get(nodeId),upstream,branch,experiments,reviews:branch.filter(n=>n.type==='review'),updates:branch.filter(n=>n.type==='knowledge'),decisions:branch.filter(n=>n.type==='decision'),analyses};
}

export function reportsForNode(groups:ProposalGroup[],snapshot:GraphSnapshot,nodeId:string,families:ResearchFamily[]):ProposalGroup[]{
 const nodes=new Map(snapshot.nodes.filter(n=>n.project_id===snapshot.project_id&&n.loop_id===snapshot.loop_id).map(n=>[n.id,n]));
 const focus=graphFocus(nodes,snapshot.edges,nodeId);
 return groups.filter(group=>proposalLinks(group,snapshot,families).some(link=>focus.related.has(link.nodeId)));
}
