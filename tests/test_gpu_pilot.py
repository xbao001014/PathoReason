"""Synthetic resource-gate evidence; never executes a research training unit."""
import copy
import csv
import json
from pathlib import Path
import pytest
from pathoreason.persistence import Conflict
from pathoreason.training_contracts import TrainingPlan, TrainingBudget, TrainingDecision, GpuPilotSpec, GpuExecutionProfile
from pathoreason.training_files import digest, file_digest
from pathoreason.training_gpu_pilot import prepare_pilot, freeze_pilot, require_pilot, context
from pathoreason.mil_gpu_pilot import fingerprint, verify_report
from pathoreason.gpu_pilot_data import choose_samples, validate_pilot_inputs
from test_p1_service import fixture
from test_training_executor import setup_plan, environment, approve
from test_training_attempt_windows import no_dispatch
from test_task_workspaces import commit

GPU='GPU-00000000-0000-0000-0000-000000000001'


def report_for(spec, unit, snapshot='a'*64):
    rows=[]
    for i in range(len(spec['profiles'])):
        for repeat in range(spec['repeats']):
            seconds=10. if i==0 else 5.
            rows.append(dict(profile_index=i,repeat=repeat,status='passed',seconds=seconds,
                measured_bags=spec['measured_steps'],bags_per_second=spec['measured_steps']/seconds,
                peak_allocated_bytes=100,peak_reserved_bytes=200,total_vram_bytes=1000,
                loss_relative_error=0.,gradient_relative_error=0.,finite_gradients=True,weight_update=True))
    return dict(schema='mil-gpu-pilot/1',status='passed',unit_id=unit['id'],snapshot_id=snapshot,gpu_uuid=GPU,
        spec_digest=fingerprint(spec),parameters_digest=fingerprint(unit['parameters']),sample_ids=unit['pilot_samples'],
        trials=rows,selected_index=1)


def spec_unit():
    spec=GpuPilotSpec(parent_experiment_id='exp_fixture',parent_plan_digest='b'*64,
        profiles=[GpuExecutionProfile(),GpuExecutionProfile(cpu_prefetch=2)]).model_dump()
    return spec,dict(id='unit_fixture',parameters={'lr':0.0002,'seed':42},pilot_samples=['small','middle','large','largest'])


def test_report_selects_repeated_speedup_and_preserves_parameters():
    spec,unit=spec_unit();report=report_for(spec,unit)
    assert verify_report(report,spec,unit,'a'*64,GPU)==spec['profiles'][1]
    for row in report['trials']:
        if row['profile_index']==1:row['seconds']=9.9;row['bags_per_second']=spec['measured_steps']/9.9
    report['selected_index']=0
    assert verify_report(report,spec,unit,'a'*64,GPU)==spec['profiles'][0]


@pytest.mark.parametrize('fault',['timeout','missing','nan','gradient','weight','headroom','snapshot','parameters','selection','duplicate'])
def test_bad_or_incomplete_report_cannot_freeze(fault):
    spec,unit=spec_unit();r=report_for(spec,unit)
    if fault=='timeout':r['trials'][0]['status']='running'
    if fault=='missing':r['trials']=r['trials'][:1]
    if fault=='nan':r['trials'][0]['seconds']=float('nan')
    if fault=='gradient':r['trials'][0]['gradient_relative_error']=0.2
    if fault=='weight':r['trials'][0]['weight_update']=False
    if fault=='headroom':r['trials'][0]['peak_reserved_bytes']=999
    if fault=='snapshot':r['snapshot_id']='c'*64
    if fault=='parameters':r['parameters_digest']='d'*64
    if fault=='selection':r['selected_index']=0
    if fault=='duplicate':r['trials'][1]=copy.deepcopy(r['trials'][0])
    with pytest.raises(ValueError):verify_report(r,spec,unit,'a'*64,GPU)


