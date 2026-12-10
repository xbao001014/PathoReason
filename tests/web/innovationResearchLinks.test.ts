import assert from 'node:assert/strict';
import test from 'node:test';
import {branchContext,experimentReferences,proposalExperimentIds,proposalGroups,proposalLinks,reportsForNode,type InnovationProposal,type ResearchFamily} from '../../apps/web/src/innovationResearchLinks';
import type {GraphNode,GraphSnapshot} from '../../apps/web/src/researchGraphFeed';

const report=(extra:Partial<InnovationProposal>={})=>({proposal_id:'idea',task_id:'task',artifact_id:'report',revision:'v1',title:'Same title',hypothesis:'Hypothesis',gap:'',mechanism:'',baseline:'',selection_reason:'',decision:'proposed',falsification:'',implementation:'',source_refs:[],evidence_artifact_ids:[],parent_proposal_ids:[],conditions:[],...extra});
const node=(id:string,type:GraphNode['type']='plan',parent_id:string|null=null,extra:Partial<GraphNode>={})=>({id,type,parent_id,revision:1,project_id:'project',loop_id:'loop',title:'Same title',source_refs:[],facts:{},content:{},...extra}) as GraphNode;
const edge=(source_id:string,target_id:string,extra={})=>({id:source_id+'-'+target_id,source_id,target_id,source_revision:1,target_revision:1,relation:'derives',...extra}) as GraphSnapshot['edges'][number];
const graph=(nodes:GraphNode[],edges:GraphSnapshot['edges']=[])=>({project_id:'project',loop_id:'loop',baseline_node_id:'base',nodes,edges}) as GraphSnapshot;
const family=(id:string,extra:Partial<ResearchFamily>={})=>({id,title:id,stage_id:'analysis',versions:[{label:'v1',summary:'',order:1,artifacts:[{id,title:id,sha256:'good',media_type:'application/json'}]}],...extra});

test('proposal revisions stay within their task and use recorded artifact order',()=>{
 const families=[family('new',{versions:[{label:'v2',summary:'',order:20,artifacts:[{id:'new',title:'new',sha256:'good',media_type:'application/json'}]}]}),family('old')];
 const groups=proposalGroups([report({artifact_id:'new',revision:'v2'}),report({artifact_id:'old'}),report({task_id:'another',artifact_id:'other'}),report({artifact_id:'old'})],families);
 assert.equal(groups.length,2);assert.equal(groups[0].rows.length,2);assert.equal(groups[0].latest.artifact_id,'new');assert.notEqual(groups[0].key,groups[1].key);
});

test('matching titles and shared baseline evidence do not establish candidate identity',()=>{
 const group=proposalGroups([report({evidence_artifact_ids:['shared'],baseline:'exp_base',source_refs:['exp_base']})],[])[0];
 const snapshot=graph([node('base','baseline',null,{source_refs:[{kind:'experiment',id:'exp_base'}]}),node('same','plan',null,{source_refs:[{kind:'artifact',id:'shared'}]}),node('baseline-run','experiment',null,{facts:{experiment_id:'exp_base'}})]);
 assert.deepEqual(proposalLinks(group,snapshot,[]),[]);
});

test('an exact proposal artifact reference keeps its digest and all recorded node links',()=>{
 const group=proposalGroups([report()],[])[0];
 const snapshot=graph([node('a','plan',null,{source_refs:[{kind:'artifact',id:'report',sha256:'good'}]}),node('b','hypothesis',null,{source_refs:[{kind:'artifact',id:'report',sha256:'good'}]}),node('changed','plan',null,{source_refs:[{kind:'artifact',id:'report',sha256:'changed'}]})]);
 assert.deepEqual(proposalLinks(group,snapshot,[family('report')]).map(l=>l.nodeId),['a','b']);
});

test('explicit implementation experiment references link only their own execution records',()=>{
 const group=proposalGroups([report({baseline:'exp_base',implementation:'Prepared exp_run and exp_base. See exp_other.',source_refs:['https://example.org/paper']})],[])[0];
 const snapshot=graph([node('base','baseline',null,{source_refs:[{kind:'experiment',id:'exp_base'}]}),node('run','experiment',null,{facts:{experiment_id:'exp_run'}}),node('prefix','experiment',null,{facts:{experiment_id:'exp_run2'}}),node('foreign','experiment',null,{project_id:'other',facts:{experiment_id:'exp_other'}}),node('other-loop','experiment',null,{loop_id:'other',facts:{experiment_id:'exp_other'}})]);
 assert.deepEqual(proposalLinks(group,snapshot,[]),[{nodeId:'run',reportArtifactId:'report',reason:'experiment_reference'}]);
 assert.deepEqual([...experimentReferences('exp_run / exp_run2; exp_run')],['exp_run','exp_run2']);
});

