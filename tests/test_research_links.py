"""Generation-time provenance with real service fixtures, no research-model calls."""
import asyncio, json
from pathlib import Path
import pytest
from test_p1_service import fixture
from test_innovation_loops import started, experiment, tool
from test_research_graph_strategy import select, write, node_ref
from pathoreason.study_io import publish_artifact
from pathoreason.research_links import append_artifact_link, verify_reference
from pathoreason.persistence import Conflict, Missing


def publish_card(s, v, context=None, name='card-v1.json'):
    content={'schema_version':'pathoreason.innovation-proposal/1','proposal_id':'idea','task_id':'task_fixture',
             'revision':'1','title':'Synthetic candidate','hypothesis':'A recorded, testable adaptation'}
    (Path(v.workspace)/'outputs'/name).write_text(json.dumps(content))
    return publish_artifact(s,v.project_id,'outputs/'+name,'Candidate',context)


INDEPENDENT={'relation':'independent','sources':[],'reason':'Candidate recorded before a tree node is selected.'}


def test_empty_new_metadata_does_not_change_historical_serialization(fixture):
    from test_p5_entry import study,formal_runtime
    from pathoreason.research_graph_contracts import NodeWrite
    from pathoreason.stages import StageHandoff
    s,_,_,runtime=fixture;formal_runtime(runtime);v=study(s)
    card=publish_card(s,v)
    assert 'research_links' not in card.model_dump(mode='json')
    node=NodeWrite(title='Original hypothesis',public_summary='Original payload',source_refs=[{'kind':'round','id':'round_fixture'}],
                  content={'kind':'hypothesis','observation':'Observation','explanation':'Explanation',
                           'competing_explanations':['Alternative'],'discriminating_question':'Question'})
    assert 'proposal_artifact_ids' not in node.model_dump(mode='json')
    handoff=StageHandoff(stage_id='data',workflow_revision=1,summary='Original handoff',next_action='Continue')
    assert 'research_context' not in handoff.model_dump(mode='json')


def test_generation_records_card_node_experiment_and_analysis_links(fixture):
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture,seconds=120.,research_strategy='graph')
        original_calls=len(r.calls)
        card=publish_card(s,v,INDEPENDENT);before=s.artifact_bytes(card.model_dump())
        draft,_=select(s,cid,tid)
        plan=write(s,cid,tid,{k:value for k,value in draft['content'].items() if k!='parent_ref'},title='Candidate bound at creation',
                   proposal_artifact_ids=[card.id],sources=[{'kind':'artifact','id':card.id}])
        assert plan['facts']['proposal_refs'][0]['artifact_id']==card.id
        assert next(n for n in s.loops.graph.snapshot(cid).nodes if n.id==plan['id']).evidence_state=='verified'
        choice=write(s,cid,tid,{'kind':'decision','selected':node_ref(plan),'action':'explore',
                    'baseline_relevance':'Selected baseline','expected_information':'Test one change','expected_seconds':10.},sources=[node_ref(plan)])
        raw=experiment(s,v.project_id,cid,'linked',status='draft')
        s.loops.call(tool(s,tid,'propose',raw,hypothesis='One adaptation',rationale='One recorded experiment',graph_plan=node_ref(plan),graph_decision=node_ref(choice)))
        with s.store.connect() as db:
            round_doc=json.loads(db.execute('SELECT document FROM innovation_loop_rounds WHERE loop_id=?',(loop.id,)).fetchone()[0])
        assert round_doc['graph_binding']['proposal_refs'][0]['artifact_id']==card.id
        exp=next(n for n in s.loops.graph.snapshot(cid).nodes if n.type=='experiment')
        assert exp.facts['research_binding']['plan_id']==plan['id']
        assert not s.training.account.view(raw['id'])['authorized']
        path=Path(v.workspace)/'outputs/analysis';path.mkdir();(path/'result-v1.md').write_text('Synthetic analysis with structured sources.')
        context={'relation':'analyses','sources':[{'kind':'experiment','id':raw['id']},
                 {'kind':'node','loop_id':loop.id,**node_ref(plan)}],'reason':'This report analyses the selected experiment and plan.'}
        # node_ref includes kind=node, the explicit loop and revision remain intact.
        report=publish_artifact(s,v.project_id,'outputs/analysis/result-v1.md','Analysis',context,tid)
        again=publish_artifact(s,v.project_id,'outputs/analysis/result-v1.md','Analysis',context,tid)
        assert report.id==again.id and len(again.research_links)==1
        assert next(x for x in report.research_links[0].sources if x.kind=='experiment').sha256==raw['plan_digest']
        assert report.research_links[0].actor=={'kind':'agent','turn_id':tid}
        assert s.artifact_bytes(s.store.artifact(card.id,v.project_id))==before
        assert len(s.store.artifact(card.id,v.project_id)['research_links'])==2
        assert len(r.calls)==original_calls
        await s.close()
    asyncio.run(case())