def test_oom_alternative_keeps_verified_baseline_but_oom_baseline_blocks():
    spec,unit=spec_unit();r=report_for(spec,unit)
    r['trials']=r['trials'][:2]+[dict(profile_index=1,repeat=0,status='oom',error='out_of_memory')]
    r['selected_index']=0
    assert verify_report(r,spec,unit,'a'*64,GPU)==spec['profiles'][0]
    r['trials'][0]['status']='oom'
    with pytest.raises(ValueError):verify_report(r,spec,unit,'a'*64,GPU)


def pilot_fixture(fixture,environment):
    s,_,project,cid,_,task,old,body,op=setup_plan(fixture,environment,units=1)
    code=Path(task['code_path'])
    for name in ['gpu_pilot_runner.py','mil_gpu_pilot.py','mil_unit_config.py']:(code/name).write_text('# synthetic hook; never run\n')
    (code/'gpu-pilot-capability.json').write_text('{}')
    commit(code);new=op('revise','pilot-hooks',task_id=task['id'],expected_revision=1,reason='Synthetic pilot hooks')
    check=op('check','pilot-check',task_id=task['id'],expected_revision=new['revision'])
    snap=op('freeze','pilot-snapshot',task_id=task['id'],expected_revision=new['revision'],check_id=check['id'])
    inputs=[];paths=[]
    for i in range(6):
        path=Path(project.workspace)/f'feature-{i}.pt';path.write_bytes(bytes([i])*(i+1));paths.append(str(path))
        inputs.append(dict(id=f'feature-{i}',path=str(path),sha256=file_digest(path),role='development',subject_id=f'subject-{i}'))
    csv_path=Path(project.workspace)/'arbitrary-split.csv'
    with csv_path.open('w',newline='') as stream:
        writer=csv.writer(stream);writer.writerow(['train_slide_path','train_label','val_slide_path','val_label'])
        for i in range(5):writer.writerow([paths[i],i%2,paths[5] if i==0 else '',1 if i==0 else ''])
    inputs.append(dict(id='explicit-partition',path=str(csv_path),sha256=file_digest(csv_path),role='development',subject_id='split'))
    raw=old.plan.model_dump();raw.update(snapshot_id=snap['id'],gpu_uuid=GPU,inputs=inputs)
    raw['units'][0].update(input_ids=[f['id'] for f in inputs],split_input_id='explicit-partition')
    parent=s.training.prepare(project.project_id,cid,body.model_copy(update={'experiment_id':old.id,'expected_revision':old.revision,'plan':TrainingPlan.model_validate(raw)}),{'kind':'engineering_fixture'})
    return s,project,cid,parent,body


def test_pilot_is_separate_train_only_draft_and_parent_cannot_launch(fixture,environment,monkeypatch):
    s,p,cid,parent,body=pilot_fixture(fixture,environment)
    assert not parent.approval_ready and parent.gpu_pilot_status['status']=='not_prepared'
    b=TrainingBudget(max_wall_seconds=60.,max_gpu_seconds=60.,max_unit_seconds=30.,max_attempts_per_unit=2)
    with pytest.raises(Conflict,match='gpu_pilot_required'):
        s.training.decide(cid,parent.id,TrainingDecision(action='authorize',expected_revision=parent.revision,request_key='blocked',budget=b))
    monkeypatch.setattr(s.training,'readiness',lambda:{'available':True})
    with pytest.raises(Conflict,match='gpu_pilot_required'):
        s.training.launch(parent.id,p.project_id,{'kind':'engineering_fixture'},parent.revision)
    child=prepare_pilot(s.training,p.project_id,cid,body.model_copy(update={'experiment_id':parent.id,'expected_revision':parent.revision}),{'kind':'engineering_fixture'})
    assert all(p.precision=='fp32' for p in child.plan.gpu_pilot.profiles)
    assert child.id!=parent.id and child.plan.purpose=='gpu_pilot' and not child.authorized and child.budget is None
    raw=child.plan.model_dump();validate_pilot_inputs(raw)
    assert 'feature-4' in raw['units'][0]['pilot_samples'] and 'feature-5' not in {f['id'] for f in raw['inputs']}
    assert raw['units'][0]['parameters']==parent.plan.units[0].parameters
    raw['units'][0]['pilot_samples']=['feature-5','feature-0']
    raw['units'][0]['input_ids']=['explicit-partition','feature-5','feature-0']
    raw['inputs'].append(next(f.model_dump() for f in parent.plan.inputs if f.id=='feature-5'))
    with pytest.raises(ValueError,match='outside_training'):validate_pilot_inputs(raw)
    parent=s.training.view(parent.id)
    with pytest.raises(Conflict,match='not_completed'):freeze_pilot(s.training,p.project_id,cid,body.model_copy(update={'experiment_id':parent.id,'expected_revision':parent.revision}),{})
    assert not s.training.view(parent.id).attempts and not s.training.view(child.id).attempts