test('branch experiments and conclusions follow current derivations without sibling or stale branches',()=>{
 const snapshot=graph([node('base','baseline'),node('plan','plan','base'),node('run','experiment','plan',{facts:{experiment_id:'exp_run'}}),node('review','review','run'),node('sibling','experiment','base',{facts:{experiment_id:'exp_other'}}),node('stale','review','run',{revision:2})],[edge('base','plan'),edge('plan','run'),edge('run','review'),edge('base','sibling'),edge('run','stale'),edge('sibling','review',{id:'evidence',relation:'supports'})]);
 const context=branchContext(snapshot,'plan',[]);assert.deepEqual(context.experiments.map(n=>n.id),['run']);assert.deepEqual(context.reviews.map(n=>n.id),['review']);
 assert.deepEqual(branchContext(snapshot,'review',[]).experiments.map(n=>n.id),['run']);
 assert.equal(branchContext(snapshot,'missing',[]).experiments.length,0);
});

test('analysis association requires an exact source artifact or explicit experiment reference',()=>{
 const snapshot=graph([node('plan'),node('run','experiment','plan',{facts:{experiment_id:'exp_run'}}),node('review','review','run',{source_refs:[{kind:'artifact',id:'direct',sha256:'good'},{kind:'artifact',id:'changed',sha256:'old'}]})],[edge('plan','run'),edge('run','review')]);
 const families=[family('direct'),family('changed'),family('reference',{versions:[{label:'v1',summary:'Analysis includes exp_run.',artifacts:[{id:'reference',title:'reference',sha256:'good',media_type:'text/markdown'}]}]}),family('prefix',{versions:[{label:'v1',summary:'exp_run2',artifacts:[]}]}),family('same title'),family('non-analysis',{stage_id:'innovation'})];
 assert.deepEqual(branchContext(snapshot,'plan',families).analyses.map(f=>f.id),['direct','reference']);
});

test('node-to-report navigation retains the report identity through its recorded branch',()=>{
 const groups=proposalGroups([report({implementation:'exp_run'}),report({proposal_id:'unlinked',artifact_id:'other'})],[]);
 const snapshot=graph([node('plan'),node('run','experiment','plan',{facts:{experiment_id:'exp_run'}}),node('review','review','run')],[edge('plan','run'),edge('run','review')]);
 assert.deepEqual(reportsForNode(groups,snapshot,'review',[]).map(g=>g.latest.proposal_id),['idea']);
 assert.deepEqual(reportsForNode(groups,snapshot,'absent',[]),[]);
});

test('a report can open its explicitly referenced draft experiments without claiming a tree relationship',()=>{
 const group=proposalGroups([report({baseline:'exp_base',implementation:'Prepared exp_draft and exp_pilot; reference exp_base.'})],[])[0];
 const snapshot=graph([node('base','baseline',null,{source_refs:[{kind:'experiment',id:'exp_base'}]})]);
 assert.deepEqual([...proposalExperimentIds(group,snapshot)],['exp_draft','exp_pilot']);assert.deepEqual(proposalLinks(group,snapshot,[]),[]);
});

test('an old analysis reference opens the exact preserved artifact rather than the newer family revision',()=>{
 const snapshot=graph([node('review','review',null,{source_refs:[{kind:'artifact',id:'old-json',sha256:'old-sha'}]})]);
 const f=family('analysis',{versions:[{label:'new',summary:'',artifacts:[{id:'new',title:'new',sha256:'new-sha',media_type:'text/markdown'}]},{label:'old',summary:'',artifacts:[{id:'old-md',title:'old-md',sha256:'md',media_type:'text/markdown'},{id:'old-json',title:'old-json',sha256:'old-sha',media_type:'application/json'}]}]});
 const matched=branchContext(snapshot,'review',[f]).analyses[0];assert.equal(matched.versions[0].label,'old');assert.equal(matched.versions[0].artifacts[0].id,'old-json');assert.equal(f.versions.length,2);
});

test('verified analysis text references retain their source digest and cannot follow a changed artifact',()=>{
 const snapshot=graph([node('plan'),node('run','experiment','plan',{facts:{experiment_id:'exp_run'}})],[edge('plan','run')]);
 const references=new Map([['analysis',{sha256:'good',experimentIds:new Set(['exp_run'])}],['changed',{sha256:'old',experimentIds:new Set(['exp_run'])}]]);
 assert.deepEqual(branchContext(snapshot,'plan',[family('analysis'),family('changed')],references).analyses.map(f=>f.id),['analysis']);
});

