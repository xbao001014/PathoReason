import asyncio,json
from pathlib import Path
import pytest
from test_p1_service import fixture
from test_innovation_loops import started,experiment,tool
from test_research_graph import ref,hypothesis
from pathoreason.research_graph_contracts import GraphMutation
from pathoreason.innovation_loop_contracts import LoopTool
from pathoreason.persistence import Conflict
from pathoreason.training_files import file_digest


def write(s,cid,tid,content,title='Synthetic public record',sources=None,parent=None,**fields):
    graph=s.loops.graph.snapshot(cid)
    mutation=GraphMutation(expected_graph_revision=graph.graph_revision,node=dict(title=title,public_summary=title,
        content=content,source_refs=sources or [ref(graph.nodes[0])],parent=parent,**fields))
    return s.loops.call(LoopTool(turn_id=tid,grant=s.guidance.grant(tid),operation='graph_update',
        idempotency_key='graph_'+str(graph.graph_revision),graph=mutation))['node']


def node_ref(node):return {'kind':'node','id':node['id'],'revision':node['revision']}


def select(s,cid,tid):
    graph=s.loops.graph.snapshot(cid);base=graph.nodes[0]
    h=write(s,cid,tid,hypothesis(base)['content'],parent=ref(base))
    plan=write(s,cid,tid,dict(kind='plan',baseline_relevance='Improve selected baseline',differences='Distinct discriminating intervention',
        parent_model={'experiment':{'kind':'experiment','id':s.loops.view(cid).baseline['experiment_id']},'unit_ids':['unit_base']},
        method_kind='mechanism_hypothesis',changed=['Aggregation'],fixed=['Patient split','Features'],controls=['Matched original model'],
        readouts=['Validation AUC','Mechanism measurement'],expected_seconds=10.,stop_conditions=['Invalid reader means indeterminate']),parent=node_ref(h))
    decision=write(s,cid,tid,dict(kind='decision',selected=node_ref(plan),action='explore',baseline_relevance='Directly addresses selected baseline',
        expected_information='Discriminate aggregation from seed effects',expected_seconds=10.,deferred=[]),sources=[node_ref(plan)])
    return plan,decision


def complete(s,pid,raw,score=.60):
    with s.training.account.db() as db:
        raw.update(status='completed',run_id='train_'+raw['id'])
        s.training.account.save(db,raw)
        output=s.data/'graph-test-receipts'/raw['id'];output.mkdir(parents=True)
        path=output/'metrics.json';path.write_text(json.dumps({'best_val_macro_auc':score}))
        unit=raw['plan']['units'][0]
        attempt=dict(id='attempt_'+raw['id'],experiment_id=raw['id'],unit_id=unit['id'],run_id=raw['run_id'],status='completed',phase='fit',
            plan_digest=raw['plan_digest'],scope_digest=raw['scope_digest'],charged_seconds=1.,gpu=False,output=str(output),files={'metrics.json':file_digest(path)})
        db.execute('INSERT INTO training_attempts VALUES(?,?,?,?)',(attempt['id'],raw['id'],unit['id'],json.dumps(attempt)))
    return raw


def review_content(**edits):
    return dict(kind='review',observations=['No improvement in this configuration'],evidence_validity='valid',hypothesis_change='Single recipe remains unsupported',
        missing_controls=['Additional matched seeds'],next_questions=['Add matched control or another discriminating branch'],**edits)


