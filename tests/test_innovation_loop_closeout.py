"""Synthetic receipt/transfer tests. Never call a real model or train patient data."""
import asyncio
import json
from pathlib import Path

import pytest
from test_p1_service import fixture
from test_innovation_loops import started, review_round, experiment, tool
from test_goals import finish, accepted
from pathoreason.goals import GoalCheckpoint
from pathoreason.innovation_loop_contracts import LoopAdvance, LoopControl
from pathoreason.innovation_loop_closeout import advance
from pathoreason.persistence import Conflict


async def ended(fixture, *, reviewed=True, artifact=False):
    s,r,v,cid,view,tid,body=await started(fixture,seconds=300.)
    if reviewed: review_round(s,tid,v,cid,'negative',.60)
    evidence={}
    if artifact:
        from pathoreason.contracts import ArtifactIndex
        source=s.store.artifact('art_test',fixture[1]['project_id'])
        s.store.add_artifact(ArtifactIndex.model_validate({**source,'id':'art_closeout','project_id':v.project_id}))
        evidence={'artifact_ids':['art_closeout']}
    s.goals.checkpoint(GoalCheckpoint(turn_id=tid,grant=s.guidance.grant(tid),evidence=evidence,
        expected_revision=s.goals.view(cid).revision,outcome='continue',
        summary='Synthetic negative finding retained',next_action='Review existing evidence'))
    await finish(s,r,tid)
    with s.store.connect(True) as db:
        doc=s.loops.ledger.get(db,view.id)
        doc.update(state='time_exhausted',reason='time_exhausted',charged_seconds=301.,active_since=None,active_monotonic=None)
        s.loops.ledger.save(db,doc,'synthetic_expiry')
        g=s.goals._latest(db,cid);g.update(state='budget_exhausted',reason='innovation_loop_time_exhausted')
        s.goals._save(db,g,'synthetic_expiry')
        w=s.stages.get(db,v.project_id);w.update(stage_id='innovation',conversation_id=cid)
        s.stages.save(db,w,'synthetic_innovation_stage')
    r.hold=False
    async def call(*args,**kwargs):return []
    r.call=call
    return s,r,v,cid,tid


def request(s,cid,key='choose-analysis'):
    loop=s.loops.view(cid)
    return LoopAdvance(request_key=key,expected_revision=loop.revision,
        expected_workflow_revision=loop.next_step.workflow_revision,
        expected_goal_revision=loop.next_step.goal_revision)


def test_end_to_end_negative_results_advance_without_extending_or_retraining(fixture):
    async def case():
        s,r,v,cid,tid=await ended(fixture)
        before=s.loops.view(cid);g=s.goals.view(cid)
        limits=s.formal.view(v.project_id).budget.model_dump();used=s.formal.view(v.project_id).used_turns
        assert before.next_step.can_advance and before.next_step.reviewed_rounds==1
        assert before.next_step.completed_fit_units==1
        body=request(s,cid);calls=len(r.calls)
        result=await advance(s,cid,body)
        assert result.stage_id=='analysis' and result.status=='active'
        assert result.conversation_id!=cid and not result.scientific_approval
        assert len(r.calls)==calls and s.formal.view(v.project_id).used_turns==used
        assert s.formal.view(v.project_id).budget.model_dump()==limits
        after=s.loops.view(cid)
        assert after.revision==before.revision and after.max_seconds==before.max_seconds and after.used_seconds==before.used_seconds
        assert after.rounds==before.rounds and after.next_step is None
        assert s.goals.view(result.conversation_id).id==g.id
        assert s.goals.view(result.conversation_id).turns_used==g.turns_used
        package=result.incoming_handoff
        assert package['source']=='user_requested_loop_closeout'
        assert 'agent_report' not in package and package['agent_reviews'][0]['conclusion']=='Synthetic evidence only'
        assert package['loop_closeout']['goal_state_before']=='budget_exhausted'
        assert (await advance(s,cid,body)).conversation_id==result.conversation_id
        # The next stage must not inherit the expired loop's dispatch guard or skill.
        r.hold=True
        await s.goals.tick();next_tid=s.store.turns(result.conversation_id)[-1]['id'];await accepted(s,next_tid)
        with s.store.connect() as db:assert s.loops.for_turn(db,next_tid) is None
        assert 'HOST AUTONOMOUS INNOVATION DELEGATION' not in r.calls[-1][3]
        assert 'FIVE-STAGE WORKFLOW' in r.calls[-1][3] and 'analysis' in r.calls[-1][3]
        with pytest.raises(Conflict,match='stage_closed'):
            await s.loops.control(cid,LoopControl(request_key='old-reopen',expected_revision=before.revision,action='resume',additional_seconds=120.))
        await s.close()
    asyncio.run(case())


