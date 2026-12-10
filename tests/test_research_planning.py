"""Ordinary research turns can plan without reopening a historical loop or launching work."""
import asyncio,json
from pathlib import Path
import pytest
from test_p1_service import fixture
from test_p5_entry import study,formal_runtime
from test_goals import accepted
from test_innovation_loops import experiment
from pathoreason.innovation_loop_contracts import LoopTool
from pathoreason.research_planning import planning_graph_id
from pathoreason.study_io import publish_artifact
from pathoreason.persistence import Conflict
from pathoreason.training_contracts import TrainingDecision


async def ordinary(fixture):
    s,_,_,r=fixture;formal_runtime(r);v=study(s,turns=20);r.hold=True;s.goals.start=lambda:None
    cid=s.store.conversations(v.project_id)[0]['id']
    base=experiment(s,v.project_id,cid)
    result=await s.submit(cid,{'request_key':'planning_turn','text':'Create one small research proposal and an unapproved draft using existing results. No training.',
        'model':'deepseek-v4-pro','execution_mode':'research','goal_mode':'single','skill_id':'baseline-innovation','artifact_ids':[]})
    tid=result['turn']['id'];await accepted(s,tid)
    return s,r,v,cid,tid,base


def call(s,tid,operation,**fields):
    return s.loops.call(LoopTool(turn_id=tid,grant=s.guidance.grant(tid),operation=operation,**fields))


def candidate(s,v,tid):
    path=Path(v.workspace)/'outputs/candidate-planning.json'
    raw={'schema_version':'pathoreason.innovation-proposal/1','proposal_id':'planning','task_id':'task_fixture','revision':'1',
         'title':'Synthetic small adaptation','hypothesis':'A testable change derived from an existing result'}
    path.write_text(json.dumps(raw))
    return publish_artifact(s,v.project_id,'outputs/candidate-planning.json','Candidate',
        {'relation':'adapted_from','sources':[{'kind':'experiment','id':'exp_base'}],'reason':'The existing completed result motivates this new design.'},tid)


def plan(s,cid,tid,card,**edits):
    graph=s.loops.graph.snapshot(cid,loop_id=planning_graph_id(card.project_id))
    content=dict(kind='plan',baseline_relevance='A small adaptation of the established model',differences='Change one aggregation component',
        parent_model={'experiment':{'kind':'experiment','id':'exp_base'},'unit_ids':['unit_base']},
        method_kind='known_mechanism_adaptation',changed=['Aggregation'],fixed=['Inputs','Seed'],controls=['Original model'],
        readouts=['Validation AUC'],expected_seconds=10.,stop_conditions=['Unsupported implementation'])
    node=dict(title='Synthetic planning candidate',public_summary='A future test, not an executed result',source_refs=[{'kind':'artifact','id':card.id}],
              content=content,proposal_artifact_ids=[card.id],**edits)
    return call(s,tid,'graph_update',graph_scope='project',idempotency_key='plan_'+str(graph.graph_revision),
                graph={'expected_graph_revision':graph.graph_revision,'node':node})['node']


def ref(node):return {'kind':'node','id':node['id'],'revision':node['revision']}


