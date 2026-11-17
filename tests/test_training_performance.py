import json
from pathlib import Path
from types import SimpleNamespace
import pytest
from pydantic import ValidationError
from pathoreason.persistence import Conflict
from pathoreason.training_contracts import TrainingDecision,TrainingExecutionSettings,TrainingToolInput,TrainingPlan
from pathoreason.training_files import file_digest,InputVerifier
from test_p1_service import fixture
from test_task_workspaces import commit
from test_training_executor import environment,setup_plan,approve,budget,wait

GPU='GPU-00000000-0000-4000-8000-000000000001'

def selection(s,monkeypatch):
    item=SimpleNamespace(gpu_uuid=GPU,revision=1)
    monkeypatch.setattr(s.gpu_settings,'frozen',lambda cid:item)
    monkeypatch.setattr(s.gpu_settings,'view',lambda cid:item)
    monkeypatch.setattr('pathoreason.hardware.gpu_inventory',lambda:[SimpleNamespace(uuid=GPU)])


def execution(gpu=GPU,mode='sha256_cached',revision=1):
    return TrainingExecutionSettings(gpu_uuid=gpu,gpu_selection_revision=revision,input_verification=mode)


def test_review_execution_atomically_binds_gpu_cache_and_retains_input_scope(fixture,environment,monkeypatch):
    s,r,v,cid,request,task,p,body,_=setup_plan(fixture,environment,units=1);selection(s,monkeypatch)
    monkeypatch.setattr(s.training,'launch',lambda eid,pid,actor,revision:s.training.view(eid,pid))
    before=s.training.view(p.id).model_dump()
    def review(key,b,settings=execution(),rev=p.revision):
        return s.training.decide(cid,p.id,TrainingDecision(expected_revision=rev,request_key=key,action='authorize',budget=b,execution=settings))
    with pytest.raises(ValueError,match='gpu_budget_required'):review('no-gpu-time',budget())
    assert s.training.view(p.id).model_dump()==before
    with pytest.raises(Conflict,match='gpu_settings_revision_conflict'):review('stale-gpu',budget(),execution(revision=0))
    b=budget(wall=60,unit=20).model_copy(update={'max_gpu_seconds':60.})
    approved=review('review-execution',b)
    assert approved.plan.gpu_uuid==GPU and approved.plan.input_verification=='sha256_cached'
    assert approved.scope_digest!=p.scope_digest and approved.plan.snapshot_id==p.plan.snapshot_id
    assert approved.plan.inputs==p.plan.inputs and approved.plan.units==p.plan.units
    assert approved.attempt_window and not approved.attempts and approved.used_wall_seconds==0
    assert approved.attempt_window.approved_revision==approved.revision
    replay=review('review-execution',b);assert replay.attempt_window==approved.attempt_window
    with s.training.account.db() as db:
        revisions=[json.loads(x[0]) for x in db.execute('select document from training_plan_revisions where experiment_id=? order by revision',(p.id,))]
    assert len(revisions)==2 and revisions[0]['plan']['gpu_uuid'] is None and revisions[1]['actor']['kind']=='user'
    assert not r.calls


def test_agent_and_stale_client_cannot_silently_fall_back_to_cpu(fixture,environment,monkeypatch):
    s,r,v,cid,request,task,p,body,_=setup_plan(fixture,environment,units=1);selection(s,monkeypatch)
    with pytest.raises(ValueError,match='gpu_selection_mismatch'):
        s.training.prepare(v.project_id,cid,body,{'kind':'agent','turn_id':'turn_no_dispatch'})
    with pytest.raises(ValueError,match='gpu_selection_mismatch'):approve(s,cid,p)
    with pytest.raises(ValidationError):TrainingToolInput(turn_id='turn_a',grant='x',operation='prepare',execution=execution().model_dump())
    with pytest.raises(ValueError,match='execution_requires_review'):
        s.training.decide(cid,p.id,TrainingDecision(expected_revision=p.revision,request_key='silent-budget',action='budget',budget=budget(),execution=execution()))
    monkeypatch.setattr(s.training,'launch',lambda eid,pid,actor,revision:s.training.view(eid,pid))
    cpu=s.training.decide(cid,p.id,TrainingDecision(expected_revision=p.revision,request_key='explicit-cpu',action='authorize',budget=budget(),execution=execution(gpu=None)))
    assert cpu.plan.gpu_uuid is None and cpu.plan.input_verification=='sha256_cached'