def handoff_pilot(s,p,cid,experiments):
    dest=s.new_conversation(p.project_id,'Synthetic loop handoff')['id']
    doc=dict(id='loop_pilot_handoff',project_id=p.project_id,conversation_id=dest,
             state='active',max_seconds=60.,charged_seconds=0.,active_since=None)
    with s.store.connect(True) as db:
        db.execute('INSERT INTO innovation_loops VALUES(?,?,?,?)',(doc['id'],p.project_id,dest,json.dumps(doc)))
        db.execute('INSERT INTO innovation_loop_aliases VALUES(?,?)',(cid,doc['id']))
        for eid in experiments:
            db.execute('INSERT INTO innovation_loop_experiments VALUES(?,?,?,?)',(eid,doc['id'],'round_synthetic','{}'))
    return dest


@pytest.mark.parametrize('handoff',[False,True])
def test_verified_reports_freeze_before_formal_approval_and_changes_invalidate(fixture,environment,monkeypatch,handoff):
    s,p,cid,parent,body=pilot_fixture(fixture,environment);no_dispatch(s,monkeypatch)
    child=prepare_pilot(s.training,p.project_id,cid,body.model_copy(update={'experiment_id':parent.id,'expected_revision':parent.revision}),{})
    b=TrainingBudget(max_wall_seconds=60.,max_gpu_seconds=60.,max_unit_seconds=30.,max_attempts_per_unit=2)
    approved=approve(s,cid,child,b)
    with s.training.account.db() as db:
        d=s.training.account.get(db,child.id);d.update(status='running',run_id='synthetic-pilot');s.training.account.save(db,d)
    unit=child.plan.units[0].model_dump();out=s.data/'synthetic-pilot-report';out.mkdir()
    r=report_for(child.plan.gpu_pilot.model_dump(),unit,child.plan.snapshot_id)
    (out/'gpu-pilot.json').write_text(json.dumps(r))
    attempt=s.training.account.begin(child.id,'synthetic-pilot',unit,str(out))
    s.training.account.finish(child.id,attempt['id'],1.,'completed',files={'gpu-pilot.json':file_digest(out/'gpu-pilot.json')})
    s.training.account.state(child.id,'synthetic-pilot','completed')
    parent=s.training.view(parent.id)
    original_cid=cid
    if handoff:
        cid=handoff_pilot(s,p,cid,[parent.id,child.id])
        # Repeated prepare reuses the completed pilot after a host-recorded handoff.
        reused=prepare_pilot(s.training,p.project_id,cid,body.model_copy(update={'experiment_id':parent.id,'expected_revision':parent.revision}),{})
        assert reused.id==child.id and reused.status=='completed'
    # An otherwise accepted legacy report cannot freeze unqualified precision.
    before=s.training.account.view(parent.id)
    report_path=out/'gpu-pilot.json';report_bytes=report_path.read_bytes()
    report_path.write_bytes(report_bytes+b' ')
    with pytest.raises(Conflict,match='report_changed'):
        freeze_pilot(s.training,p.project_id,cid,body.model_copy(update={'experiment_id':parent.id,'expected_revision':parent.revision}),{})
    assert s.training.account.view(parent.id)==before
    report_path.write_bytes(report_bytes)
    with monkeypatch.context() as patch:
        patch.setattr('pathoreason.mil_gpu_pilot.verify_report',lambda *args:{'precision':'bf16','cpu_prefetch':0,'gpu_prefetch':0})
        with pytest.raises(Conflict,match='precision_stability_review_required'):
            freeze_pilot(s.training,p.project_id,cid,body.model_copy(update={'experiment_id':parent.id,'expected_revision':parent.revision}),{})
    assert s.training.account.view(parent.id)==before
    frozen=freeze_pilot(s.training,p.project_id,cid,body.model_copy(update={'experiment_id':parent.id,'expected_revision':parent.revision}),{'kind':'engineering_fixture'})
    assert frozen.approval_ready and frozen.gpu_pilot_status['ready']
    assert not frozen.authorized and frozen.budget is None and not frozen.attempts
    assert frozen.plan.units==parent.plan.units and frozen.plan.inputs==parent.plan.inputs
    assert frozen.plan.execution_profiles['unit_0'].cpu_prefetch==2
    assert frozen.conversation_id==original_cid
    assert frozen.gpu_pilot_status['measurements']['unit_0']['speedup']==2.
    raw=s.training.account.view(frozen.id);require_pilot(raw)
    raw['plan']['snapshot_id']='f'*64
    with pytest.raises(Conflict,match='stale'):require_pilot(raw)
    raw=s.training.account.view(frozen.id);raw['plan']['execution_profiles']['unit_0']['precision']='bf16'
    with pytest.raises(Conflict,match='stale'):require_pilot(raw)
    formal=approve(s,original_cid,frozen,b,key='formal-approval')
    assert formal.authorized and formal.budget==b and not formal.attempts
    raw=s.training.account.view(formal.id);raw['plan']['snapshot_id']='f'*64
    require_pilot(raw)  # Source-only repair may reuse already approved profiles.
    from pathoreason.training_gpu_pilot import required_state
    assert required_state(raw)['measurement_reused_after_technical_repair']
    raw['plan']['environment_id']='c'*64
    with pytest.raises(Conflict,match='stale'):require_pilot(raw)


