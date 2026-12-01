"""Independent, user-approved resource pilots and fail-closed formal admission."""
import json
import statistics
from pathlib import Path
from .training_contracts import TrainingPlan,TrainingBudget,GpuPilotSpec,GpuExecutionProfile
from .training_files import digest,file_digest
from .gpu_pilot_data import choose_samples
from .persistence import Conflict


def context(plan):
    return digest({k:plan[k] for k in ['task_id','snapshot_id','environment_id','gpu_uuid','memory_gib','inputs','units']})


def required_state(doc):
    policy=doc.get('gpu_pilot_requirement')
    if not policy and doc['plan'].get('gpu_uuid') and doc['plan'].get('purpose','formal')=='formal' and (doc.get('input_preflight') or {}).get('gpu_pilot_capable'):
        policy={'status':'not_prepared'}
    if not policy:return None
    state={'required':True,'pilot_experiment_id':policy.get('pilot_experiment_id'),'status':policy.get('status','not_prepared')}
    if state['status']=='frozen':
        profiles=doc['plan'].get('execution_profiles')
        exact=policy.get('context')==context({**doc['plan'],'execution_profiles':None})
        approved=doc.get('approved_plan') or {}
        # Resource evidence survives a same-scope repair while execution awaits
        # a fresh decision (for example, a reviewed sealed-test retry). Admission
        # still checks current authority, budget, stops and holdout review.
        repaired=(bool(doc.get('approved_scope')) and doc['approved_scope']==doc.get('scope_digest')
                  and approved.get('execution_profiles')==profiles and approved.get('gpu_uuid')==doc['plan']['gpu_uuid']
                  and approved.get('environment_id')==doc['plan']['environment_id'])
        if not profiles or policy.get('profiles_digest')!=digest(profiles) or not (exact or repaired):state['status']='stale'
        if state['status']=='frozen' and any(p.get('precision')!='fp32' for p in (profiles or {}).values()):
            state['status']='precision_review_required'
        state['measurements']=policy.get('measurements',{})
        state['measurement_reused_after_technical_repair']=not exact and bool(repaired)
    return state


def require_pilot(doc):
    state=required_state(doc)
    if state and state['status']!='frozen':raise Conflict('training_gpu_pilot_required:'+state['status'])


def pilot_status(training,doc):
    state=required_state(doc)
    if state is None:return None
    if state['status']=='pending' and state['pilot_experiment_id']:
        with training.account.db() as db:
            pilot=training.account.get(db,state['pilot_experiment_id'],doc['project_id'])
        state['status']='awaiting_freeze' if pilot['status']=='completed' else pilot['status']
    return {**state,'ready':state['status']=='frozen'}


def require_conversation(training,db,experiment,pid,cid):
    """A host-recorded loop handoff preserves bound experiments, not broad access."""
    if experiment['project_id']!=pid:raise Conflict('gpu_pilot_conversation_mismatch')
    if experiment['conversation_id']==cid:return
    row=db.execute('''SELECT e.loop_id FROM innovation_loop_experiments e
        JOIN innovation_loops l ON l.id=e.loop_id
        JOIN innovation_loop_aliases a ON a.loop_id=l.id
        WHERE e.experiment_id=? AND l.project_id=? AND l.conversation_id=?
        AND a.conversation_id=?''',(experiment['id'],pid,cid,experiment['conversation_id'])).fetchone()
    if not row:raise Conflict('gpu_pilot_conversation_mismatch')
    training.s.loops.ledger.require_active(db,row[0])


