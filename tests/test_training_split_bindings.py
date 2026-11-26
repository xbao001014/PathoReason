"""Input-resolution regressions only: these tests never start a worker."""
import copy
import json
from pathlib import Path
from types import SimpleNamespace
import pytest
from pathoreason.training_bindings import resolve_split_input, preflight_bindings
from pathoreason.training_contracts import TrainingPlan, TrainingDecision
from pathoreason.training_files import file_digest, digest
from pathoreason.training_service import plan_scope
from test_p1_service import fixture
from test_training_executor import environment, setup_plan, approve, budget
from test_training_inputs import with_csv


@pytest.mark.parametrize('identity',['foldcsv-0','holdoutcsv-0','arbitrary-partition'])
def test_explicit_resolver_has_no_naming_or_fold_dependency(identity):
    record={'id':identity,'path':'/synthetic/trainval.csv','role':'development'}
    assert resolve_split_input({'files':[record],'split_input_id':identity,'phase':'fit'})==record
    with pytest.raises(ValueError,match='not_bound'):
        resolve_split_input({'files':[record],'split_input_id':identity+'-other'})
    with pytest.raises(ValueError,match='required'):resolve_split_input({'files':[record]})


def test_legacy_cv_selector_is_rejected_before_review_and_no_task_execution(tmp_path):
    # Reproduce the colorectal CV -> holdout failure without patient records.
    (tmp_path/'unit.py').write_text('csv_record=next(f for f in files if str(f.get("id", "")).startswith(f"foldcsv-{fold}"))\nraise RuntimeError("MUST NOT EXECUTE")\n')
    plan={'snapshot_id':'f'*64,'inputs':[], 'units':[{'id':'holdout','entrypoint':'unit.py','input_ids':[]}]}
    with pytest.raises(ValueError,match='input_id_prefix_selector'):preflight_bindings(plan,tmp_path)


def test_prepare_freezes_binding_and_rejects_bad_revisions_before_confirmation(fixture,environment):
    s,v,cid,old,body,plan,feature=with_csv(fixture,environment)
    # Use an ordinary CSV with no external references in this bounded test.
    csv=Path(plan['inputs'][0]['path']);csv.write_text('patient,split\nsynthetic,train\n')
    plan['inputs'][0]['sha256']=file_digest(csv)
    plan['units'][0]['split_input_id']='csv'
    prepared=s.training.prepare(v.project_id,cid,body.model_copy(update={
        'experiment_id':old.id,'expected_revision':old.revision,'plan':TrainingPlan.model_validate(plan)}),{'kind':'fixture'})
    assert prepared.input_preflight['status']=='passed'
    assert prepared.input_preflight['snapshot_id']==prepared.plan.snapshot_id
    assert prepared.input_preflight['plan_digest']==prepared.plan_digest
    assert prepared.input_preflight['units'][0]['split_input_id']=='csv'
    assert not prepared.authorized and not prepared.attempts
    before=s.training.view(old.id).model_dump()
    csv.write_text('patient,split\nsynthetic,val\n')
    with pytest.raises(ValueError,match='digest_changed'):
        s.training.decide(cid,old.id,TrainingDecision(action='authorize',request_key='changed-before-review',expected_revision=prepared.revision,budget=budget()))
    assert s.training.view(old.id).model_dump()==before


def test_same_scope_binding_repair_retains_authority_but_cv_to_holdout_does_not(fixture,environment,monkeypatch):
    s,v,cid,old,body,plan,feature=with_csv(fixture,environment)
    csv=Path(plan['inputs'][0]['path']);csv.write_text('patient,split\nsynthetic,train\n');plan['inputs'][0]['sha256']=file_digest(csv)
    prepare=lambda current,p:s.training.prepare(v.project_id,cid,body.model_copy(update={
        'experiment_id':old.id,'expected_revision':current.revision,'plan':TrainingPlan.model_validate(p)}),{'kind':'fixture'})
    first=prepare(old,plan)
    monkeypatch.setattr(s.training,'launch',lambda eid,pid,actor,revision:s.training.view(eid,pid))
    approved=approve(s,cid,first,budget())
    bound=copy.deepcopy(plan);bound['units'][0]['split_input_id']='csv'
    assert plan_scope(plan)==plan_scope(bound)
    repaired=prepare(approved,bound)
    assert repaired.authorized and repaired.status=='ready'
    assert repaired.budget==approved.budget and repaired.attempt_window==approved.attempt_window
    assert repaired.used_wall_seconds==approved.used_wall_seconds==0
    changed=copy.deepcopy(bound);changed['protocol']='User requests holdout 8:2 instead of five-fold CV'
    pending=prepare(repaired,changed)
    assert not pending.authorized and pending.status=='draft'
    assert pending.budget==approved.budget and pending.attempt_window==approved.attempt_window
    assert not pending.attempts and not fixture[3].calls