@pytest.mark.parametrize('fault',['unbound','missing_alias','wrong_destination','wrong_project','paused','expired'])
def test_pilot_handoff_does_not_grant_unrelated_or_stopped_access(fixture,environment,fault):
    from pathoreason.training_gpu_pilot import require_conversation
    s,p,cid,parent,body=pilot_fixture(fixture,environment)
    dest=handoff_pilot(s,p,cid,[parent.id]);pid=p.project_id
    with s.store.connect(True) as db:
        if fault=='unbound':db.execute('DELETE FROM innovation_loop_experiments WHERE experiment_id=?',(parent.id,))
        if fault=='missing_alias':db.execute('DELETE FROM innovation_loop_aliases WHERE conversation_id=?',(cid,))
        if fault=='wrong_destination':dest='conv_unrelated'
        if fault=='wrong_project':pid='prj_unrelated'
        if fault in ('paused','expired'):
            doc=json.loads(db.execute('SELECT document FROM innovation_loops WHERE id=?',('loop_pilot_handoff',)).fetchone()[0])
            if fault=='paused':doc['state']='paused'
            else:doc['charged_seconds']=doc['max_seconds']
            db.execute('UPDATE innovation_loops SET document=? WHERE id=?',(json.dumps(doc),doc['id']))
        before=s.training.account.get(db,parent.id)
        with pytest.raises(Conflict):require_conversation(s.training,db,before,pid,dest)
        assert s.training.account.get(db,parent.id)==before


def test_cpu_to_gpu_review_cannot_bypass_capability_gate():
    raw={'plan':{'gpu_uuid':GPU,'purpose':'formal'},'input_preflight':{'gpu_pilot_capable':True}}
    with pytest.raises(Conflict,match='not_prepared'):require_pilot(raw)