def test_publication_requires_sources_or_explicit_independence_for_graph_candidates(fixture):
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture)
        before=len(s.store.artifacts(v.project_id))
        with pytest.raises(ValueError,match='research_context_required'):publish_card(s,v)
        assert len(s.store.artifacts(v.project_id))==before
        card=publish_card(s,v,INDEPENDENT)
        assert card.research_links[0].relation=='independent'
        with pytest.raises(ValueError,match='sources_or_explicit'):publish_card(s,v,{'relation':'describes','sources':[],'reason':'Missing sources'})
        await s.close()
    asyncio.run(case())


def test_invalid_cross_project_or_changed_reference_cannot_partially_publish(fixture):
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture)
        plan,_=select(s,cid,tid);before=len(s.store.artifacts(v.project_id))
        bad={'relation':'describes','sources':[{'kind':'node','loop_id':'loop_other','id':plan['id'],'revision':1}],'reason':'Invalid project source'}
        with pytest.raises(Missing,match='loop_not_found'):publish_card(s,v,bad)
        bad['sources']=[{'kind':'node','loop_id':loop.id,'id':plan['id'],'revision':1,'sha256':'0'*64}]
        with pytest.raises(Conflict,match='reference_changed'):publish_card(s,v,bad)
        assert len(s.store.artifacts(v.project_id))==before
        await s.close()
    asyncio.run(case())


def test_annotations_pin_old_node_versions_and_preserve_actor_and_original_bytes(fixture):
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture)
        plan,_=select(s,cid,tid);card=publish_card(s,v,INDEPENDENT)
        old={'kind':'node','loop_id':loop.id,'id':plan['id'],'revision':plan['revision']}
        revised=write(s,cid,tid,{**{k:value for k,value in plan['content'].items() if k!='parent_ref'},'differences':'A revised design'},id=plan['id'],expected_revision=plan['revision'])
        assert revised['revision']>old['revision']
        context={'relation':'adapted_from','sources':[old],'reason':'Verified historical design correspondence; retain its exact original version.'}
        actor={'kind':'manual_reconciliation','operator':'development_assistant','evidence':'synthetic_original_receipt'}
        with s.store.connect(True) as db:
            first=append_artifact_link(s,db,v.project_id,card.id,context,actor)
            assert append_artifact_link(s,db,v.project_id,card.id,context,actor)==first
        saved=s.store.artifact(card.id,v.project_id)
        assert len(saved['research_links'])==2 and saved['research_links'][-1]['actor']==actor
        assert saved['research_links'][-1]['sources'][0]['revision']==old['revision']
        assert s.artifact_bytes(saved)==s.artifact_bytes(card.model_dump())
        with s.store.connect() as db:
            with pytest.raises(Conflict,match='reference_changed'):
                verify_reference(s,db,v.project_id,{**old,'sha256':'f'*64})
        await s.close()
    asyncio.run(case())