def test_selecting_another_csv_changes_scope_and_requires_unit_membership():
    base={'task_id':'task_fixture','protocol':'fixed','evaluation':'development_only',
          'gpu_uuid':None,'memory_gib':16,'inputs':[{'id':'a','path':'/a.csv'},{'id':'b','path':'/b.csv'}],
          'units':[{'id':'u','label':'u','phase':'fit','input_ids':['a','b'],'parameters':{},'args':[],
                    'output_files':['x'],'depends_on':[],'split_input_id':'a'}]}
    other=copy.deepcopy(base);other['units'][0]['split_input_id']='b'
    assert plan_scope(base)!=plan_scope(other)


def test_launch_binds_checked_snapshot_without_spawning(fixture,environment,monkeypatch):
    s,r,v,cid,_,task,old,body,_=setup_plan(fixture,environment,units=1)
    real_launch=s.training.launch
    monkeypatch.setattr(s.training,'launch',lambda eid,pid,actor,revision:s.training.view(eid,pid))
    approved=approve(s,cid,old)
    spawned=[]
    monkeypatch.setattr('pathoreason.training_service.subprocess',SimpleNamespace(Popen=lambda *a,**kw:spawned.append(a),DEVNULL=-3,STDOUT=-2))
    queued=real_launch(old.id,v.project_id,{'kind':'fixture'},approved.revision)
    request=json.loads((s.data/'training/runs'/queued.run_id/'request.json').read_text())
    assert len(spawned)==1  # Intercepted; no child process or training started.
    assert request['plan_digest']==approved.plan_digest==digest(request['plan'])
    assert request['input_preflight']==approved.input_preflight
    assert request['snapshot']['id']==approved.plan.snapshot_id
    assert not s.training.view(old.id).attempts


def test_launch_rejects_frozen_source_drift_before_queue(fixture,environment,monkeypatch):
    from pathoreason.persistence import Conflict
    s,r,v,cid,_,task,old,body,_=setup_plan(fixture,environment,units=1)
    real_launch=s.training.launch
    monkeypatch.setattr(s.training,'launch',lambda eid,pid,actor,revision:s.training.view(eid,pid))
    approved=approve(s,cid,old)
    snapshot=s.task_code.workspaces.verify_snapshot(task,approved.plan.snapshot_id)
    file=Path(snapshot['path'])/'code/runner.py';file.chmod(0o600)
    file.write_text(file.read_text()+'\n# synthetic drift\n')
    with pytest.raises(Conflict,match='snapshot_bytes_changed'):
        real_launch(old.id,v.project_id,{'kind':'fixture'},approved.revision)
    current=s.training.view(old.id)
    assert current.run_id is None and not current.attempts and current.revision==approved.revision


def test_resolver_entry_requires_explicit_registered_binding_before_review(tmp_path):
    (tmp_path/'unit.py').write_text('record = resolve_split_input(manifest)\n')
    plan={'snapshot_id':'a'*64,'inputs':[{'id':'holdout','path':'/data/split.csv','role':'development','sha256':'b'*64}],
          'units':[{'id':'fit','entrypoint':'unit.py','input_ids':['holdout'],'phase':'fit'}]}
    with pytest.raises(ValueError,match='required'):preflight_bindings(plan,tmp_path)
    plan['units'][0]['split_input_id']='holdout'
    assert preflight_bindings(plan,tmp_path)['units'][0]['split_input_id']=='holdout'
    plan['inputs'][0]['role']='sealed'
    with pytest.raises(ValueError,match='sealed_in_fit'):preflight_bindings(plan,tmp_path)
