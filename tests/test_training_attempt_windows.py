import json,os
import pytest
from pathoreason.persistence import Conflict
from pathoreason.training_account import window_attempts,identity,boot_id
from pathoreason.training_contracts import TrainingDecision
from test_p1_service import fixture
from test_training_executor import environment,setup_plan,approve,budget,wait


def decision(s,cid,v,action,key,b=None,**extra):
    return s.training.decide(cid,v.id,TrainingDecision(expected_revision=v.revision,request_key=key,action=action,budget=b,**extra))


def test_real_worker_new_review_gets_same_limit_and_preserves_old_attempts(fixture,environment):
    s,r,v,cid,request,task,p,body,_=setup_plan(fixture,environment,'raise RuntimeError("synthetic failure")\n',units=1)
    b=budget(wall=90,unit=15,attempts=1)
    approve(s,cid,p,b);failed=wait(s,p.id,v.project_id);old=failed.attempts[0].copy()
    first=failed.attempt_window
    assert first and old['attempt_window_id']==first.id
    # Ordinary continuation cannot refresh the already-consumed window.
    decision(s,cid,failed,'resume','ordinary-resume');exhausted=wait(s,p.id,v.project_id)
    assert exhausted.error=='training_unit_attempt_limit' and len(exhausted.attempts)==1
    assert exhausted.attempt_window==first
    approved=decision(s,cid,exhausted,'authorize','new-review',b)
    again=wait(s,p.id,v.project_id)
    assert again.attempt_window.number==2 and again.attempt_window.id!=first.id
    assert again.budget==b and again.attempts[0]==old and len(again.attempts)==2
    assert again.used_wall_seconds>failed.used_wall_seconds
    assert len(window_attempts(again.model_dump(),again.attempts))==1
    assert s.training.receipt(again)['attempt_usage']==[{'unit_id':'unit_0','current_window':1,'historical':2}]
    # Replayed old approval and stale new requests cannot mint another window/run.
    replay=decision(s,cid,exhausted,'authorize','new-review',b)
    assert replay.attempt_window==again.attempt_window and replay.run_id==again.run_id
    with pytest.raises(Conflict,match='revision_conflict'):decision(s,cid,exhausted,'authorize','stale-review',b)
    assert not r.calls


def no_dispatch(s,monkeypatch):
    monkeypatch.setattr(s.training,'launch',lambda eid,pid,actor,revision:s.training.view(eid,pid))


def one_attempt(s,v,*,status='failed',charge=1):
    with s.training.account.db() as db:
        d=s.training.account.get(db,v.id);d.update(status='running',run_id='train_fixture');s.training.account.save(db,d)
    a=s.training.account.begin(v.id,'train_fixture',v.plan.units[0].model_dump(),'/synthetic-output')
    s.training.account.finish(v.id,a['id'],charge,status)
    s.training.account.state(v.id,'train_fixture','failed','synthetic')
    return s.training.view(v.id)