def test_cached_inputs_are_reused_across_real_worker_repair_without_rereading_hashes(fixture,environment):
    script='''import json,os,pathlib
spec=json.load(open(os.environ['PATHOREASON_INPUT_MANIFEST']));out=pathlib.Path(os.environ['PATHOREASON_OUTPUT_DIR'])
assert pathlib.Path(spec['files'][0]['path']).read_bytes()==b'synthetic-feature'
if spec['parameters']['seed']==1:raise RuntimeError('repairable synthetic error')
(out/'checkpoint.json').write_text('{}');(out/'result.json').write_text('{}')
'''
    s,r,v,cid,request,task,p,body,op=setup_plan(fixture,environment,script,units=2)
    path=Path(v.workspace)/'feature.bin';path.write_bytes(b'synthetic-feature')
    raw=body.plan.model_dump();raw['input_verification']='sha256_cached';raw['inputs']=[{'id':'feature','path':str(path),'sha256':file_digest(path),'role':'development','subject_id':'synthetic','prior_test_exposures':0}]
    for u in raw['units']:u['input_ids']=['feature']
    body=body.model_copy(update={'experiment_id':p.id,'expected_revision':p.revision,'plan':TrainingPlan.model_validate(raw)})
    p=s.training.prepare(v.project_id,cid,body,{'kind':'fixture'})
    approve(s,cid,p,budget(wall=90,unit=20,attempts=3));failed=wait(s,p.id,v.project_id)
    assert failed.status=='failed' and len(failed.attempts)==2
    first=json.loads((s.data/'training/runs'/failed.run_id/'input-verification.json').read_text())
    assert first['mode']=='sha256_cached' and first['full_hash_reads']==0 and first['bytes_hashed']==0
    code=Path(task['code_path']);(code/'runner.py').write_text(script.replace("if spec['parameters']['seed']==1:","if False:"));commit(code)
    repaired=op('revise','repair',task_id=task['id'],expected_revision=1,reason='Synthetic repair')
    checked=op('check','check-repair',task_id=task['id'],expected_revision=2)
    snap=op('freeze','freeze-repair',task_id=task['id'],expected_revision=2,check_id=checked['id'])
    body=body.model_copy(update={'expected_revision':failed.revision,'plan':body.plan.model_copy(update={'snapshot_id':snap['id']})})
    ready=s.training.prepare(v.project_id,cid,body,{'kind':'fixture'});s.training.launch(p.id,v.project_id,{'kind':'fixture'},ready.revision)
    done=wait(s,p.id,v.project_id);assert done.status=='completed' and len(done.attempts)==3
    second=json.loads((s.data/'training/runs'/done.run_id/'input-verification.json').read_text())
    assert second['full_hash_reads']==0 and second['bytes_hashed']==0 and second['identity_cache_hits']==2
    assert done.attempts[:2]==failed.attempts and not r.calls


def test_persisted_cache_cannot_mask_changed_bytes_and_periodically_saves(tmp_path):
    cache=tmp_path/'cache.json';file=tmp_path/'feature';file.write_bytes(b'old')
    v=InputVerifier(cache);v.last_save=0;sha=v.verify(file);assert cache.exists()
    reused=InputVerifier(cache);assert reused.verify(file,sha)==sha and reused.hash_reads==0
    file.write_bytes(b'new')
    with pytest.raises(ValueError,match='training_input_changed'):InputVerifier(cache).verify(file,sha)
    strict=InputVerifier(cache,reuse=False);strict.verify(file);strict.verify(file);assert strict.hash_reads==2


def test_cache_checkpoint_does_not_rewrite_on_each_hit(tmp_path,monkeypatch):
    paths=[]
    for i in range(32):
        p=tmp_path/str(i);p.write_bytes(b'synthetic');paths.append(p)
    v=InputVerifier(tmp_path/'cache');saves=[];save=v.save
    def counted():saves.append(v.hash_reads);save()
    monkeypatch.setattr(v,'save',counted)
    for p in paths:v.verify(p)
    assert saves==[32]
    for _ in range(3):
        for p in paths:v.verify(p)
    assert saves==[32] and v.cache_hits==96