def test_template_pins_the_same_helper_and_formal_profile_consumer():
    root=Path(__file__).resolve().parents[1];payload=root/'templates/mil-classification/1.0.6/payload'
    for name in ['mil_gpu_pilot.py','mil_unit_config.py','gpu_pilot_runner.py']:
        assert (payload/name).read_bytes()==(root/'src/pathoreason'/name).read_bytes()
    formal=(payload/'train_unit.py').read_text()
    assert 'execution_loader(train, profile, device)' in formal and 'with precision_context(' in formal
    assert 'gpu_pilot_frozen_profile_required' in formal


def test_resource_pilot_cannot_substitute_for_formal_stage_evidence(fixture):
    from types import SimpleNamespace
    from test_p5_entry import study,formal_runtime
    from pathoreason.stages import StageHandoff
    s,_,_,runtime=fixture;formal_runtime(runtime);project=study(s)
    cid=s.store.conversations(project.project_id)[0]['id']
    with s.store.connect(True) as db:
        workflow=s.stages.get(db,project.project_id);workflow['stage_id']='baseline';s.stages.save(db,workflow,'synthetic_stage')
        experiment={'id':'exp_resource_fixture','status':'completed','plan':{'purpose':'gpu_pilot'}}
        db.execute('INSERT INTO training_experiments VALUES(?,?,?)',(experiment['id'],project.project_id,json.dumps(experiment)))
        attempt={'status':'completed','run_id':'run_resource_fixture'}
        db.execute('INSERT INTO training_attempts VALUES(?,?,?,?)',('attempt_resource_fixture',experiment['id'],'unit_fixture',json.dumps(attempt)))
        handoff=StageHandoff(stage_id='baseline',workflow_revision=workflow['revision'],summary='Synthetic evidence',limitations=['No scientific validation'],next_action='Await actual formal results',training_run_ids=['run_resource_fixture'])
        body=SimpleNamespace(stage_handoff=handoff,outcome='completed',answer_only=False,evidence=SimpleNamespace(artifact_ids=[],files=['synthetic.txt']))
        row={'project_id':project.project_id,'conversation_id':cid}
        with pytest.raises(Conflict,match='stage_completed_run_required'):s.stages.validate(db,row,body)
        for plan in [{'purpose':'formal'},{}]:
            experiment['plan']=plan;db.execute('UPDATE training_experiments SET document=? WHERE id=?',(json.dumps(experiment),experiment['id']))
            s.stages.validate(db,row,body)


def test_legacy_reduced_precision_measurement_does_not_qualify_new_formal_launch():
    from pathoreason.training_gpu_pilot import context,required_state,require_pilot
    plan={'task_id':'task_one','snapshot_id':'a'*64,'environment_id':'b'*64,'gpu_uuid':GPU,
          'memory_gib':16,'inputs':[],'units':[],'execution_profiles':{'fit_one':{'precision':'bf16','cpu_prefetch':2,'gpu_prefetch':1}}}
    document={'plan':plan,'gpu_pilot_requirement':{'status':'frozen','context':context(plan),'profiles_digest':digest(plan['execution_profiles'])}}
    before=copy.deepcopy(document)
    assert required_state(document)['status']=='precision_review_required'
    with pytest.raises(Conflict,match='precision_review_required'):require_pilot(document)
    assert document==before  # historical plans/approval evidence are not rewritten
    plan['execution_profiles']['fit_one']['precision']='fp32'
    document['gpu_pilot_requirement']['profiles_digest']=digest(plan['execution_profiles'])
    require_pilot(document)


def approved_measurement_document():
    """A historical approval and frozen measurement, followed by a code repair."""
    approved={'task_id':'task_synthetic','snapshot_id':'a'*64,'environment_id':'b'*64,
        'gpu_uuid':GPU,'memory_gib':16,'inputs':[],'units':[],
        'execution_profiles':{'fit_synthetic':{'precision':'fp32','cpu_prefetch':2,'gpu_prefetch':0}}}
    plan=copy.deepcopy(approved);plan['snapshot_id']='c'*64
    return {'plan':plan,'approved_plan':approved,'scope_digest':'d'*64,'approved_scope':'d'*64,
        'authorized':False,'status':'draft','gpu_pilot_requirement':{'status':'frozen',
            'context':context(approved),'profiles_digest':digest(approved['execution_profiles'])}}