test('generation-time source annotations link only their exact report and node version',()=>{
 const group=proposalGroups([report()],[])[0];
 const link={id:'link',source_sha256:'good',relation:'informs',reason:'Recorded source',recorded_at:'now',actor:{kind:'agent'},sources:[{kind:'node',loop_id:'loop',id:'plan',revision:1}]};
 const f=family('report');f.versions[0].artifacts[0].research_links=[link];
 assert.equal(proposalLinks(group,graph([node('plan')]),[f])[0].reason,'registered_provenance');
 assert.deepEqual(proposalLinks(group,graph([node('plan','plan',null,{revision:2})]),[f]),[]);
 link.source_sha256='changed';assert.deepEqual(proposalLinks(group,graph([node('plan')]),[f]),[]);
});

test('analysis registration follows its recorded experiment plan and preserves independent reports',()=>{
 const snapshot=graph([node('plan'),node('run','experiment','plan',{facts:{experiment_id:'exp_run',plan_digest:'plan-sha'}})],[edge('plan','run')]);
 const f=family('analysis');f.versions[0].artifacts[0].research_links=[{id:'link',source_sha256:'good',relation:'analyses',reason:'Actual source',recorded_at:'now',actor:{kind:'stage_handoff'},sources:[{kind:'experiment',id:'exp_run',sha256:'plan-sha'}]}];
 assert.equal(branchContext(snapshot,'plan',[f]).analyses.length,1);
 f.versions[0].artifacts[0].research_links[0].sources[0].sha256='older-plan';assert.equal(branchContext(snapshot,'plan',[f]).analyses.length,0);
 f.versions[0].artifacts[0].research_links[0].relation='independent';assert.equal(branchContext(snapshot,'plan',[f]).analyses.length,0);
});

test('duplicate unclassified material does not erase recorded proposal revision order',()=>{
 const families=[family('new',{versions:[{label:'v2',summary:'',order:20,artifacts:[{id:'new',title:'new',sha256:'good',media_type:'application/json'}]}]}),family('old'),family('duplicate',{versions:[{label:'unclassified',summary:'',artifacts:[{id:'new',title:'new',sha256:'good',media_type:'application/json'}]}]})];
 const group=proposalGroups([report({artifact_id:'new',decision:'selected'}),report({artifact_id:'old'})],families)[0];
 assert.equal(group.latest.artifact_id,'new');assert.equal(group.latest.decision,'selected');assert.equal(group.rows.length,2);
});

test('regrouping an old candidate with a new file does not make it the latest proposal revision',()=>{
 const selected=family('selected',{versions:[{label:'2',summary:'',order:20,artifacts:[{id:'selected',title:'selected',sha256:'good',media_type:'application/json',registered_order:20}]}]});
 const regrouped=family('regrouped',{versions:[{label:'1',summary:'',order:300,artifacts:[{id:'old',title:'old',sha256:'good',media_type:'application/json',registered_order:1},{id:'unrelated',title:'unrelated',sha256:'other',media_type:'application/json',registered_order:300}]}]});
 const group=proposalGroups([report({artifact_id:'selected',decision:'selected'}),report({artifact_id:'old'})],[regrouped,selected])[0];
 assert.equal(group.latest.artifact_id,'selected');assert.equal(group.latest.decision,'selected');
});

test('analysis may cite the exact candidate pinned by this branch without joining shared evidence or sibling candidates',()=>{
 const snapshot=graph([node('plan','plan',null,{source_refs:[{kind:'artifact',id:'shared',sha256:'shared-sha'}],facts:{proposal_refs:[{artifact_id:'proposal',sha256:'proposal-sha'}]}}),node('sibling','plan',null,{facts:{proposal_refs:[{artifact_id:'other',sha256:'other-sha'}]}})]);
 const analysis=(id:string,source:string,sha256:string,relation='analyses',subject='good')=>{
  const f=family(id);f.versions[0].artifacts[0].research_links=[{id:'link-'+id,source_sha256:subject,relation,reason:'Recorded source',recorded_at:'now',actor:{kind:'agent'},sources:[{kind:'artifact',id:source,sha256}]}];return f;
 };
 const families=[analysis('matching','proposal','proposal-sha'),analysis('wrong-version','proposal','old-sha'),analysis('shared-only','shared','shared-sha'),analysis('sibling-only','other','other-sha'),analysis('independent','proposal','proposal-sha','independent'),analysis('changed-analysis','proposal','proposal-sha','analyses','old')];
 assert.deepEqual(branchContext(snapshot,'plan',families).analyses.map(f=>f.id),['matching']);
});