def test_prepare_and_budget_do_not_reset_and_legacy_ledger_survives(fixture,environment,monkeypatch):
    s,r,v,cid,request,task,p,body,_=setup_plan(fixture,environment,units=1);no_dispatch(s,monkeypatch)
    approved=approve(s,cid,p,budget(attempts=1));failed=one_attempt(s,approved)
    # Model a pre-upgrade experiment without rewriting any real user data.
    with s.training.account.db() as db:
        d=s.training.account.get(db,p.id);d.pop('attempt_window');s.training.account.save(db,d)
        a=failed.attempts[0];a.pop('attempt_window_id');db.execute('update training_attempts set document=? where id=?',(json.dumps(a),a['id']))
    legacy=s.training.view(p.id);old=legacy.attempts[0].copy()
    repaired=s.training.prepare(v.project_id,cid,body.model_copy(update={'experiment_id':p.id,'expected_revision':legacy.revision}),{'kind':'fixture'})
    assert repaired.attempt_window is None and len(window_attempts(repaired.model_dump(),repaired.attempts))==1
    saved=decision(s,cid,repaired,'budget','save-only',budget(attempts=1))
    resumed=decision(s,cid,saved,'resume','resume-only')
    assert resumed.attempt_window is None
    with s.training.account.db() as db:
        d=s.training.account.get(db,p.id);d.update(status='running',run_id='train_fixture');s.training.account.save(db,d)
    with pytest.raises(ValueError,match='attempt_limit'):s.training.account.begin(p.id,'train_fixture',p.plan.units[0].model_dump(),'/synthetic-output')
    s.training.account.state(p.id,'train_fixture','budget_exhausted','training_unit_attempt_limit')
    fresh=decision(s,cid,s.training.view(p.id),'authorize','review-legacy',budget(attempts=1))
    assert fresh.attempt_window and not window_attempts(fresh.model_dump(),fresh.attempts)
    assert fresh.attempts[0]==old and fresh.used_wall_seconds==legacy.used_wall_seconds
    # No dispatch took place: repeated approval with a fresh key retains the unused window.
    reused=decision(s,cid,fresh,'authorize','review-before-dispatch',budget(attempts=1))
    assert reused.attempt_window==fresh.attempt_window


def test_unknown_active_and_stale_reviews_do_not_reset(fixture,environment,monkeypatch):
    s,r,v,cid,request,task,p,body,_=setup_plan(fixture,environment,units=1);no_dispatch(s,monkeypatch)
    ready=approve(s,cid,p,budget(wall=90,unit=10,attempts=1));lost=one_attempt(s,ready,status='unknown')
    with pytest.raises(Conflict,match='acknowledgement'):decision(s,cid,lost,'authorize','blind',budget(wall=90,unit=10,attempts=1))
    assert s.training.view(p.id).attempt_window==ready.attempt_window
    checked=decision(s,cid,lost,'authorize','checked',budget(wall=90,unit=10,attempts=1),acknowledge_unknown=True)
    assert checked.used_wall_seconds==lost.used_wall_seconds and checked.attempts==lost.attempts
    assert checked.attempt_window!=lost.attempt_window
    with s.training.account.db() as db:
        d=s.training.account.get(db,p.id);d.update(status='running',controller={'pid':os.getpid(),'identity':identity(os.getpid()),'boot_id':boot_id()});s.training.account.save(db,d)
    with pytest.raises(Conflict,match='not_awaiting_approval'):decision(s,cid,checked,'authorize','active',budget(wall=90,unit=10,attempts=1),acknowledge_unknown=True)
    assert s.training.view(p.id).attempt_window==checked.attempt_window


def test_time_and_exposure_are_not_reset_and_budget_floor_is_window_local(fixture,environment,monkeypatch):
    s,r,v,cid,request,task,p,body,_=setup_plan(fixture,environment,units=1);no_dispatch(s,monkeypatch)
    approved=approve(s,cid,p,budget(wall=30,unit=10,attempts=3));failed=one_attempt(s,approved,charge=6)
    failed=one_attempt(s,failed,charge=6)
    with s.training.account.db() as db:
        db.execute('insert into training_exposure values(?,?,?)',(v.project_id,'synthetic-sealed',json.dumps({'count':2,'sealed':True,'attempts':[{'experiment_id':p.id,'unit_id':'eval'}]})))
        exposure=db.execute('select document from training_exposure').fetchall()
    with pytest.raises(ValueError,match='below_usage'):decision(s,cid,failed,'budget','shrink-current',budget(attempts=1))
    with pytest.raises(ValueError,match='below_consumption'):decision(s,cid,failed,'authorize','shrink-time',budget(wall=5,unit=5,attempts=1))
    fresh=decision(s,cid,failed,'authorize','new-window',budget(attempts=1))
    assert fresh.used_wall_seconds==12 and fresh.used_gpu_seconds==0 and fresh.attempts==failed.attempts
    assert not window_attempts(fresh.model_dump(),fresh.attempts)
    with s.training.account.db() as db:assert [tuple(x) for x in db.execute('select document from training_exposure')]==[tuple(x) for x in exposure]
    # New per-unit attempts cannot evade the still-exhausted cumulative time budget.
    exhausted=one_attempt(s,fresh,charge=18)
    decision(s,cid,exhausted,'authorize','time-still-exhausted',budget(attempts=1))
    with s.training.account.db() as db:
        d=s.training.account.get(db,p.id);d.update(status='running',run_id='train_fixture');s.training.account.save(db,d)
    with pytest.raises(ValueError,match='training_budget_exhausted'):s.training.account.begin(p.id,'train_fixture',p.plan.units[0].model_dump(),'/synthetic-output')