@pytest.mark.parametrize('status',['draft','stopped','budget_exhausted','cancelled'])
def test_measurement_survives_execution_authorization_changes_without_mutation(status):
    from pathoreason.training_gpu_pilot import required_state
    doc=approved_measurement_document();doc['status']=status;before=copy.deepcopy(doc)
    require_pilot(doc)
    state=required_state(doc)
    assert state['status']=='frozen' and state['measurement_reused_after_technical_repair']
    assert doc==before and not doc['authorized']


@pytest.mark.parametrize('fault',['no_approval','scope','environment','gpu','profiles','unapproved_profiles','proof','pending','precision'])
def test_measurement_reuse_still_requires_matching_approval_and_resource_evidence(fault):
    doc=approved_measurement_document();plan=doc['plan'];policy=doc['gpu_pilot_requirement']
    if fault=='no_approval':doc.pop('approved_scope');doc.pop('scope_digest')
    if fault=='scope':doc['scope_digest']='e'*64
    if fault=='environment':plan['environment_id']='f'*64
    if fault=='gpu':plan['gpu_uuid']='GPU-00000000-0000-0000-0000-000000000002'
    if fault in ('profiles','unapproved_profiles'):
        plan['execution_profiles']['fit_synthetic']['cpu_prefetch']=4
        if fault=='unapproved_profiles':policy['profiles_digest']=digest(plan['execution_profiles'])
    if fault=='proof':policy['profiles_digest']='0'*64
    if fault=='pending':policy['status']='pending'
    if fault=='precision':
        plan['execution_profiles']['fit_synthetic']['precision']='bf16'
        doc['approved_plan']['execution_profiles']=copy.deepcopy(plan['execution_profiles'])
        policy['profiles_digest']=digest(plan['execution_profiles'])
    before=copy.deepcopy(doc)
    with pytest.raises(Conflict,match='training_gpu_pilot_required'):require_pilot(doc)
    assert doc==before