def prepare_pilot(training,pid,cid,body,actor):
    with training.account.db() as db:
        parent=training.account.get(db,body.experiment_id,pid)
        require_conversation(training,db,parent,pid,cid)
        if parent['revision']!=body.expected_revision:raise Conflict('training_revision_conflict')
        if parent['status']!='draft' or parent['authorized']:raise Conflict('gpu_pilot_requires_unapproved_formal_plan')
        existing=parent.get('gpu_pilot_requirement') or {}
        existing_id=existing.get('pilot_experiment_id') if existing.get('status')=='pending' and existing.get('parent_plan_digest')==parent['plan_digest'] else None
    if existing_id:return training.view(existing_id,pid)
    plan=parent['plan']
    if plan.get('purpose','formal')!='formal' or not plan['gpu_uuid']:raise ValueError('gpu_pilot_formal_cuda_required')
    task=training.s.task_code.workspaces.get(pid,plan['task_id']);snapshot=training.s.task_code.workspaces.verify_snapshot(task,plan['snapshot_id'])
    for name in ['gpu_pilot_runner.py','mil_gpu_pilot.py','mil_unit_config.py']:
        if name not in snapshot['code']['files']:raise ValueError('gpu_pilot_hook_missing:'+name)
    # Numerical agreement at initialization is not multi-epoch stability.
    profiles=[{}, {'cpu_prefetch':2}, {'cpu_prefetch':2,'gpu_prefetch':1}]
    spec=GpuPilotSpec(parent_experiment_id=parent['id'],parent_plan_digest=parent['plan_digest'],
                      profiles=[GpuExecutionProfile(**p) for p in profiles])
    raw=json.loads(json.dumps(plan));raw.update(title='GPU性能预实验 · '+plan['title'][:135],purpose='gpu_pilot',
        evaluation='development_only',gpu_pilot=spec.model_dump(),execution_profiles=None,
        protocol='只读取所登记的训练子样本，独立模型/优化器试跑；不执行正式epoch，不读取验证/测试特征。比较吞吐、显存和数值差异后冻结执行配置。')
    files={f['id']:f for f in raw['inputs']};needed=set()
    # A formal plan can contain fit and sealed-test evaluate units. The pilot
    # only measures fit units and leaves the parent's full matrix untouched.
    fit_units=[u for u in raw['units'] if u.get('phase')=='fit']
    if not fit_units:raise ValueError('gpu_pilot_fit_required')
    raw['units']=fit_units
    for unit in raw['units']:
        samples=choose_samples(raw['inputs'],unit['split_input_id'],spec.sample_bags)
        unit.update(entrypoint='gpu_pilot_runner.py',output_files=['gpu-pilot.json'],
                    pilot_samples=samples,input_ids=[unit['split_input_id'],*samples],depends_on=[],args=['{device}'])
        needed.update(unit['input_ids'])
    raw['inputs']=[f for f in raw['inputs'] if f['id'] in needed]
    raw['proposed_budget']=TrainingBudget(max_wall_seconds=3600.,max_gpu_seconds=2400.,max_unit_seconds=300.,max_attempts_per_unit=2).model_dump()
    result=training.prepare(pid,cid,body.model_copy(update={'plan':TrainingPlan.model_validate(raw),'experiment_id':None,'expected_revision':None}),actor)
    with training.account.db() as db:
        child=training.account.get(db,result.id,pid)
        if not child.get('prepared_turn_id') and parent.get('prepared_turn_id'):
            child.update(prepared_turn_id=parent['prepared_turn_id'],goal_id=parent.get('goal_id'))
            training.account.save(db,child)
        current=training.account.get(db,parent['id'],pid)
        if current['revision']!=parent['revision']:raise Conflict('training_revision_conflict')
        current.update(gpu_pilot_requirement={'required':True,'status':'pending','pilot_experiment_id':result.id,
            'parent_plan_digest':parent['plan_digest']},revision=current['revision']+1)
        training.account.save(db,current)
        training.account.event(db,parent['id'],'gpu_pilot_prepared',actor=actor,pilot_experiment_id=result.id)
    return result