def test_explicit_experiment_plan_digest_changes_are_detected(fixture):
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture)
        with s.store.connect() as db:
            ref=verify_reference(s,db,v.project_id,{'kind':'experiment','id':loop.baseline['experiment_id']})
        with s.training.account.db() as db:
            raw=s.training.account.get(db,ref['id']);raw['plan_digest']='e'*64;s.training.account.save(db,raw)
        with s.store.connect() as db:
            with pytest.raises(Conflict,match='reference_changed'):verify_reference(s,db,v.project_id,ref)
        await s.close()
    asyncio.run(case())


def test_revising_a_candidate_keeps_its_registered_source_without_republishing(fixture):
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture)
        card=publish_card(s,v,INDEPENDENT);draft,_=select(s,cid,tid)
        content={k:value for k,value in draft['content'].items() if k!='parent_ref'}
        plan=write(s,cid,tid,content,proposal_artifact_ids=[card.id])
        revised=write(s,cid,tid,{**content,'differences':'One updated design'},id=plan['id'],expected_revision=plan['revision'])
        assert revised['facts']['proposal_refs'][0]['artifact_id']==card.id
        links=s.store.artifact(card.id,v.project_id)['research_links']
        assert [link['sources'][0]['revision'] for link in links if link['relation']=='informs']==[plan['revision'],revised['revision']]
        assert links[-1]['actor']['kind']=='host_revision'
        assert next(n for n in s.loops.graph.snapshot(cid).nodes if n.id==revised['id']).evidence_state=='verified'
        await s.close()
    asyncio.run(case())


@pytest.mark.parametrize('changed', [False, True])
def test_analysis_handoff_pins_sources_before_settlement_and_keeps_original_output(fixture,changed):
    from test_goals import start,finish
    from pathoreason.goals import GoalCheckpoint
    async def case():
        s,r,v,cid,tid,_=await start(fixture)
        raw=experiment(s,v.project_id,cid,'analysis_input')
        with s.store.connect(True) as db:
            workflow=s.stages.get(db,v.project_id);workflow['stage_id']='analysis';s.stages.save(db,workflow,'synthetic_analysis_setup')
        root=Path(v.workspace);(root/'outputs/result.md').write_text('Synthetic result with an identified experiment.')
        report=publish_artifact(s,v.project_id,'outputs/result.md','Analysis result')
        workflow=s.stages.view(cid)
        body=GoalCheckpoint(turn_id=tid,grant=s.guidance.grant(tid),expected_revision=s.goals.view(cid).revision,
            outcome='completed',summary='Analysis delivered',evidence={'artifact_ids':[report.id]},
            stage_handoff={'stage_id':'analysis','workflow_revision':workflow.revision,'summary':'Observed result','next_action':'Write the draft',
                'research_context':{'relation':'analyses','sources':[{'kind':'experiment','id':raw['id']}],'reason':'This experiment supplies the reported result.'}})
        s.goals.checkpoint(body)
        with s.store.connect() as db:
            checkpoint=json.loads(db.execute('SELECT checkpoint FROM goal_turns WHERE turn_id=?',(tid,)).fetchone()[0])
        assert checkpoint['stage_handoff']['research_context']['sources'][0]['sha256']==raw['plan_digest']
        if changed:
            with s.training.account.db() as db:
                raw['plan_digest']='c'*64;s.training.account.save(db,raw)
        await finish(s,r,tid)
        saved=s.store.artifact(report.id,v.project_id)
        if changed:
            assert s.goals.view(cid).reason=='stage_research_sources_changed'
            assert not saved.get('research_links') and s.stages.view(cid).status=='active'
        else:
            assert saved['research_links'][0]['sources'][0]['id']==raw['id']
            assert saved['research_links'][0]['actor']=={'kind':'stage_handoff','turn_id':tid}
            assert s.stages.view(cid).handoff['research_context']['sources'][0]['sha256']==raw['plan_digest']
        assert s.artifact_bytes(saved)==b'Synthetic result with an identified experiment.'
        await s.close()
    asyncio.run(case())