@pytest.mark.parametrize('field',['expected_revision','expected_workflow_revision','expected_goal_revision'])
def test_stale_choices_are_rejected_without_partial_handoff(fixture,field):
    async def case():
        s,r,v,cid,tid=await ended(fixture)
        body=request(s,cid).model_copy(update={field:999})
        with pytest.raises(Conflict):await advance(s,cid,body)
        assert s.stages.view(cid).status=='active'
        assert s.goals.view(cid).state=='budget_exhausted'
        await s.close()
    asyncio.run(case())


def test_changed_metrics_never_become_a_handoff(fixture):
    async def case():
        s,r,v,cid,tid=await ended(fixture)
        (s.data/'synthetic-receipts/negative/metrics.json').write_text('{"best_val_macro_auc":0.99}')
        with pytest.raises(Conflict,match='metric_evidence_changed'):await advance(s,cid,request(s,cid))
        assert s.stages.view(cid).handoff is None
        await s.close()
    asyncio.run(case())


def test_no_completed_results_and_unknown_execution_have_specific_blockers(fixture):
    async def case():
        s,r,v,cid,tid=await ended(fixture,reviewed=False)
        assert s.loops.view(cid).next_step.blocker=='innovation_loop_no_completed_fit'
        with pytest.raises(Conflict,match='no_completed_fit'):await advance(s,cid,request(s,cid))
        with s.store.connect(True) as db:
            base=s.training.account.get(db,'exp_base');base.update(status='needs_reconciliation');s.training.account.save(db,base)
        assert s.loops.view(cid).next_step.blocker=='stage_training_not_terminal'
        await s.close()
    asyncio.run(case())


def test_prepared_handoff_survives_native_busy_and_retry(fixture):
    async def case():
        s,r,v,cid,tid=await ended(fixture)
        body=request(s,cid)
        async def busy(directory):return {s.store.conversation(cid)['native_session']:{'type':'busy'}}
        old=r.status;r.status=busy
        with pytest.raises(Conflict,match='runtime_busy'):await advance(s,cid,body)
        assert s.stages.view(cid).status=='ready'
        r.status=old
        # Even if material changes after preparation, transfer must recheck it.
        path=s.data/'synthetic-receipts/negative/metrics.json';original=path.read_bytes();path.write_text('{}')
        with pytest.raises(Conflict,match='metric_evidence_changed'):await advance(s,cid,body)
        path.write_bytes(original)
        dest=await advance(s,cid,body)
        assert (await advance(s,cid,body)).conversation_id==dest.conversation_id
        assert len(s.store.conversations(v.project_id))==2
        await s.close()
    asyncio.run(case())


def test_registered_agent_materials_are_verified_and_attributed(fixture):
    async def case():
        s,r,v,cid,tid=await ended(fixture,artifact=True)
        dest=await advance(s,cid,request(s,cid))
        evidence=dest.incoming_handoff['verified_evidence']
        assert evidence[0]['id']=='art_closeout' and evidence[0]['scope']=='bytes_verified'
        assert evidence[0]['sha256']==s.store.artifact('art_closeout',v.project_id)['sha256']
        await s.close()
    asyncio.run(case())


def test_completed_but_unreviewed_experiment_can_enter_analysis_honestly(fixture):
    async def case():
        s,r,v,cid,tid=await ended(fixture)
        # A completed candidate without a review is explicitly carried as unfinished analysis.
        with s.store.connect(True) as db:
            item=json.loads(db.execute('SELECT document FROM innovation_loop_rounds LIMIT 1').fetchone()[0])
            item['state']='executed';item.pop('result',None)
            db.execute('UPDATE innovation_loop_rounds SET document=? WHERE id=?',(json.dumps(item),item['id']))
        info=s.loops.view(cid).next_step
        assert info.can_advance and info.reviewed_rounds==0 and info.unreviewed_experiments==1
        dest=await advance(s,cid,request(s,cid))
        assert dest.incoming_handoff['loop_closeout']['unreviewed_experiments']==1
        assert dest.incoming_handoff['agent_reviews']==[]
        assert not dest.scientific_approval
        await s.close()
    asyncio.run(case())


def test_http_route_origin_and_archive_guards(fixture,monkeypatch):
    from fastapi.testclient import TestClient
    import pathoreason.api as api
    from test_project_lifecycle import action
    s,r,v,cid,tid=asyncio.run(ended(fixture));monkeypatch.setattr(api,'service',lambda:s)
    client=TestClient(api.app);body=request(s,cid).model_dump(mode='json')
    url='/api/v2/conversations/'+cid+'/innovation-loop/advance'
    assert client.post(url,json=body,headers={'Origin':'https://foreign.invalid'}).status_code==403
    response=client.post(url,json=body)
    assert response.status_code==200 and response.json()['stage_id']=='analysis'
    assert client.post(url,json=body).json()['conversation_id']==response.json()['conversation_id']
    asyncio.run(s.projects.archive(v.project_id,action(s,v.project_id)))
    assert client.post(url,json=body).status_code==409
    asyncio.run(s.close())