def test_graph_strategy_requires_selected_candidate_and_structured_review(fixture):
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture,seconds=120.,research_strategy='graph')
        raw=experiment(s,v.project_id,cid,'graph_candidate',status='draft')
        with pytest.raises(Conflict,match='selected_plan_and_decision'):
            s.loops.call(tool(s,tid,'propose',raw,hypothesis='Synthetic intervention',rationale='Discriminate one mechanism'))
        plan,decision=select(s,cid,tid)
        proposal=s.loops.call(tool(s,tid,'propose',raw,hypothesis='Synthetic intervention',rationale='Discriminate one mechanism',
                                  graph_plan=node_ref(plan),graph_decision=node_ref(decision)))
        assert not next(n for n in s.loops.graph.snapshot(cid).nodes if n.type=='experiment').facts['needs_review']
        with s.store.connect() as db:s.loops.launch_guard(db,raw)
        complete(s,v.project_id,raw)
        with pytest.raises(Conflict,match='structured_review'):
            s.loops.call(tool(s,tid,'review',raw,conclusion='Specific recipe did not improve',next_action='Change one direction'))
        node=write(s,cid,tid,review_content(),sources=[{'kind':'experiment','id':raw['id']}],assessment='indeterminate',limitations=['One seed; mechanism remains open'])
        s.loops.call(tool(s,tid,'review',raw,conclusion='Specific recipe did not improve; mechanism remains open',next_action='Add a matched control',graph_review=node_ref(node)))
        graph=s.loops.graph.snapshot(cid)
        host=next(n for n in graph.nodes if n.type=='review' and n.origin=='host_projection')
        assert host.execution_state=='completed' and host.assessment=='indeterminate'
        assert next(n for n in graph.nodes if n.id==node['id']).evidence_state=='verified'
        assert any(n.type=='decision' for n in graph.nodes) and proposal['round_id']
        assert s.loops.view(cid).state=='active'
        await s.close()
    asyncio.run(case())


def test_unmatched_seeds_cannot_establish_seed_noise_but_uncertainty_is_recordable(fixture):
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture,seconds=120.,research_strategy='graph')
        raw=experiment(s,v.project_id,cid,'seed43',status='draft',parameters={'seed':43,'fold':0,'model_name':'synthetic'})
        plan,decision=select(s,cid,tid)
        s.loops.call(tool(s,tid,'propose',raw,hypothesis='Seed confirmation',rationale='Check matched effects',graph_plan=node_ref(plan),graph_decision=node_ref(decision)))
        complete(s,v.project_id,raw)
        sources=[{'kind':'experiment','id':raw['id']}]
        with pytest.raises(Conflict,match='matched_controls_required'):
            write(s,cid,tid,review_content(attribution='seed_noise'),sources=sources,assessment='indeterminate',limitations=['Only seed42 control'])
        controls=[{'experiment':{'kind':'experiment','id':loop.baseline['experiment_id']},'unit_ids':['unit_base']}]
        with pytest.raises(Conflict,match='matched_seed_split'):
            write(s,cid,tid,review_content(attribution='seed_noise',matched_controls=controls),sources=sources,assessment='indeterminate',limitations=['Only seed42 control'])
        honest=write(s,cid,tid,review_content(),sources=sources,assessment='indeterminate',limitations=['Need original model seed43'])
        assert honest['content']['attribution']=='none' and honest['content']['missing_controls']
        await s.close()
    asyncio.run(case())


def test_knowledge_supersedes_preserves_conditions_and_old_version(fixture):
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture,seconds=120.)
        old=write(s,cid,tid,dict(kind='knowledge',level='experiment',statement='Reader failed in this configuration',category='implementation_issue',applicability='Only this head and split'),
                  assessment='indeterminate',limitations=['No valid mechanism readout'])
        new=write(s,cid,tid,dict(kind='knowledge',level='branch',statement='Repair the reader before judging mechanism',category='comparison_limit',applicability='This protocol; mechanism still open',supersedes=node_ref(old)),
                  sources=[node_ref(old)],assessment='indeterminate',limitations=['No causal conclusion'])
        graph=s.loops.graph.snapshot(cid)
        assert len([n for n in graph.nodes if n.type=='knowledge'])==2
        assert s.loops.graph.detail(cid,old['id'])['node']['content']['applicability']=='Only this head and split'
        assert new['content']['supersedes']['id']==old['id']
        await s.close()
    asyncio.run(case())
