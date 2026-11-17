"""Budget and resume share a user decision; no implicit reset or duplicate run."""
import pytest
from pathoreason.persistence import Conflict
from pathoreason.training_contracts import TrainingDecision
from test_p1_service import fixture
from test_training_executor import environment,setup_plan,approve,budget,wait
from test_training_attempt_windows import no_dispatch,one_attempt


def resume(s,cid,v,key,b=None):
    return s.training.decide(cid,v.id,TrainingDecision(expected_revision=v.revision,request_key=key,action='resume',budget=b))


def test_one_decision_saves_budget_resumes_real_worker_and_preserves_completed_units(fixture,environment):
    script='''import json,os,pathlib,time
spec=json.load(open(os.environ['PATHOREASON_INPUT_MANIFEST']))
out=pathlib.Path(os.environ['PATHOREASON_OUTPUT_DIR'])
if spec['parameters']['seed']==1:time.sleep(3)
(out/'checkpoint.json').write_text('{}');(out/'result.json').write_text('{}')
'''
    s,r,v,cid,request,task,p,body,op=setup_plan(fixture,environment,script,units=2)
    approve(s,cid,p,budget(wall=30,unit=2,attempts=3));stopped=wait(s,p.id,v.project_id)
    assert stopped.status=='budget_exhausted' and [a['status'] for a in stopped.attempts]==['completed','budget_exhausted']
    before=stopped.attempts.copy();window=stopped.attempt_window;scope=stopped.scope_digest
    b=budget(wall=45,unit=8,attempts=3)
    started=resume(s,cid,stopped,'save-and-resume',b);done=wait(s,p.id,v.project_id)
    assert done.status=='completed' and done.budget==b and len(done.attempts)==3
    assert done.attempts[:2]==before and done.attempts[-1]['unit_id']=='unit_1'
    assert done.attempt_window==window and done.scope_digest==scope and done.used_wall_seconds>stopped.used_wall_seconds
    replay=resume(s,cid,stopped,'save-and-resume',b)
    assert replay.run_id==started.run_id and replay.attempts==done.attempts and replay.attempt_window==window
    assert not r.calls


@pytest.mark.parametrize('gpu',[False,True])
def test_exhausted_resume_rolls_back_without_false_ready_state(fixture,environment,monkeypatch,gpu):
    s,r,v,cid,request,task,p,body,op=setup_plan(fixture,environment,units=1);no_dispatch(s,monkeypatch)
    if gpu:
        body=body.model_copy(update={'experiment_id':p.id,'expected_revision':p.revision,'plan':body.plan.model_copy(update={'gpu_uuid':'GPU-00000000-0000-4000-8000-000000000001'})})
        p=s.training.prepare(v.project_id,cid,body,{'kind':'fixture'})
    b=budget(wall=30 if gpu else 5,unit=5,attempts=3).model_copy(update={'max_gpu_seconds':5. if gpu else 0.})
    approved=approve(s,cid,p,b);one_attempt(s,approved,status='budget_exhausted',charge=5)
    s.training.account.state(p.id,'train_fixture','budget_exhausted','training_budget_or_unit_deadline')
    stopped=s.training.view(p.id);before=stopped.model_dump()
    with pytest.raises(Conflict,match='training_gpu_budget_exhausted' if gpu else 'training_wall_budget_exhausted'):
        resume(s,cid,stopped,'invalid-resume',b)
    assert s.training.view(p.id).model_dump()==before
    increased=b.model_copy(update={'max_gpu_seconds':10.} if gpu else {'max_wall_seconds':10.})
    # Failed validation did not consume the idempotency key or change revision.
    ready=resume(s,cid,stopped,'invalid-resume',increased)
    assert ready.budget==increased and ready.status=='ready' and ready.error is None
    assert ready.attempt_window==stopped.attempt_window and ready.attempts==stopped.attempts


def test_dispatch_failure_preserves_saved_budget_and_is_not_reported_ready(fixture,environment,monkeypatch):
    s,r,v,cid,request,task,p,body,op=setup_plan(fixture,environment,units=1);no_dispatch(s,monkeypatch)
    approved=approve(s,cid,p,budget(attempts=3));stopped=one_attempt(s,approved)
    calls=[]
    def unavailable(*args):calls.append(args);raise Conflict('training_backend_unavailable')
    monkeypatch.setattr(s.training,'launch',unavailable)
    b=budget(wall=60,unit=20,attempts=3)
    with pytest.raises(Conflict,match='training_backend_unavailable'):resume(s,cid,stopped,'dispatch-fails',b)
    failed=s.training.view(p.id)
    assert failed.status=='failed' and failed.error=='training_backend_unavailable' and failed.budget==b
    assert failed.attempts==stopped.attempts and failed.attempt_window==stopped.attempt_window
    assert any(e['kind']=='launch_rejected' for e in failed.events)
    replay=resume(s,cid,stopped,'dispatch-fails',b)
    assert replay.status=='failed' and len(calls)==1
    with pytest.raises(Conflict,match='training_revision_conflict'):resume(s,cid,stopped,'stale',b)


def test_resume_cannot_lower_attempt_limit_below_current_window_usage(fixture,environment,monkeypatch):
    s,r,v,cid,request,task,p,body,op=setup_plan(fixture,environment,units=1);no_dispatch(s,monkeypatch)
    approved=approve(s,cid,p,budget(attempts=3));failed=one_attempt(s,approved);failed=one_attempt(s,failed)
    before=failed.model_dump()
    with pytest.raises(ValueError,match='training_attempt_limit_below_usage'):resume(s,cid,failed,'shrink',budget(attempts=1))
    assert s.training.view(p.id).model_dump()==before