def test_candidate_tree_draft_and_analysis_are_recorded_without_loop_or_training(fixture):
    async def case():
        s,r,v,cid,tid,base=await ordinary(fixture)
        with s.store.connect() as db:
            before={t:[tuple(row) for row in db.execute('SELECT * FROM '+t)] for t in ('innovation_loops','training_attempts','study_budget_revisions','training_exposure')}
        info=call(s,tid,'planning_inspect')
        assert info['scope']=='project_planning' and not info['execution_authority'] and info['parent_models'][0]['mean']==.65
        assert call(s,tid,'graph_inspect')['loop_id']==planning_graph_id(v.project_id)
        card=candidate(s,v,tid);original=s.artifact_bytes(card.model_dump())
        node=plan(s,cid,tid,card)
        body=dict(graph_plan=ref(node),idempotency_key='draft_once')
        draft=call(s,tid,'planning_draft',**body)
        assert call(s,tid,'planning_draft',**body)==draft
        view=s.training.view(draft['experiment_id'],v.project_id)
        assert view.status=='draft' and not view.authorized and not view.approval_ready and view.budget is None and not view.attempts
        assert view.planning['execution_preparation_required'] and view.research_binding['plan_id']==node['id']
        assert view.research_binding['proposal_refs'][0]['artifact_id']==card.id
        assert view.presentation.stage_source=='planning_record'
        graph=s.loops.graph.snapshot(cid,loop_id=planning_graph_id(v.project_id))
        assert next(n for n in graph.nodes if n.type=='experiment').execution_state=='draft'
        output=Path(v.workspace)/'outputs/analysis-planning.md';output.write_text('The existing result motivates a future experiment; no new fit was performed.')
        report=publish_artifact(s,v.project_id,'outputs/analysis-planning.md','Existing-result analysis',
            {'relation':'analyses','sources':[{'kind':'experiment','id':'exp_base'},{'kind':'experiment','id':draft['experiment_id']},
               {'kind':'node','loop_id':graph.loop_id,'id':node['id'],'revision':node['revision']}],
             'reason':'Existing results inform this unexecuted design.'},tid)
        assert len(report.research_links[0].sources)==3 and report.research_links[0].actor=={'kind':'agent','turn_id':tid}
        saved=s.store.artifact(card.id,v.project_id)
        assert s.artifact_bytes(saved)==original and {l['relation'] for l in saved['research_links']}=={'adapted_from','informs','references'}
        from pathoreason.research_map import project_map
        assert project_map(s,v.project_id).planning_graph.id==graph.loop_id
        with s.store.connect() as db:
            assert before=={t:[tuple(row) for row in db.execute('SELECT * FROM '+t)] for t in before}
            assert s.training.account.get(db,'exp_base',v.project_id)==base
        assert s.loops.current(cid) is None and s.goals.view(cid) is None
        await s.close()
    asyncio.run(case())


def test_planning_draft_cannot_authorize_or_launch_before_execution_preparation(fixture):
    async def case():
        s,r,v,cid,tid,_=await ordinary(fixture);card=candidate(s,v,tid);node=plan(s,cid,tid,card)
        draft=call(s,tid,'planning_draft',graph_plan=ref(node),idempotency_key='draft')
        budget={'max_wall_seconds':10.,'max_gpu_seconds':0.,'max_unit_seconds':5.,'max_attempts_per_unit':1}
        with pytest.raises(Conflict,match='planning_draft_requires_preparation'):
            s.training.decide(cid,draft['experiment_id'],TrainingDecision(expected_revision=1,request_key='approve',action='authorize',budget=budget))
        with pytest.raises(Conflict,match='planning_draft_requires_preparation'):
            s.training.launch(draft['experiment_id'],v.project_id,{'kind':'agent','turn_id':tid},1)
        with pytest.raises(Conflict,match='delegation_required'):
            call(s,tid,'execute',experiment_id=draft['experiment_id'],expected_revision=1,idempotency_key='execute')
        assert not s.training.view(draft['experiment_id'],v.project_id).authorized
        assert not s.training.view(draft['experiment_id'],v.project_id).attempts
        await s.close()
    asyncio.run(case())


def test_plan_versions_stale_references_and_changed_sources_remain_explicit(fixture):
    async def case():
        s,r,v,cid,tid,_=await ordinary(fixture);card=candidate(s,v,tid);first=plan(s,cid,tid,card)
        revised=plan(s,cid,tid,card,id=first['id'],expected_revision=1)
        # Identical payloads do not manufacture a revision; change an actual design field.
        graph=s.loops.graph.snapshot(cid,loop_id=planning_graph_id(v.project_id))
        raw={k:revised[k] for k in ('title','public_summary','source_refs','content')}
        raw['content'].pop('parent_ref',None);raw.update(id=first['id'],expected_revision=revised['revision'],title='Revised planning candidate')
        changed=call(s,tid,'graph_update',idempotency_key='revise',graph={'expected_graph_revision':graph.graph_revision,'node':raw})['node']
        assert changed['revision']>first['revision']
        with pytest.raises(Conflict,match='revision_conflict'):
            call(s,tid,'planning_draft',graph_plan=ref(first),idempotency_key='stale')
        from pathoreason.research_links import verify_reference
        with s.store.connect() as db:
            pinned=verify_reference(s,db,v.project_id,{'kind':'node','loop_id':graph.loop_id,'id':first['id'],'revision':first['revision']})
            assert pinned['sha256']
            assert db.execute('SELECT count(*) FROM training_experiments').fetchone()[0]==1
        await s.close()
    asyncio.run(case())