def revise_plan(s, project_id, cid, body, current, plan=None):
    return s.training.prepare(project_id, cid, body.model_copy(update={
        'experiment_id': current.id, 'expected_revision': current.revision,
        'plan': body.plan if plan is None else plan,
    }), {'kind': 'fixture'})


@pytest.mark.parametrize('status,error', [
    ('stopped', 'training_stop_requested'),
    ('budget_exhausted', 'training_unit_attempt_limit'),
    ('needs_reconciliation', 'training_controller_lost'),
])
def test_repair_preserves_review_blocks(fixture, environment, status, error):
    s, runtime, project, cid, _, _, draft, body, _ = setup_plan(fixture, environment, units=1)
    original = approve(s, cid, draft)
    assert wait(s, draft.id, project.project_id).status == 'completed'
    s.training.account.state(draft.id, original.run_id, status, error)
    held = s.training.view(draft.id)
    repaired = revise_plan(s, project.project_id, cid, body, held)
    assert repaired.status == status and repaired.error == error and repaired.authorized
    assert repaired.attempt_window == original.attempt_window
    with pytest.raises(Conflict, match='not_launchable'):
        s.training.launch(draft.id, project.project_id, {'kind': 'agent'}, repaired.revision)


@pytest.mark.parametrize('action', ['stop', 'cancel'])
def test_human_stop_or_cancel_during_scope_review_blocks_automatic_restart(fixture, environment, monkeypatch, action):
    s, runtime, project, cid, _, _, draft, body, _ = setup_plan(fixture, environment, units=1)
    no_dispatch(s, monkeypatch)
    approved = approve(s, cid, draft)
    pending = revise_plan(s, project.project_id, cid, body, approved, body.plan.model_copy(update={
        'protocol': 'A different, unreviewed protocol',
    }))
    assert pending.status == 'draft' and not pending.authorized
    held = decision(s, cid, pending, action, 'hold')
    if action == 'cancel':
        assert held.status == 'cancelled' and not held.authorized
        with pytest.raises(Conflict, match='plan_not_editable'):
            revise_plan(s, project.project_id, cid, body, held)
    else:
        restored = revise_plan(s, project.project_id, cid, body, held)
        assert restored.status == 'stopped' and restored.authorized
        assert restored.attempt_window == approved.attempt_window


def test_agent_cannot_queue_retry_when_attempt_allowance_is_used(fixture, environment):
    s, runtime, project, cid, _, _, draft, body, _ = setup_plan(
        fixture, environment, 'raise RuntimeError("synthetic failure")\n', units=1)
    first = approve(s, cid, draft, budget(attempts=1))
    failed = wait(s, draft.id, project.project_id)
    assert failed.status == 'failed' and len(failed.attempts) == 1
    repaired = revise_plan(s, project.project_id, cid, body, failed)
    with pytest.raises(ValueError, match='training_unit_attempt_limit'):
        s.training.launch(draft.id, project.project_id, {'kind': 'agent'}, repaired.revision)
    assert s.training.view(draft.id).run_id == first.run_id
    assert s.training.view(draft.id).attempt_window == first.attempt_window
