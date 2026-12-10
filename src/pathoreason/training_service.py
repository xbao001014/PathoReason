"""Agent preparation plus one user-owned launch/budget decision per scope."""
import hashlib,hmac,json,os,shutil,subprocess,sys,time,uuid
from pathlib import Path
from .contracts import canonical_digest
from .persistence import ACTIVE,Conflict,Missing
from .settings import ROOT
from .training_account import TrainingAccount,window_attempts
from .training_contracts import TrainingView,TrainingBudget,TrainingPlan
from pydantic import ValidationError
from .training_files import canonical,digest,file_digest,freeze_environment,manifest,relative,atomic,verify_tree,verify_requirements,validate_arguments,InputVerifier,validate_input_references
from .training_sandbox import availability
from .training_bindings import preflight_bindings


def plan_scope(plan):
    scope={k:plan[k] for k in ['task_id','protocol','evaluation','inputs','gpu_uuid','memory_gib']}
    scope['units']=[{k:u[k] for k in ['id','label','phase','input_ids','parameters','args','output_files','depends_on']} for u in plan['units']]
    # Explicitly naming the sole existing CSV is a technical binding repair.
    inputs={f['id']:f for f in plan['inputs']}
    for unit, scoped in zip(plan['units'],scope['units']):
        binding=unit.get('split_input_id')
        csvs=[i for i in unit['input_ids'] if Path(inputs[i]['path']).suffix.lower()=='.csv']
        if binding is not None and csvs!=[binding]:scoped['split_input_id']=binding
    if plan.get('input_verification','sha256_each_use')!='sha256_each_use':scope['input_verification']=plan['input_verification']
    if plan.get('purpose','formal')!='formal':
        scope.update(purpose=plan['purpose'],gpu_pilot=plan.get('gpu_pilot'))
        for unit,scoped in zip(plan['units'],scope['units']):scoped['pilot_samples']=unit.get('pilot_samples')
    if plan.get('execution_profiles') is not None:scope['execution_profiles']=plan['execution_profiles']
    return digest(scope)


RETRY_REQUIRES_RESUME = ('stopped', 'budget_exhausted', 'needs_reconciliation')


def apply_prepared_scope(experiment, scope_id):
    suspended = experiment.get('scope_review_return')
    matches_approval = scope_id == experiment.get('approved_scope') and experiment.get('budget')
    if matches_approval and (experiment['authorized'] or suspended):
        if suspended:
            experiment.update(experiment.pop('scope_review_return'))
        experiment['authorized'] = True
        if experiment['status'] not in RETRY_REQUIRES_RESUME:
            experiment.update(status='ready', error=None)
        return bool(suspended)

    if experiment['authorized'] and experiment.get('approved_scope') == experiment['scope_digest']:
        # Keep the exact reviewed scope eligible for rollback without granting
        # permission to dispatch an unreviewed draft.
        experiment['scope_review_return'] = {key: experiment.get(key) for key in ('status', 'error')}
    experiment.update(authorized=False, status='draft', error=None)
    return False


def apply_stop(experiment, status):
    experiment['status'] = status if experiment['status'] in ('running', 'waiting_resource') else 'stopped'
    if 'scope_review_return' in experiment:
        experiment['scope_review_return'].update(status='stopped', error=None)