def test_existing_expired_loop_and_its_goal_are_not_reopened(fixture):
    from test_innovation_loops import started
    from test_goals import finish
    async def case():
        s,r,v,old_cid,loop,old_tid,_=await started(fixture,seconds=30.)
        await finish(s,r,old_tid)
        with s.store.connect(True) as db:
            old=s.loops.ledger.get(db,loop.id);s.loops.ledger.transition(db,old,'time_exhausted','time_exhausted')
        cid=s.new_conversation(v.project_id,'Separate planning')['id']
        result=await s.submit(cid,{'request_key':'ordinary_planning','text':'Plan using existing evidence only. Do not resume the expired loop.',
            'model':'deepseek-v4-pro','execution_mode':'research','goal_mode':'single','skill_id':'baseline-innovation','artifact_ids':[]})
        tid=result['turn']['id'];await accepted(s,tid)
        with s.store.connect() as db:
            tables=('innovation_loops','research_goals','innovation_loop_rounds','training_attempts','study_budget_revisions')
            before={t:[tuple(row) for row in db.execute('SELECT * FROM '+t)] for t in tables}
        assert call(s,tid,'planning_inspect')['historical_loops'][0]['state']=='time_exhausted'
        card=candidate(s,v,tid);node=plan(s,cid,tid,card)
        draft=call(s,tid,'planning_draft',graph_plan=ref(node),idempotency_key='draft')
        assert draft['research_binding']['loop_id']!=loop.id
        with s.store.connect() as db:assert before=={t:[tuple(row) for row in db.execute('SELECT * FROM '+t)] for t in tables}
        await s.close()
    asyncio.run(case())


def test_project_isolation_and_current_turn_authority_are_required(fixture):
    from pathoreason.research_links import verify_reference
    from pathoreason.persistence import Missing
    async def case():
        s,r,v,cid,tid,_=await ordinary(fixture);card=candidate(s,v,tid);node=plan(s,cid,tid,card)
        other=study(s,key='another_study')
        with s.store.connect() as db:
            with pytest.raises(Missing):verify_reference(s,db,other.project_id,{'kind':'node','loop_id':planning_graph_id(v.project_id),'id':node['id'],'revision':1})
        with pytest.raises(Conflict,match='authority_required'):
            s.loops.call(LoopTool(turn_id=tid,grant='incorrect',operation='planning_draft',graph_plan=ref(node),idempotency_key='invalid'))
        with s.store.connect() as db:assert db.execute('SELECT count(*) FROM training_experiments').fetchone()[0]==1
        await s.close()
    asyncio.run(case())


def test_retry_from_a_later_turn_reuses_the_registered_draft(fixture):
    from test_goals import finish
    async def case():
        s,r,v,cid,tid,_=await ordinary(fixture);card=candidate(s,v,tid);node=plan(s,cid,tid,card)
        fields=dict(graph_plan=ref(node),idempotency_key='recoverable_draft')
        first=call(s,tid,'planning_draft',**fields)
        await finish(s,r,tid)
        result=await s.submit(cid,{'request_key':'verify_retry','text':'Reconcile the existing design draft, without another experiment.',
            'model':'deepseek-v4-pro','execution_mode':'research','goal_mode':'single','skill_id':'baseline-innovation','artifact_ids':[]})
        next_tid=result['turn']['id'];await accepted(s,next_tid)
        assert call(s,next_tid,'planning_draft',**fields)==first
        with s.store.connect() as db:assert db.execute('SELECT count(*) FROM training_experiments').fetchone()[0]==2
        await s.close()
    asyncio.run(case())
