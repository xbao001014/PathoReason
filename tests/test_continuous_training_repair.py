import asyncio
import pytest
from pathoreason.persistence import Conflict
from pathoreason.training_contracts import TrainingToolInput
from test_p1_service import fixture
from test_training_executor import environment,setup_plan,approve,budget
from test_training_attempt_windows import no_dispatch,one_attempt
from test_goals import accepted


def repair_request(view, **kwargs):
    return TrainingToolInput(turn_id='turn_fixture',grant='fixture',operation='repair',
        experiment_id=view.id,expected_revision=view.revision,snapshot_id=view.plan.snapshot_id,
        reason='Fix serialization only; scientific settings remain approved',**kwargs)


def test_repair_uses_approved_protocol_and_keeps_usage_and_attempt_window(fixture,environment,monkeypatch):
    s,_,v,cid,_,_,draft,body,_=setup_plan(fixture,environment,units=1)
    no_dispatch(s,monkeypatch)
    approved=approve(s,cid,draft,budget(attempts=3));failed=one_attempt(s,approved,charge=2)
    polluted=failed.plan.model_copy(update={'protocol':failed.plan.protocol+' | technical fix note'})
    pending=s.training.prepare(v.project_id,cid,body.model_copy(update={
        'experiment_id':failed.id,'expected_revision':failed.revision,'plan':polluted}),{'kind':'fixture'})
    assert not pending.authorized
    fixed=s.training.repair(v.project_id,cid,repair_request(pending),{'kind':'fixture'})
    assert fixed.authorized and fixed.status=='ready'
    assert fixed.plan.protocol==approved.plan.protocol and fixed.budget==approved.budget
    assert fixed.attempt_window==approved.attempt_window and fixed.attempts==failed.attempts
    assert fixed.used_wall_seconds==failed.used_wall_seconds
    assert any(e['kind']=='technical_repair_prepared' for e in fixed.events)


def test_repair_cannot_smuggle_plan_or_discard_changed_scientific_parameters(fixture,environment,monkeypatch):
    s,_,v,cid,_,_,draft,body,_=setup_plan(fixture,environment,units=1)
    no_dispatch(s,monkeypatch);approved=approve(s,cid,draft)
    with pytest.raises(ValueError,match='cannot_replace_scientific_plan'):
        s.training.repair(v.project_id,cid,repair_request(approved).model_copy(update={'plan':approved.plan}),{'kind':'fixture'})
    changed=approved.plan.model_copy(update={'memory_gib':32})
    pending=s.training.prepare(v.project_id,cid,body.model_copy(update={'experiment_id':draft.id,
        'expected_revision':approved.revision,'plan':changed}),{'kind':'fixture'})
    with pytest.raises(Conflict,match='scientific_scope_changed'):
        s.training.repair(v.project_id,cid,repair_request(pending),{'kind':'fixture'})
    assert not s.training.view(draft.id).authorized


@pytest.mark.parametrize('status',['stopped','budget_exhausted','needs_reconciliation'])
def test_repair_keeps_explicit_resume_gates(fixture,environment,monkeypatch,status):
    s,_,v,cid,_,_,draft,_,_=setup_plan(fixture,environment,units=1)
    no_dispatch(s,monkeypatch);approved=approve(s,cid,draft)
    with s.training.account.db() as db:
        d=s.training.account.get(db,draft.id);d.update(status=status,error='synthetic gate');s.training.account.save(db,d)
    held=s.training.view(draft.id)
    fixed=s.training.repair(v.project_id,cid,repair_request(held),{'kind':'fixture'})
    assert fixed.status==status and fixed.attempt_window==approved.attempt_window


def test_continuous_repair_dispatches_once_without_another_user_approval(fixture,environment,monkeypatch):
    s,r,v,cid,request,_,draft,_,_=setup_plan(fixture,environment,units=1,study_turns=5)
    no_dispatch(s,monkeypatch);approved=approve(s,cid,draft,budget(attempts=3));failed=one_attempt(s,approved,charge=1)
    launches=[]
    def launch(eid,pid,actor,revision):
        current=s.training.view(eid,pid);assert current.authorized
        launches.append((eid,revision));return current
    monkeypatch.setattr(s.training,'launch',launch)
    s.goals.start=lambda:None;r.hold=True
    async def case():
        submitted=await s.submit(cid,{**request,'request_key':'continuous-code-repair','text':'在已有预算内持续修复并继续',
                                     'skill_id':None,'artifact_ids':[],'goal_mode':'continuous'})
        tid=submitted['turn']['id'];await accepted(s,tid)
        body=repair_request(failed,idempotency_key='protected-repair').model_copy(update={'turn_id':tid,'grant':s.guidance.grant(tid)})
        first=s.training.call(body);second=s.training.call(body)
        assert first==second and len(launches)==1
        current=s.training.view(draft.id)
        assert current.attempt_window==approved.attempt_window and current.budget==approved.budget
        assert len(current.attempts)==1 and current.used_wall_seconds==1
        await s.close()
    asyncio.run(case())


def test_pause_racing_with_preflight_prevents_queue(fixture,environment,monkeypatch):
    s,r,v,cid,request,_,draft,_,_=setup_plan(fixture,environment,units=1,study_turns=5)
    real_launch=s.training.launch;no_dispatch(s,monkeypatch);approved=approve(s,cid,draft)
    s.goals.start=lambda:None;r.hold=True
    original=s.training.input_preflight
    async def case():
        result=await s.submit(cid,{**request,'request_key':'pause-race','text':'持续执行原预算',
            'skill_id':None,'artifact_ids':[],'goal_mode':'continuous'})
        tid=result['turn']['id'];await accepted(s,tid)
        def pause(pid,plan):
            receipt=original(pid,plan)
            with s.store.connect(True) as db:
                goal=s.goals._latest(db,cid);goal['state']='paused';s.goals._save(db,goal,'fixture_pause')
            return receipt
        monkeypatch.setattr(s.training,'input_preflight',pause)
        with pytest.raises(Conflict,match='continuous_goal_not_active'):
            real_launch(draft.id,v.project_id,{'kind':'agent','turn_id':tid},approved.revision)
        assert s.training.view(draft.id).run_id is None
        await s.close()
    asyncio.run(case())