def freeze_pilot(training,pid,cid,body,actor):
    with training.account.db() as db:
        parent=training.account.get(db,body.experiment_id,pid)
        if parent['revision']!=body.expected_revision:raise Conflict('training_revision_conflict')
        if parent['status']!='draft' or parent['authorized']:raise Conflict('gpu_pilot_freeze_requires_draft')
        policy=parent.get('gpu_pilot_requirement') or {}
        pilot=training.account.get(db,policy.get('pilot_experiment_id'),pid)
        if pilot['status']!='completed':raise Conflict('gpu_pilot_not_completed')
        spec=pilot['plan']['gpu_pilot']
        if spec['parent_experiment_id']!=parent['id'] or spec['parent_plan_digest']!=parent['plan_digest']:raise Conflict('gpu_pilot_parent_changed')
        require_conversation(training,db,parent,pid,cid)
        require_conversation(training,db,pilot,pid,cid)
        for key in ['task_id','snapshot_id','environment_id','gpu_uuid','memory_gib']:
            if pilot['plan'][key]!=parent['plan'][key]:raise Conflict('gpu_pilot_execution_context_changed')
        parents={u['id']:u for u in parent['plan']['units'] if u.get('phase')=='fit'}
        if {u['id'] for u in pilot['plan']['units']}!=set(parents):raise Conflict('gpu_pilot_matrix_changed')
        for unit in pilot['plan']['units']:
            original=parents[unit['id']]
            if unit['parameters']!=original['parameters'] or unit['split_input_id']!=original['split_input_id']:
                raise Conflict('gpu_pilot_scientific_parameters_changed')
            if unit['pilot_samples']!=choose_samples(parent['plan']['inputs'],original['split_input_id'],spec['sample_bags']):
                raise Conflict('gpu_pilot_samples_changed')
        original_files={f['id']:f for f in parent['plan']['inputs']}
        if any(f!=original_files.get(f['id']) for f in pilot['plan']['inputs']):raise Conflict('gpu_pilot_inputs_changed')
        attempts=training.account.attempts(db,pilot['id'])
    from .mil_gpu_pilot import verify_report
    selected={};evidence={};measurements={}
    for unit in pilot['plan']['units']:
        attempt=next((a for a in reversed(attempts) if a['unit_id']==unit['id'] and a['status']=='completed' and a['scope_digest']==pilot['scope_digest']),None)
        if not attempt:raise Conflict('gpu_pilot_unit_missing')
        report_path=Path(attempt['output'])/'gpu-pilot.json'
        sha=file_digest(report_path)
        if attempt['files'].get('gpu-pilot.json')!=sha:raise Conflict('gpu_pilot_report_changed')
        report=json.loads(report_path.read_text())
        profile=verify_report(report,spec,unit,pilot['plan']['snapshot_id'],pilot['plan']['gpu_uuid'])
        if profile['precision']!='fp32':raise Conflict('gpu_pilot_precision_stability_review_required')
        selected[unit['id']]=profile;evidence[unit['id']]={'attempt_id':attempt['id'],'sha256':sha}
        rows=[r for r in report['trials'] if r['status']=='passed' and r['profile_index']==report['selected_index']]
        baseline=[r['seconds'] for r in report['trials'] if r['status']=='passed' and r['profile_index']==0]
        measurements[unit['id']]={'bags_per_second':statistics.median(r['bags_per_second'] for r in rows),
            'speedup':statistics.median(baseline)/statistics.median(r['seconds'] for r in rows),
            'peak_reserved_bytes':max(r['peak_reserved_bytes'] for r in rows),
            'total_vram_bytes':min(r['total_vram_bytes'] for r in rows),
            'gradient_relative_error':max(r['gradient_relative_error'] for r in rows),
            'baseline_retained':report['selected_index']==0,'observation':'task_reported_verified_binding'}
    raw={**parent['plan'],'execution_profiles':selected}
    result=training.prepare(pid,cid,body.model_copy(update={'plan':TrainingPlan.model_validate(raw)}),actor)
    with training.account.db() as db:
        current=training.account.get(db,parent['id'],pid)
        if current['revision']!=result.revision or current['plan_digest']!=result.plan_digest:
            raise Conflict('training_revision_conflict')
        current['gpu_pilot_requirement'].update(status='frozen',context=context(current['plan']),
            profiles_digest=digest(selected),evidence=evidence,measurements=measurements,pilot_plan_digest=pilot['plan_digest'])
        training.account.save(db,current)
        training.account.event(db,parent['id'],'gpu_execution_profiles_frozen',actor=actor,pilot_experiment_id=pilot['id'],profiles=selected,evidence=evidence)
    return training.view(result.id,pid)