def test_holdout_review_keeps_pilot_valid_and_requires_a_new_user_decision(fixture,environment,monkeypatch):
    from test_gpu_pilot_mixed import mixed_parent
    from pathoreason.training_gpu_pilot import required_state
    s,p,cid,parent,body=mixed_parent(fixture,environment)
    real_launch=s.training.launch;no_dispatch(s,monkeypatch)
    actor={'kind':'engineering_fixture'}
    child=prepare_pilot(s.training,p.project_id,cid,body.model_copy(update={'experiment_id':parent.id,'expected_revision':parent.revision}),actor)
    b=TrainingBudget(max_wall_seconds=60.,max_gpu_seconds=60.,max_unit_seconds=30.,max_attempts_per_unit=2)
    approve(s,cid,child,b,key='pilot-review')
    with s.training.account.db() as db:
        raw=s.training.account.get(db,child.id);raw.update(status='running',run_id='synthetic-resource');s.training.account.save(db,raw)
    unit=child.plan.units[0].model_dump();out=s.data/'resource-proof';out.mkdir()
    (out/'gpu-pilot.json').write_text(json.dumps(report_for(child.plan.gpu_pilot.model_dump(),unit,child.plan.snapshot_id)))
    a=s.training.account.begin(child.id,'synthetic-resource',unit,str(out))
    s.training.account.finish(child.id,a['id'],1.,'completed',files={'gpu-pilot.json':file_digest(out/'gpu-pilot.json')})
    s.training.account.state(child.id,'synthetic-resource','completed')
    parent=s.training.view(parent.id)
    frozen=freeze_pilot(s.training,p.project_id,cid,body.model_copy(update={'experiment_id':parent.id,'expected_revision':parent.revision}),actor)
    formal=approve(s,cid,frozen,b,key='formal-review')
    with s.training.account.db() as db:
        raw=s.training.account.get(db,formal.id);raw.update(status='running',run_id='synthetic-formal');s.training.account.save(db,raw)
    fit,evaluate=[u.model_dump() for u in formal.plan.units]
    fit_attempt=s.training.account.begin(formal.id,'synthetic-formal',fit,str(s.data/'synthetic-fit'))
    s.training.account.finish(formal.id,fit_attempt['id'],1.,'completed')
    failed_out=s.data/'failed-before-read';failed_out.mkdir()
    (failed_out/'worker.log').write_text('Synthetic import error before any input read\n')
    (failed_out/'isolation.json').write_text('{"synthetic":true}')
    attempt=s.training.account.begin(formal.id,'synthetic-formal',evaluate,str(failed_out))
    launch={'entrypoint_sha256':'1'*64,'input_manifest':{'sha256':'2'*64}}
    s.training.account.record_launch(formal.id,attempt['id'],launch)
    s.training.account.finish(formal.id,attempt['id'],1.,'failed')
    s.training.account.state(formal.id,'synthetic-formal','failed','synthetic_import_error')
    task=s.task_code.workspaces.get(p.project_id,formal.plan.task_id);code=Path(task['code_path'])
    (code/'runner.py').write_text((code/'runner.py').read_text()+'\n# isolated technical import repair\n');commit(code)
    def taskop(operation,key,**fields):
        return s.task_code.workspaces.act(p.project_id,{'operation':operation,'idempotency_key':key,
            'task_id':task['id'],**fields},actor)
    rev=taskop('revise','repair-revision',expected_revision=task['revision'],reason='Synthetic technical repair')
    check=taskop('check','repair-check',expected_revision=rev['revision'])
    snapshot=taskop('freeze','repair-freeze',expected_revision=rev['revision'],check_id=check['id'])
    old=s.training.view(formal.id)
    repaired=s.training.repair(p.project_id,cid,body.model_copy(update={'experiment_id':old.id,
        'expected_revision':old.revision,'snapshot_id':snapshot['id'],'reason':'Synthetic import repair','plan':None}),actor)
    evidence={'attestation':'failed_before_sealed_input_read','failed_launch_digest':digest(launch),
        'failed_snapshot_id':formal.plan.snapshot_id,'failed_entrypoint_sha256':'1'*64,
        'failed_manifest_sha256':'2'*64,'failed_log_sha256':file_digest(failed_out/'worker.log'),
        'failed_isolation_sha256':file_digest(failed_out/'isolation.json'),'recovery_snapshot_id':snapshot['id']}
    review=s.training.account.record_holdout_retry(formal.id,repaired.revision,attempt['id'],evidence,
        'synthetic-reviewer','The isolated failure happens before any sealed feature read.')
    raw=s.training.account.view(formal.id);before=copy.deepcopy(raw)
    assert raw['plan']['snapshot_id']!=formal.plan.snapshot_id
    assert required_state(raw)['measurement_reused_after_technical_repair']
    waiting=s.training.view(formal.id)
    assert waiting.approval_ready and waiting.gpu_pilot_status['ready']
    assert waiting.status=='draft' and not waiting.authorized
    monkeypatch.setattr(s.training,'readiness',lambda:{'available':True})
    with pytest.raises(Conflict,match='training_user_budget_and_launch_decision_required'):
        real_launch(waiting.id,p.project_id,actor,waiting.revision)
    assert s.training.account.view(formal.id)==before
    renewed=approve(s,cid,waiting,b,key='explicit-user-retry-review')
    assert renewed.authorized and renewed.budget==b and renewed.attempts==waiting.attempts
    raw=s.training.account.view(formal.id)
    assert raw['plan_digest']==before['plan_digest'] and raw['plan']==before['plan']
    assert raw['holdout_retry_reviews'][evaluate['id']]==review
    assert len(raw['attempts'])==2 and raw['attempts'][0]['status']=='completed'
    assert raw['used_wall_seconds']==waiting.used_wall_seconds