class Training:
    def __init__(self,service):
        self.s=service;self.account=TrainingAccount(service.store.path)
        self.root=canonical(service.data/'training');self.root.mkdir(exist_ok=True)
        (self.root/'gpu-locks').mkdir(exist_ok=True)
    def readiness(self):return availability()
    def input_preflight(self,pid,plan):
        task=self.s.task_code.workspaces.get(pid,plan['task_id'])
        snapshot=self.s.task_code.workspaces.verify_snapshot(task,plan['snapshot_id'])
        for unit in plan['units']:
            entry=relative(unit['entrypoint'])
            if not entry.endswith('.py') or entry not in snapshot['code']['files']:raise ValueError('training_entrypoint_not_in_snapshot')
        allowed=[self.s.data/'projects'/pid,self.s.data/'studies'/pid,*[Path(p) for p in self.s.config.get('training_input_roots',[])]]
        verifier=InputVerifier(self.root/'input-digests.json')
        for f in plan['inputs']:
            path=canonical(f['path'])
            if not any(path.is_relative_to(root) for root in allowed):raise ValueError('training_input_outside_project')
            verifier.verify(path,f['sha256'],error='training_input_digest_changed')
        validate_input_references(plan)
        result=preflight_bindings(plan,Path(snapshot['path'])/'code')
        result['plan_digest']=digest(plan)
        result['gpu_pilot_capable']='gpu-pilot-capability.json' in snapshot['code']['files']
        verifier.save()
        return result
    def list(self,pid):
        self.s.store.project(pid)
        with self.account.db() as db:ids=[x[0] for x in db.execute('SELECT id FROM training_experiments WHERE project_id=? ORDER BY rowid DESC',(pid,))]
        from .experiment_presentation import project_presentations
        with self.account.db() as db:presentations=project_presentations(db,pid)
        return [self.view(eid,pid,presentations=presentations) for eid in ids]
    def view(self,eid,pid=None,*,presentations=None):
        with self.account.db() as db:self.account.get(db,eid,pid)
        self.account.reconcile(eid)
        raw=self.account.view(eid,pid)
        if presentations is None:
            from .experiment_presentation import project_presentations
            with self.account.db() as db:presentations=project_presentations(db,raw['project_id'])
        ready=True
        if raw.get('prepared_turn_id'):
            ready=self.s.store.turn(raw['prepared_turn_id'])['status'] not in ACTIVE
        from .training_gpu_pilot import pilot_status
        pilot=pilot_status(self,raw)
        return TrainingView.model_validate({**{k:v for k,v in raw.items() if k in TrainingView.model_fields},'presentation':presentations.get(eid),'approval_ready':ready and not raw.get('planning',{}).get('execution_preparation_required') and (pilot is None or pilot['ready']),'gpu_pilot_status':pilot})
    def run_view(self,pid,run_id):
        for v in self.list(pid):
            if v.run_id==run_id:return v
        raise Missing('training_run_not_found')
    def audit(self,pid,eid,query):
        from .training_audit import audit
        return audit(self,pid,eid,query)
    def _authority(self,body):
        row=self.s.store.turn(body.turn_id);self.s.store.conversation(row['conversation_id'],writable=True)
        if row['status']!='running' or not hmac.compare_digest(body.grant,self.s.guidance.grant(body.turn_id)):raise Conflict('training_turn_authority_required')
        planning=body.operation in ('planning_inspect','planning_draft') or (getattr(body,'graph_scope',None)=='project' and body.operation in ('graph_inspect','graph_update'))
        if body.operation not in ('list','inspect','audit','graph_inspect') and not planning:
            self.s.loops.guard_turn(body.turn_id)
            with self.account.db() as db:
                self.s.loops.guard_training(db,body.turn_id,body.experiment_id,body.operation)
        if not self.s.formal.record(row['project_id']):raise Conflict('formal_study_required')
        turn=json.loads(row['document'])
        with self.s.store.connect() as db:frozen=json.loads(db.execute('SELECT document FROM runtime_configs WHERE digest=?',(turn['config_digest'],)).fetchone()[0])
        if canonical_digest(frozen)!=turn['config_digest']:raise Conflict('runtime_configuration_changed')
        if frozen.get('execution_scope')=='dialogue' or (frozen.get('execution_scope')=='inspection' and body.operation not in ('list','inspect','audit','graph_inspect','planning_inspect')):raise Conflict('training_outside_turn_scope')
        with self.s.store.connect() as db:
            context=db.execute('SELECT document FROM turn_guidance_context WHERE turn_id=?',(body.turn_id,)).fetchone()
        if context:
            context=json.loads(context[0]);option=next((x for x in context['proposal']['options'] if x['id']==context.get('selected_option_id')),None)
            scope=option['scope'] if option else None
            if scope=='clarify' or (scope=='inspect' and body.operation not in ('list','inspect','audit','graph_inspect','planning_inspect')):raise Conflict('training_outside_turn_scope')
        return row
    def receipt(self,view,full=False):
        value=view.model_dump()
        subjects={f.subject_id for f in view.plan.inputs if f.role=='sealed'}
        exposure={}
        with self.s.store.connect() as db:
            for subject in sorted(subjects):
                row=db.execute('SELECT document FROM training_exposure WHERE project_id=? AND subject_id=?',(view.project_id,subject)).fetchone()
                exposure[subject]=json.loads(row[0])['count'] if row else None
        if full:return {**value,'test_exposure':exposure}
        known=[n for n in exposure.values() if n is not None]
        value['test_exposure_summary']={'subjects':len(subjects),'unknown_subjects':sum(n is None for n in exposure.values()),'minimum':min(known) if known else None,'maximum':max(known) if known else None}
        plan=value.pop('plan');attempts=value.pop('attempts');events=value.pop('events')
        value.update(plan_summary={k:plan[k] for k in ('title','task_id','snapshot_id','environment_id','protocol','evaluation','gpu_uuid','memory_gib','proposed_budget','input_verification')},
            attempt_usage=[{'unit_id':u['id'],'current_window':sum(a['unit_id']==u['id'] for a in window_attempts(value,attempts)),'historical':sum(a['unit_id']==u['id'] for a in attempts)} for u in plan['units']],
            input_count=len(plan['inputs']),fit_units=sum(u['phase']=='fit' for u in plan['units']),evaluation_units=sum(u['phase']=='evaluate' for u in plan['units']),
            unit_count=len(plan['units']),attempt_count=len(attempts),recent_attempts=[{**{k:v for k,v in a.items() if k not in ('files','launch_spec')},'output_count':len(a.get('files',{}))} for a in attempts[-3:]],recent_events=events[:3],
            detail_hint='inspect with include_plan=true returns the full registered plan; prepare accepts a project-local plan_path without embedding the plan or saving a grant in that file.')
        value['plan_summary'].update(purpose=plan.get('purpose','formal'),execution_profiles=plan.get('execution_profiles'),gpu_pilot=plan.get('gpu_pilot'))
        return value
    def load_plan(self,pid,body):
        if not body.plan_path:return body
        if body.operation!='prepare' or body.plan is not None:raise ValueError('training_use_plan_or_plan_path')
        project_root=self.s.data/'projects'/pid
        raw=Path(body.plan_path)
        path=canonical(raw if raw.is_absolute() else project_root/raw)
        if not path.is_relative_to(self.s.data/'projects'/pid):raise ValueError('training_plan_file_outside_project')
        if path.stat().st_size>32*1024*1024:raise ValueError('training_plan_file_too_large')
        before=file_digest(path)
        try:plan=TrainingPlan.model_validate(json.loads(path.read_bytes()))
        except (ValidationError,ValueError) as exc:
            fields=','.join('.'.join(map(str,x['loc'])) for x in exc.errors(include_input=False,include_context=False)[:8]) if isinstance(exc,ValidationError) else 'json'
            raise ValueError('training_plan_file_invalid:'+fields) from None
        if file_digest(path)!=before:raise Conflict('training_plan_file_changed')
        return body.model_copy(update={'plan':plan,'plan_path':None})
    def call(self,body):
        row=self._authority(body);pid=row['project_id'];actor={'kind':'agent','turn_id':row['id'],'conversation_id':row['conversation_id']}
        body=self.load_plan(pid,body)
        if body.operation=='list':
            with self.account.db() as db:envs=[{'id':x[0],'runtime':json.loads(x[1])['binding']['runtime']} for x in db.execute('SELECT id,document FROM training_environments WHERE project_id=?',(pid,))]
            return {'experiments':[self.receipt(v,body.include_plan) for v in self.list(pid)],'environments':envs,'runtime_catalog':self.python_catalog(),'execution_defaults':{'gpu':self.s.gpu_settings.view(row['conversation_id']).model_dump(),'input_verification':'sha256_cached'},'input_roots':[str(self.s.data/'projects'/pid),str(self.s.data/'studies'/pid),*self.s.config.get('training_input_roots',[])],'readiness':self.readiness()}
        if body.operation=='audit':return self.audit(pid,body.experiment_id,body)
        if body.operation=='inspect':return self.receipt(self.view(body.experiment_id,pid),body.include_plan)
        if not body.idempotency_key:raise ValueError('training_idempotency_key_required')
        key='agent:'+body.idempotency_key;signature=digest(body.model_dump(exclude={'grant','turn_id','plan_path','include_plan','run_id','unit_id','source_file','audit_offset','audit_limit'}|({'snapshot_id'} if body.snapshot_id is None else set())))
        with self.account.db() as db:
            old=db.execute('SELECT digest,result FROM training_requests WHERE project_id=? AND key=?',(pid,key)).fetchone()
            if old:
                if old[0]!=signature:raise Conflict('training_request_conflict')
                if old[1] is None:raise Conflict('training_operation_pending_inspect_before_retry')
                previous=json.loads(old[1])
                if not body.include_plan and 'plan' in previous and 'attempts' in previous:previous=self.receipt(TrainingView.model_validate({k:v for k,v in previous.items() if k in TrainingView.model_fields}))
                return previous
            db.execute('INSERT INTO training_requests VALUES(?,?,?,NULL)',(pid,key,signature))
        try:
            if body.operation=='environment':
                if not body.python:raise ValueError('training_python_required')
                result=freeze_environment(self.root/'environments',body.python,body.extra_paths,self.python_catalog(),self.s.data/'projects'/pid)
                self._authority(body)  # A stopped/expired turn cannot register a late result.
                with self.account.db() as db:
                    # Same immutable bytes can be registered independently by projects.
                    db.execute('INSERT OR IGNORE INTO training_environments VALUES(?,?,?)',(result['id'],pid,json.dumps(result)))
                result={'environment_id':result['id'],'runtime':result['binding']['runtime'],'scope':'frozen_python_environment'}
            elif body.operation=='prepare':result=self.receipt(self.prepare(pid,row['conversation_id'],body,actor),body.include_plan)
            elif body.operation=='pilot_prepare':
                from .training_gpu_pilot import prepare_pilot
                result=self.receipt(prepare_pilot(self,pid,row['conversation_id'],body,actor),body.include_plan)
            elif body.operation=='pilot_freeze':
                from .training_gpu_pilot import freeze_pilot
                result=self.receipt(freeze_pilot(self,pid,row['conversation_id'],body,actor),body.include_plan)
            elif body.operation=='repair':
                repaired=self.repair(pid,row['conversation_id'],body,actor)
                link=self.s.goals.link(row['id'])
                with self.account.db() as db:
                    goal=db.execute('SELECT document FROM research_goals WHERE id=?',(link['goal_id'],)).fetchone() if link else None
                goal=json.loads(goal[0]) if goal else None
                # A continuous goal already has launch authority. Queue the
                # verified repair within its existing allowance, not another review.
                if repaired.authorized and repaired.status=='ready' and goal and goal['state']=='active':
                    repaired=self.launch(repaired.id,pid,actor,repaired.revision)
                result=self.receipt(repaired,body.include_plan)
            else:
                v=self.view(body.experiment_id,pid)
                if body.expected_revision!=v.revision:raise Conflict('training_revision_conflict')
                if body.operation=='stop':
                    self._stop(pid,v.id,body.expected_revision,'stopping',actor);result=self.receipt(self.view(v.id,pid),body.include_plan)
                else:
                    if not v.authorized:raise Conflict('training_user_budget_and_launch_decision_required')
                    if v.status in ('queued','running','waiting_resource','stopping'):result=self.receipt(v,body.include_plan)
                    elif v.status in (*RETRY_REQUIRES_RESUME, 'cancelled'):raise Conflict('training_user_resume_required')
                    else:result=self.receipt(self.launch(v.id,pid,actor,body.expected_revision),body.include_plan)
        except Exception as exc:
            with self.account.db() as db:db.execute('UPDATE training_requests SET result=? WHERE project_id=? AND key=?',(json.dumps({'status':'failed','error':str(exc)}),pid,key))
            raise
        with self.account.db() as db:db.execute('UPDATE training_requests SET result=? WHERE project_id=? AND key=?',(json.dumps(result),pid,key))
        return result
    def _actor_running(self,db,actor):
        if actor.get('kind')=='agent':
            turn=db.execute('SELECT status FROM turns WHERE id=?',(actor.get('turn_id'),)).fetchone()
            if not turn or turn[0]!='running':raise Conflict('training_turn_authority_required')
    def repair(self,pid,cid,body,actor):
        """Replace implementation only; scientific declarations come from approval."""
        if not body.snapshot_id or not body.reason:raise ValueError('training_repair_snapshot_and_reason_required')
        if body.plan is not None or body.plan_path is not None:raise ValueError('training_repair_cannot_replace_scientific_plan')
        with self.account.db() as db:
            current=self.account.get(db,body.experiment_id,pid)
            if actor.get('kind')=='agent':self.s.loops.guard_training(db,actor.get('turn_id'),body.experiment_id,'repair')
            if current['revision']!=body.expected_revision:raise Conflict('training_revision_conflict')
            if not current.get('approved_scope') or not current.get('budget') or not (current['authorized'] or current.get('scope_review_return')):
                raise Conflict('training_repair_requires_existing_approval')
            approved=current.get('approved_plan')
            if approved is None:
                for (raw,) in db.execute('SELECT document FROM training_plan_revisions WHERE experiment_id=? ORDER BY revision DESC',(current['id'],)):
                    candidate=json.loads(raw)['plan']
                    if plan_scope(candidate)==current['approved_scope']:
                        approved=candidate;break
            if approved is None or plan_scope(approved)!=current['approved_scope']:raise Conflict('training_approved_plan_not_recoverable')
            # The repair operation explicitly targets the approved protocol.
            # Other pending changes (data, matrix, parameters, resources) cannot
            # be discarded or authorized through this restricted operation.
            comparison={**current['plan'],'protocol':approved['protocol']}
            if plan_scope(comparison)!=current['approved_scope']:raise Conflict('training_repair_scientific_scope_changed')
        plan=TrainingPlan.model_validate({**approved,'snapshot_id':body.snapshot_id})
        repaired=self.prepare(pid,cid,body.model_copy(update={'operation':'prepare','plan':plan}),actor)
        with self.account.db() as db:
            self.account.event(db,current['id'],'technical_repair_prepared',actor=actor,reason=body.reason,
                approved_scope=current['approved_scope'],budget_digest=digest(current['budget']),
                previous_snapshot=current['plan']['snapshot_id'],snapshot_id=body.snapshot_id,
                protocol_restored=current['plan']['protocol']!=approved['protocol'])
        return self.view(repaired.id,pid)
    def python_catalog(self):
        candidates=[str(ROOT/'.venv/bin/python'),str(Path(self.s.config.get('legacy_root','/nonexistent'))/'.venv/bin/python'),*self.s.config.get('training_python_catalog',[])]
        return [p for p in dict.fromkeys(candidates) if Path(p).is_file()]
    def prepare(self,pid,cid,body,actor):
        if body.plan is None:raise ValueError('training_plan_required')
        plan=body.plan.model_dump()
        if actor.get('kind')=='agent':
            selected=self.s.gpu_settings.frozen(cid)
            if selected and plan['gpu_uuid']!=selected.gpu_uuid:raise ValueError('training_gpu_selection_mismatch')
        validate_arguments(plan['units']);task=self.s.task_code.workspaces.get(pid,plan['task_id'])
        snapshot=self.s.task_code.workspaces.verify_snapshot(task,plan['snapshot_id'])
        with self.account.db() as db:
            row=db.execute('SELECT document FROM training_environments WHERE id=? AND project_id=?',(plan['environment_id'],pid)).fetchone()
            if not row:raise ValueError('training_environment_not_registered')
            environment=json.loads(row[0])
        verify_tree(Path(environment['path'])/'runtime',environment['binding']['files'])
        verify_requirements(Path(snapshot['path'])/'code',environment['binding'])
        input_preflight=self.input_preflight(pid,plan)
        for unit in plan['units']:
            entry=relative(unit['entrypoint'])
            if not entry.endswith('.py') or entry not in snapshot['code']['files']:raise ValueError('training_entrypoint_not_in_snapshot')
            for name in unit['output_files']:relative(name)
            if any(len(arg)>4096 or '\x00' in arg for arg in unit['args']):raise ValueError('training_argument_invalid')
        # Scientific scope is stable across implementation repairs. Any dataset,
        # matrix, protocol, resource or explicit parameter change needs a new review.
        scope_id=plan_scope(plan)
        link=self.s.goals.link(actor['turn_id']) if actor.get('turn_id') else None
        with self.account.db() as db:
            self._actor_running(db,actor)
            previous_inputs={}
            restored = False
            if body.experiment_id:
                if actor.get('kind')=='agent':self.s.loops.guard_training(db,actor.get('turn_id'),body.experiment_id,'prepare')
                d=self.account.get(db,body.experiment_id,pid)
                previous_inputs={(f['id'],f['sha256'],f['subject_id'],f['role']):f['prior_test_exposures'] for f in d['plan']['inputs']}
                if d['revision']!=body.expected_revision:raise Conflict('training_revision_conflict')
                if d['status'] in ('queued','running','waiting_resource','stopping','completed','cancelled'):raise Conflict('training_plan_not_editable')
                restored = apply_prepared_scope(d, scope_id)
                if restored:
                    # The approved digest binds the exact original input
                    # declarations, even when an intervening draft changed them.
                    previous_inputs = {(f['id'], f['sha256'], f['subject_id'], f['role']):
                                       f['prior_test_exposures'] for f in plan['inputs']}
                d.update(revision=d['revision']+1,plan=plan,plan_digest=digest(plan),scope_digest=scope_id)
                if d.get('planning'):d['planning']={**d['planning'],'execution_preparation_required':False}
                self.account.save(db,d)
            else:
                eid='exp_'+uuid.uuid4().hex
                d={'id':eid,'project_id':pid,'conversation_id':cid,'revision':1,'plan':plan,'plan_digest':digest(plan),'scope_digest':scope_id,'status':'draft','authorized':False,'budget':None,'run_id':None,'error':None,'created_at':time.time()}
                db.execute('INSERT INTO training_experiments VALUES(?,?,?)',(eid,pid,json.dumps(d)))
            if actor.get('turn_id'):
                d['prepared_turn_id']=actor['turn_id']
                if link:d['goal_id']=link['goal_id']
                self.account.save(db,d)
            d['input_preflight']=input_preflight
            if plan.get('purpose','formal')=='formal' and plan['gpu_uuid'] and 'gpu-pilot-capability.json' in snapshot['code']['files']:
                d.setdefault('gpu_pilot_requirement',{'required':True,'status':'not_prepared'})
            self.account.save(db,d)
            # Never reset prior exposure when a new manifest or experiment appears.
            for f in plan['inputs']:
                identity=db.execute('SELECT subject_id FROM training_input_registry WHERE project_id=? AND sha256=?',(pid,f['sha256'])).fetchone()
                if identity and identity[0]!=f['subject_id']:raise Conflict('training_input_subject_identity_changed')
                db.execute('INSERT OR IGNORE INTO training_input_registry VALUES(?,?,?)',(pid,f['sha256'],f['subject_id']))
                row=db.execute('SELECT document FROM training_exposure WHERE project_id=? AND subject_id=?',(pid,f['subject_id'])).fetchone()
                previous=json.loads(row[0]) if row else None
                if previous:
                    if previous.get('sealed') and f['role']=='development':raise Conflict('training_subject_previously_sealed_requires_protocol_review')
                    count=previous['count'];incoming=f['prior_test_exposures']
                    identity=(f['id'],f['sha256'],f['subject_id'],f['role'])
                    same_baseline=identity in previous_inputs and incoming==previous_inputs[identity]
                    # Repairing this experiment keeps its original declaration;
                    # live exposures from its attempts are never overwritten.
                    if not same_baseline and ((count is None and incoming is not None) or (count is not None and incoming is not None and incoming<count)):raise Conflict('training_test_exposure_cannot_be_reset')
                    previous['sealed']=previous.get('sealed',False) or f['role']=='sealed'
                    if incoming is None or (count is not None and incoming>count):previous['count']=incoming
                    db.execute('UPDATE training_exposure SET document=? WHERE project_id=? AND subject_id=?',(json.dumps(previous),pid,f['subject_id']))
                else:
                    db.execute('INSERT INTO training_exposure VALUES(?,?,?)',(pid,f['subject_id'],json.dumps({'count':f['prior_test_exposures'],'sealed':f['role']=='sealed','attempts':[]})))
            db.execute('INSERT INTO training_plan_revisions VALUES(?,?,?)',(d['id'],d['revision'],json.dumps({'plan':plan,'actor':actor,'at':time.time()})))
            self.account.event(db,d['id'],'plan_prepared',actor=actor,plan_digest=d['plan_digest'],scope_digest=scope_id,revision=d['revision'])
            self.account.event(db,d['id'],'input_preflight_passed',actor=actor,receipt=input_preflight)
            if d['authorized']:
                self.account.event(db,d['id'],'technical_repair_authorization_retained',actor=actor,
                                   scope_digest=scope_id,budget_digest=digest(d['budget']),
                                   plan_digest=d['plan_digest'],snapshot_id=plan['snapshot_id'])
            if restored:
                self.account.event(db, d['id'], 'approved_scope_restored', actor=actor, scope_digest=scope_id,
                                   revision=d['revision'], status=d['status'])
        return self.view(d['id'],pid)
    def decide(self,cid,eid,body):
        conv=self.s.store.conversation(cid,writable=True);self.s.formal.mode(cid);pid=conv['project_id'];actor={'kind':'user','conversation_id':cid}
        if body.action in ('authorize','resume'):
            view=self.view(eid,pid)
            if view.planning and view.planning.get('execution_preparation_required'):raise Conflict('training_planning_draft_requires_preparation')
            if view.gpu_pilot_status and not view.gpu_pilot_status['ready']:raise Conflict('training_gpu_pilot_required')
            if not view.approval_ready:raise Conflict('training_preparation_turn_active')
            source=self.account.view(eid).get('prepared_turn_id')
            if source:self.s.goals.process(source)
        if body.execution and body.action!='authorize':raise ValueError('training_execution_requires_review')
        key='user:'+body.request_key;sig=digest({'experiment_id':eid,**body.model_dump(exclude={'execution'} if body.execution is None else set())})
        with self.account.db() as db:
            old=db.execute('SELECT digest,result FROM training_requests WHERE project_id=? AND key=?',(pid,key)).fetchone()
            if old:
                if old[0]!=sig:raise Conflict('training_request_conflict')
                raw=self.account.get(db,eid,pid);wall,gpu=self.account.usage(db,eid)
                return TrainingView.model_validate({**{k:v for k,v in raw.items() if k in TrainingView.model_fields},'used_wall_seconds':wall,'used_gpu_seconds':gpu,'attempts':self.account.attempts(db,eid),'events':[]})
            d=self.account.get(db,eid,pid)
            if body.expected_revision!=d['revision']:raise Conflict('training_revision_conflict')
            if body.action in ('authorize','resume'):self.input_preflight(pid,d['plan'])
            reviewed_revision=d['revision']
            if body.execution:
                if d['status'] not in ('draft','ready','failed','stopped','budget_exhausted','needs_reconciliation'):raise Conflict('training_not_awaiting_approval')
                selected=self.s.gpu_settings.view(cid)
                if selected.revision!=body.execution.gpu_selection_revision:raise Conflict('gpu_settings_revision_conflict')
                if body.execution.gpu_uuid:
                    from .hardware import gpu_inventory
                    try:devices=gpu_inventory()
                    except (OSError,subprocess.SubprocessError,ValueError):raise Conflict('gpu_metrics_unavailable') from None
                    if not any(g.uuid==body.execution.gpu_uuid for g in devices):raise ValueError('gpu_not_found')
                d['execution_gpu_override']={'gpu_uuid':body.execution.gpu_uuid,'gpu_selection_revision':selected.revision}
                before={k:d['plan'].get(k,'sha256_each_use' if k=='input_verification' else None) for k in ('gpu_uuid','input_verification')}
                updated=TrainingPlan.model_validate({**d['plan'],**body.execution.model_dump(exclude={'gpu_selection_revision'})}).model_dump()
                if digest(updated)!=d['plan_digest']:
                    d.update(plan=updated,plan_digest=digest(updated),scope_digest=plan_scope(updated),authorized=False)
                    reviewed_revision=d['revision']+1
                    db.execute('INSERT INTO training_plan_revisions VALUES(?,?,?)',(eid,d['revision']+1,json.dumps({'plan':updated,'actor':actor,'at':time.time()})))
                    self.account.event(db,eid,'execution_settings_reviewed',actor=actor,before=before,after=body.execution.model_dump(),revision=d['revision']+1)
            if body.action=='authorize' and body.execution is None:
                selected=self.s.gpu_settings.frozen(cid)
                if selected and d['plan']['gpu_uuid']!=selected.gpu_uuid:raise ValueError('training_gpu_selection_mismatch')
            if body.action in ('authorize','resume'):
                from .training_gpu_pilot import require_pilot
                require_pilot(d)
            if body.action in ('authorize','budget') or (body.action=='resume' and body.budget is not None):
                if body.budget is None:raise ValueError('training_budget_required')
                b=body.budget.model_dump();wall,gpu=self.account.usage(db,eid)
                if b['max_wall_seconds']<wall or b['max_gpu_seconds']<gpu:raise ValueError('training_budget_below_consumption')
                attempts=self.account.attempts(db,eid)
                current_attempts=window_attempts(d,attempts)
                if body.action!='authorize' and any(sum(x['unit_id']==a['unit_id'] for x in current_attempts)>b['max_attempts_per_unit'] for a in current_attempts):raise ValueError('training_attempt_limit_below_usage')
                if d['plan']['gpu_uuid'] and b['max_gpu_seconds']<=0:raise ValueError('training_gpu_budget_required')
                before=d['budget'];d['budget']=b
                if body.action!='resume' or before!=b:self.account.event(db,eid,'budget_changed',actor=actor,before=before,after=b,used_wall_seconds=wall,used_gpu_seconds=gpu)
            if body.action in ('authorize','resume'):
                self.account.validate_pending_holdouts(db,d,self.account.attempts(db,eid))
            if body.action=='authorize':
                if d['status'] not in ('draft','ready','failed','stopped','budget_exhausted','needs_reconciliation'):raise Conflict('training_not_awaiting_approval')
                if any(a['status']=='running' for a in attempts):raise Conflict('training_attempt_still_active')
                if any(a['status']=='unknown' for a in attempts) and not body.acknowledge_unknown:raise Conflict('training_unknown_attempt_acknowledgement_required')
                previous=d.get('attempt_window')
                # Idempotent requests are handled above; also retain an unused approval
                # if a launch failed before an attempt began, instead of minting rounds.
                if not previous or current_attempts or not d['authorized'] or previous['plan_digest']!=d['plan_digest']:
                    d['attempt_window']={'id':'approval_'+uuid.uuid4().hex,'number':previous['number']+1 if previous else 1,'approved_revision':reviewed_revision,'approved_at':time.time(),'plan_digest':d['plan_digest']}
                    self.account.event(db,eid,'attempt_window_opened',actor=actor,window=d['attempt_window'],previous_window_id=previous['id'] if previous else None,historical_attempt_count=len(attempts))
                d.pop('scope_review_return', None)
                d.update(authorized=True,approved_scope=d['scope_digest'],status='ready',error=None)
                d['approved_plan']=d['plan']
            elif body.action=='stop':
                apply_stop(d, 'stopping')
            elif body.action=='cancel':
                d.pop('scope_review_return', None)
                d.update(status='cancelled', authorized=False)
            elif body.action=='resume':
                if not d['authorized'] or d['status'] not in ('stopped','failed','budget_exhausted','needs_reconciliation','ready'):raise Conflict('training_not_resumable')
                if any(a['status']=='unknown' for a in self.account.attempts(db,eid)) and not body.acknowledge_unknown:raise Conflict('training_unknown_attempt_acknowledgement_required')
                # Validate the submitted budget before recording a successful
                # resume decision; an exhausted budget must not leave a false ready state.
                if not d['budget'] or d.get('approved_scope')!=d['scope_digest']:raise Conflict('training_user_budget_and_launch_decision_required')
                wall,gpu=self.account.usage(db,eid)
                if wall>=d['budget']['max_wall_seconds']:raise Conflict('training_wall_budget_exhausted')
                if d['plan']['gpu_uuid'] and gpu>=d['budget']['max_gpu_seconds']:raise Conflict('training_gpu_budget_exhausted')
                d.update(status='ready',error=None)
            d['revision']+=1;self.account.save(db,d);self.account.event(db,eid,'user_'+body.action,actor=actor,revision=d['revision'],scope_digest=d['scope_digest'])
            db.execute('INSERT INTO training_requests VALUES(?,?,?,?)',(pid,key,sig,json.dumps({'accepted':True})))
        if body.action in ('authorize','resume'):
            try:return self.launch(eid,pid,actor,d['revision'])
            except Exception as exc:
                # Budget/approval is durable, but preparation can fail before
                # dispatch. Do not overwrite a newer decision or a queued run.
                with self.account.db() as db:
                    current=self.account.get(db,eid,pid)
                    if current['revision']==d['revision'] and current['status']=='ready' and current.get('run_id')==d.get('run_id'):
                        current.update(status='failed',error=str(exc),revision=current['revision']+1)
                        self.account.save(db,current);self.account.event(db,eid,'launch_rejected',actor=actor,error=str(exc),revision=current['revision'])
                raise
        return self.view(eid,pid)
    def _pending_decision(self,eid,pid):raise Conflict('training_decision_pending')
    def _stop(self,pid,eid,revision,status,actor):
        with self.account.db() as db:
            d=self.account.get(db,eid,pid)
            if d['revision']!=revision:raise Conflict('training_revision_conflict')
            apply_stop(d, status)
            d['revision'] += 1
            self.account.save(db,d)
            self.account.event(db,eid,'stop_requested',actor=actor)
    def launch(self,eid,pid,actor,revision):
        if self.account.view(eid,pid).get('planning',{}).get('execution_preparation_required'):raise Conflict('training_planning_draft_requires_preparation')
        if not self.readiness()['available']:raise Conflict('training_backend_unavailable')
        with self.account.db() as db:
            d=self.account.get(db,eid,pid)
            self.s.loops.launch_guard(db,d,actor)
            from .training_gpu_pilot import require_pilot
            require_pilot(d)
            if d['revision']!=revision:raise Conflict('training_revision_conflict')
            if not d['authorized'] or d.get('approved_scope')!=d['scope_digest'] or not d['budget']:raise Conflict('training_user_budget_and_launch_decision_required')
            if d['status'] not in ('ready','failed'):raise Conflict('training_not_launchable')
            attempts = self.account.attempts(db, eid)
            self.account.validate_pending_holdouts(db, d, attempts)
            if actor.get('kind') == 'agent':
                complete = {a['unit_id'] for a in attempts
                            if a['status'] == 'completed' and a['scope_digest'] == d['scope_digest']}
                pending = next((u for u in sorted(d['plan']['units'], key=lambda u: u['phase'] == 'evaluate')
                                if u['id'] not in complete), None)
                if pending:
                    self.account._unit_budget(db, d, pending, attempts)
            selected=self.s.gpu_settings.frozen(d['conversation_id'])
            if selected and d['plan']['gpu_uuid']!=selected.gpu_uuid and d.get('execution_gpu_override')!={'gpu_uuid':d['plan']['gpu_uuid'],'gpu_selection_revision':selected.revision}:raise Conflict('training_gpu_selection_mismatch')
            wall,gpu=self.account.usage(db,eid)
            if wall>=d['budget']['max_wall_seconds'] or (d['plan']['gpu_uuid'] and gpu>=d['budget']['max_gpu_seconds']):raise Conflict('training_budget_exhausted')
            row=db.execute('SELECT document FROM training_environments WHERE id=? AND project_id=?',(d['plan']['environment_id'],pid)).fetchone();environment=json.loads(row[0])
        task=self.s.task_code.workspaces.get(pid,d['plan']['task_id']);snapshot=self.s.task_code.workspaces.verify_snapshot(task,d['plan']['snapshot_id'])
        input_preflight=self.input_preflight(pid,d['plan'])
        run_id='train_'+uuid.uuid4().hex;run=canonical(self.root/'runs'/run_id);run.mkdir(parents=True)
        controller=run/'controller'/'pathoreason';controller.mkdir(parents=True);(controller/'__init__.py').write_text('')
        for name in ['training_worker.py','training_account.py','innovation_loop_budget.py','training_files.py','training_bindings.py','gpu_pilot_data.py','training_sandbox.py','training_restrictions.py','training_input_supply.py','training_fast_inputs.py','training_performance_preflight.py']:shutil.copy2(ROOT/'src/pathoreason'/name,controller/name)
        request={'experiment_id':eid,'run_id':run_id,'database':str(self.s.store.path),'plan':d['plan'],'plan_digest':d['plan_digest'],'input_preflight':input_preflight,'budget_at_start':d['budget'],'input_digest_cache':str(self.root/'input-digests.json'),'gpu_locks':str(self.root/'gpu-locks'),'snapshot':snapshot,'environment':environment,'source_files':{k:{q:v[q] for q in ['sha256','size']} for k,v in snapshot['code']['files'].items()},'controller_files':manifest(controller)}
        if self.s.config.get('training_fast_cache'):
            request['training_fast_cache']=str(canonical(self.s.config['training_fast_cache']))
        atomic(run/'request.json',request)
        with self.account.db() as db:
            self._actor_running(db,actor)
            current=self.account.get(db,eid,pid)
            self.s.loops.launch_guard(db,current,actor)
            if current['revision']!=revision or current['status']!=d['status']:raise Conflict('training_revision_conflict')
            if actor.get('kind')=='agent' and actor.get('turn_id'):
                goal=db.execute('SELECT g.document FROM research_goals g JOIN goal_turns t ON t.goal_id=g.id WHERE t.turn_id=?',(actor['turn_id'],)).fetchone()
                if goal and json.loads(goal[0])['state']!='active':raise Conflict('training_continuous_goal_not_active')
            current.update(status='queued',run_id=run_id,revision=revision+1,controller=None,queued_at=time.time())
            self.s.loops.admit_run(db,current)
            self.account.save(db,current);self.s.goals.bind_training(db,current,run_id,actor);self.account.event(db,eid,'run_queued',actor=actor,run_id=run_id,plan_digest=d['plan_digest'],controller=request['controller_files'])
        command=[sys.executable,'-I','-B','-c','import sys;sys.path.insert(0,'+repr(str(run/'controller'))+');from pathoreason.training_worker import main;main('+repr(str(run))+')']
        try:
            with open(run/'supervisor.log','xb') as log:subprocess.Popen(command,env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','PYTHONDONTWRITEBYTECODE':'1'},stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,close_fds=True,start_new_session=True)
        except Exception as exc:self.account.state(eid,run_id,'failed','training_spawn_failed:'+type(exc).__name__);raise
        return self.view(eid,pid)
    def prompt(self,pid):
        rows=[{'id':v.id,'title':v.plan.title,'purpose':v.plan.purpose,'gpu_pilot_status':v.gpu_pilot_status,'pilot_parent_experiment_id':v.plan.gpu_pilot.parent_experiment_id if v.plan.gpu_pilot else None,'status':v.status,'revision':v.revision,'run_id':v.run_id,'authorized':v.authorized,'budget':v.budget.model_dump() if v.budget else None,'used_wall_seconds':v.used_wall_seconds,'used_gpu_seconds':v.used_gpu_seconds,'error':v.error,'attempt_window':v.attempt_window.model_dump() if v.attempt_window else None} for v in self.list(pid)]
        return '\nTraining experiments (independent of Agent allowance): '+json.dumps(rows,ensure_ascii=False)+'\nUse scripts/training.py and skills/training-execution/SKILL.md for the public executor. For explanations of completed behavior, use training operation=audit with experiment_id; distinguish frozen declarations, platform launch specifications, task runtime observations and stored/upstream input provenance. Missing historical receipts remain unknown; source options alone do not prove activation. list returns execution_defaults with the user-selected GPU. Never silently prepare a CPU/different-GPU plan when a conversation GPU is selected; mismatches must be corrected. For stable upstream feature files, propose sha256_cached to reuse verified SHA-256 values while checking identity/size/mtime/ctime before and after units; changed files are rehashed and must match the reviewed digest. Strict and per-run modes remain available. Execution settings can be reviewed directly in the Training panel without regenerating data or snapshots. For GPU-pilot-capable CUDA tasks, call pilot_prepare on the unapproved formal draft and request only the separate pilot budget. After pilot completion call pilot_freeze on the parent latest revision; verify frozen profiles before asking for formal approval. Pilot approval does not authorize formal epochs. Keep all scientific parameters and effective batch fixed. For MIL fit units, declare split_input_id as an exact registered CSV ID in that unit input_ids, using the task-local input_bindings.resolve_split_input helper from mil-classification/1.0.4. Never infer a split from an ID prefix. Finish input_preflight after a plan change and before asking for confirmation; its plan/snapshot binding is checked again at launch. CSV paths do not inherit read permission: register referenced files and bind their IDs to each unit; list returns eligible input_roots, and scripts/training_inputs.py can bind explicit task-authored references into a new plan. An eligible root never grants directory-wide worker access. For supported formal CUDA plans, call pilot_prepare on the formal draft to prepare a separate, train-only GPU resource pre-experiment. Only execution precision/prefetch may vary; preserve scientific parameters and effective batch. The user approves its own budget first. After all pilot units complete, inspect reports and call pilot_freeze on the parent latest revision to verify and freeze profiles, then request formal approval. Pilot approval never authorizes formal epochs. Missing, failed or incomplete pilot reports cannot unlock formal training. The user reviews the initial plan and budget in Training. In continuous mode after a failed fit, verify and freeze corrected task source, then call operation=repair with the same experiment_id, expected_revision, snapshot_id, reason and a fresh idempotency_key. Do not supply plan or plan_path and never append repair notes to protocol. The server preserves approved science and budgets and automatically queues eligible continuous retries. Checkpoint waiting with its actual run_id instead of asking for another confirmation. Keep repair notes outside the protocol. Do not request another review for an authorized same-scope retry. Only request a user decision for a changed scope, exhausted allowance, explicit stop, unresolved execution state or sealed-test recovery. A new user approval opens a fresh per-unit attempt window without erasing failed attempts, cumulative execution/GPU time or test exposures. Agent prepare/retry, ordinary resume and saving budget do not reset it. When attempts are exhausted, repair and present the SAME experiment for review and renewed attempts; do not routinely ask to raise the retry limit. Never treat permission auto-approval or compute.json as training authority. A background run continues without model calls; checkpoint waiting with kind=training_run and the registered run_id, then stop polling.\n'
