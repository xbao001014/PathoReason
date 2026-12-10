"""Host-owned delegation across concrete experiments, goals and training receipts."""
import asyncio
import hashlib
import json
import math
import statistics
import time
from pathlib import Path

from .contracts import canonical_digest
from .persistence import ACTIVE, Conflict, Missing, encoded, uid, now
from .innovation_loop_budget import TERMINAL, remaining_seconds, used_seconds, require_experiment, finalization_reserve_seconds
from .innovation_loop_contracts import LoopView,LoopMetric,LoopBaseline
from .innovation_loop_store import LoopStore
from .innovation_loop_store import request_payload
from .innovation_loop_inputs import derived_inputs, science_digest
from .innovation_baselines import metric_profiles,group_key,discover_metric
from .training_contracts import TrainingBudget
from .training_files import canonical, relative, file_digest

RUNNING = {'queued', 'running', 'waiting_resource', 'stopping'}


def read_metrics(training, experiment, units, metric, *, attempts=None):
    """Read complete, hash-bound validation outputs; task prose is not a score."""
    if any('test' in p.lower() or 'holdout' in p.lower() for p in metric['path']):
        raise ValueError('innovation_loop_validation_metric_required')
    name = relative(metric['file'])
    attempts = attempts if attempts is not None else training.account.view(experiment['id'], experiment['project_id'])['attempts']
    values, receipts = [], []
    for unit_id in units:
        attempt = next((a for a in reversed(attempts) if a['unit_id'] == unit_id
                        and a['status'] == 'completed' and a['scope_digest'] == experiment['scope_digest']), None)
        if not attempt or name not in attempt.get('files', {}):
            raise Conflict('innovation_loop_complete_metric_evidence_required:' + unit_id)
        output = canonical(attempt['output'])
        path = canonical(output / name)
        if not path.is_relative_to(output) or path.is_symlink() or not path.is_file() or path.stat().st_size > 8*1024*1024:
            raise ValueError('innovation_loop_invalid_metric_file')
        with path.open('rb') as stream:blob=stream.read(8*1024*1024+1)
        if len(blob)>8*1024*1024:raise ValueError('innovation_loop_invalid_metric_file')
        sha = hashlib.sha256(blob).hexdigest()
        if sha != attempt['files'][name]:
            raise Conflict('innovation_loop_metric_evidence_changed')
        value = json.loads(blob)
        try:
            for key in metric['path']:
                value = value[key]
        except (KeyError, TypeError):
            raise ValueError('innovation_loop_metric_path_missing') from None
        if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value):
            raise ValueError('innovation_loop_metric_must_be_finite_number')
        values.append(float(value))
        receipts.append(dict(unit_id=unit_id, attempt_id=attempt['id'], run_id=attempt['run_id'],
                             file=name, sha256=sha, value=value))
    if not values:
        raise ValueError('innovation_loop_comparison_units_required')
    return {'mean': statistics.mean(values), 'values': values, 'receipts': receipts}


def comparison_slot(unit, inputs):
    split = unit.get('split_input_id')
    split_identity = (inputs[split]['path'], inputs[split]['sha256']) if split else None
    return canonical_digest({'split': split_identity, 'repeats':
        {k: unit['parameters'][k] for k in ('seed', 'fold', 'run', 'split_seed', 'data_seed')
         if k in unit['parameters'] and (k!='fold' or split is None)}})


class InnovationLoops:
    def __init__(self, service):
        self.s = service
        self.ledger = LoopStore(service.store)
        from .research_graph import ResearchGraph
        self.graph = ResearchGraph(service,self)
        from .research_planning import ProjectPlanning
        self.planning = ProjectPlanning(service,self.graph)

    def current(self, cid):
        with self.s.store.connect() as db:
            return self.ledger.latest(db, cid)

    def rebind_context(self,db,goal_id,source,dest):
        doc=self.ledger.latest(db,source)
        if not doc or doc['goal_id']!=goal_id or doc['state'] not in ('active','blocked'):
            return
        doc.update(conversation_id=dest,state='active',reason='context_handoff')
        db.execute('INSERT OR REPLACE INTO innovation_loop_aliases VALUES(?,?)',(source,doc['id']))
        db.execute('UPDATE innovation_loops SET conversation_id=? WHERE id=?',(dest,doc['id']))
        self.ledger.save(db,doc,'context_rebound',source_conversation=source,destination_conversation=dest)

    def archive(self,db,cid):
        doc=self.ledger.latest(db,cid)
        if doc and doc['conversation_id']==cid and doc['state'] not in TERMINAL|{'paused','pausing'}:
            self.request_stop(db,doc,'pausing','user_pause')

    def detach(self,db,cid):
        doc=self.ledger.latest(db,cid)
        if doc and doc['conversation_id']==cid:
            if doc['state'] not in TERMINAL:
                if doc['state']=='paused':self.ledger.transition(db,doc,'cancelled','user_cancel')
                else:self.request_stop(db,doc,'finishing','user_cancel')
            doc.update(goal_id=None,suggestions='',direction_constraint='')
            self.ledger.save(db,doc,'conversation_removed')

    def purge_project(self,db,pid):
        from .research_planning import planning_graph_id
        self.graph.store.purge(db,planning_graph_id(pid))
        for row in db.execute('SELECT document FROM innovation_loops WHERE project_id=?',(pid,)).fetchall():
            doc=json.loads(row[0]);lid=doc['id']
            self.graph.store.purge(db,lid)
            for table in ('innovation_loop_events','innovation_loop_experiments','innovation_loop_rounds','innovation_loop_aliases'):
                db.execute('DELETE FROM '+table+' WHERE loop_id=?',(lid,))
            keep={k:doc[k] for k in ('id','project_id','conversation_id','revision','max_seconds')}
            keep.update(state='cancelled',reason='project_deleted',charged_seconds=used_seconds(doc),active_since=None)
            db.execute('UPDATE innovation_loops SET document=? WHERE id=?',(encoded(keep),lid))
        db.execute('DELETE FROM innovation_loop_requests WHERE conversation_id IN (SELECT id FROM conversations WHERE project_id=?)',(pid,))

    def view(self, cid):
        self.s.store.conversation(cid)
        with self.s.store.connect() as db:
            doc = self.ledger.latest(db, cid)
            if not doc:
                return None
            rounds = [json.loads(r[0]) for r in db.execute(
                'SELECT document FROM innovation_loop_rounds WHERE loop_id=? ORDER BY rowid', (doc['id'],))]
            events = [json.loads(r[0]) for r in db.execute(
                'SELECT document FROM innovation_loop_events WHERE loop_id=? ORDER BY id DESC LIMIT 30', (doc['id'],))]
            from .innovation_loop_closeout import next_step
            decision = next_step(self.s, db, doc)
        project = self.s.formal.view(doc['project_id'])
        return LoopView.model_validate({**{k:v for k,v in doc.items() if k in LoopView.model_fields},
            'used_seconds': used_seconds(doc), 'remaining_seconds': remaining_seconds(doc),
            'rounds': rounds, 'events': events, 'next_step': decision, 'project_allowance':
                {'remaining_agent_seconds': max(0, project.budget.max_wall_seconds-project.used_budget_seconds),
                 'remaining_turns': max(0, project.budget.max_turns-project.used_turns)}})

    def baseline(self, pid, body):
        v = self.s.training.view(body.baseline_experiment_id, pid)
        raw = self.s.training.account.view(v.id, pid)
        selected = set(body.baseline_unit_ids)
        units = [u for u in raw['plan']['units'] if u['id'] in selected]
        if len(units) != len(body.baseline_unit_ids) or any(u['phase']!='fit' for u in units):
            raise ValueError('innovation_loop_invalid_baseline_units')
        if len({str(u['parameters'].get('model_name', u['parameters'].get('model', ''))) for u in units}) != 1:
            raise ValueError('innovation_loop_select_one_baseline_model')
        result = read_metrics(self.s.training, raw, body.baseline_unit_ids, body.metric.model_dump())
        plan = raw['plan']; files = {f['id']: f for f in plan['inputs']}
        needed = {i for u in units for i in u['input_ids']}
        inputs = [f for f in plan['inputs'] if f['id'] in needed and f['role']=='development']
        # An identified CSV is the immutable patient membership, not a directory permission.
        splits = {u['split_input_id'] for u in units if u.get('split_input_id')}
        if inputs and not splits:
            raise Conflict('innovation_loop_explicit_baseline_split_required')
        target = body.metric.target
        if body.metric.improvement is not None:
            target = result['mean'] + (1 if body.metric.direction=='maximize' else -1)*body.metric.improvement
        anchor = dict(experiment_id=v.id, unit_ids=body.baseline_unit_ids, title=v.plan.title,
                      snapshot_id=v.plan.snapshot_id, environment_id=v.plan.environment_id,
                      metric=result, target=target, protocol=v.plan.protocol)
        boundary = dict(inputs=inputs, splits=[files[i] for i in sorted(splits)], gpu_uuid=plan['gpu_uuid'],
                        memory_gib=plan['memory_gib'], comparison_slots=sorted(comparison_slot(u, files) for u in units),
                        baseline_task_id=plan['task_id'], evaluation='development_only')
        return anchor, boundary

    def baselines(self, cid):
        pid=self.s.formal.mode(cid)['project_id'];result=[];profiles=metric_profiles()
        for v in self.s.training.list(pid):
            if v.plan.purpose!='formal':continue
            raw=self.s.training.account.view(v.id,pid);groups={}
            for unit in raw['plan']['units']:
                if unit['phase']=='fit':groups.setdefault(group_key(unit),[]).append(unit)
            for group,units in groups.items():
                try:found=discover_metric(self.s.training,raw,units,profiles,read_metrics)
                except (ValueError,Conflict,OSError,KeyError):continue
                if found is None:continue
                metric,score=found
                key=canonical_digest(dict(group=group,metric=metric.model_dump()))
                label=units[0]['label']+(f" 等 {len(units)} 次拟合" if len(units)>1 else '')
                result.append(LoopBaseline(key=v.id+'_'+key[:12],experiment_id=v.id,unit_ids=[u['id'] for u in units],
                    title=v.plan.title+' · '+label,
                    model=str(units[0]['parameters'].get('model_name',units[0]['parameters'].get('model',units[0]['label']))),
                    mean=score['mean'],metric=metric))
        return result

    async def start(self, cid, body):
        conv = self.s.formal.mode(cid); pid = conv['project_id']
        source_cid=cid
        with self.s.store.connect() as db:
            redirect=self.ledger.prior(db,cid,'redirect:'+body.request_key,request_payload(body))
            prior = self.ledger.prior(db, cid, 'start:'+body.request_key, request_payload(body))
        if redirect:return self.view(redirect['conversation_id'])
        if prior:
            return self.view(cid)
        if self.s.routing.enabled:self.s.routing.snapshot(pid,{'model':body.model,'provider_id':body.provider_id,'selection_revision':body.selection_revision})
        baseline, boundary = await asyncio.to_thread(self.baseline, pid, body)
        async with self.s.lock:
            self.s.store.conversation(cid, writable=True)
            route=self.s.routing.snapshot(pid,{'model':body.model,'provider_id':body.provider_id,'selection_revision':body.selection_revision}) if self.s.routing.enabled else None
            with self.s.store.connect() as db:
                workflow=self.s.stages.get(db,pid)
                if workflow and workflow['conversation_id']==cid and self.s.supplements.active(workflow):
                    raise Conflict('supplement_bounded_batch_required')
            if self.s.active_for(pid):
                raise Conflict('innovation_loop_wait_for_active_turn')
            if any(v.status in RUNNING for v in self.s.training.list(pid)):
                raise Conflict('innovation_loop_wait_for_active_training')
            goal = self.s.goals.view(cid)
            project = self.s.formal.view(pid)
            selected = self.s.gpu_settings.frozen(cid)
            if selected:boundary['gpu_uuid']=selected.gpu_uuid
            policy=self.s.formal.permissions.view(cid)
            if goal and goal.state not in ('completed','cancelled'):
                cid=self.s.new_conversation(pid,'自主创新研究')['id']
            with self.s.store.connect(True) as db:
                if cid!=source_cid:
                    db.execute('INSERT INTO conversation_permission_settings VALUES(?,?,?,?)',
                               (cid,1,encoded(policy.settings),now()))
                    if selected:
                        db.execute('INSERT INTO conversation_gpu_settings VALUES(?,?,?,?)',
                                   (cid,1,encoded(selected.model_copy(update={'revision':1})),now()))
                doc = self.ledger.create(db, cid, pid, body, baseline, boundary,routing=route)
                self.reserve_project(db,doc,body.max_seconds)
                self.s.stages.autonomous_started(db,source_cid,cid,doc['id'])
                if cid!=source_cid:
                    self.ledger.remember(db,source_cid,'redirect:'+body.request_key,request_payload(body),{'conversation_id':cid})
        await self.bootstrap(doc)
        self.s.goals.start()
        return self.view(cid)

    def reserve_project(self, db, doc, seconds):
        """The user's total-time delegation also funds its Agent headroom; keep past usage."""
        from .formal import StudyBudget
        from .timing import totals
        row=db.execute('SELECT revision,document FROM study_budget_revisions WHERE project_id=? ORDER BY revision DESC LIMIT 1',
                       (doc['project_id'],)).fetchone()
        original=db.execute('SELECT document FROM formal_studies WHERE project_id=?',(doc['project_id'],)).fetchone()
        before=json.loads(row[1] if row else original[0])['budget']
        rows=self.s.store.budget_rows(db,doc['project_id']);usage=totals(rows)
        after=StudyBudget.model_validate({**before,
            'max_wall_seconds':max(before['max_wall_seconds'],math.ceil(usage['budget_seconds']+seconds)),
            'max_turns':max(before['max_turns'],1000)}).model_dump()
        if len(rows)>=after['max_turns']:
            raise Conflict('innovation_loop_project_turn_capacity_exhausted')
        revision=(row[0] if row else 0)+1
        key='loop_budget_'+doc['id']+'_'+str(doc['revision'])
        receipt=dict(at=now(),conversation_id=doc['conversation_id'],source='user_innovation_delegation',
                     loop_id=doc['id'],project_before=before,project_after=after,budget_revision=revision,
                     used_turns=len(rows),used_budget_seconds=usage['budget_seconds'],goal_before=None,goal_after=None)
        db.execute('INSERT INTO study_budget_revisions VALUES(?,?,?)',
                   (doc['project_id'],revision,encoded({'budget':after,'at':now(),'conversation_id':doc['conversation_id'],'source':key})))
        db.execute('INSERT INTO budget_changes VALUES(?,?,?,?)',
                   (doc['project_id'],key,canonical_digest(receipt),encoded(receipt)))

    async def bootstrap(self, doc):
        request = {**doc['request_template'], 'request_key': 'loop_'+doc['id'], 'goal_mode':'continuous',
                   'execution_mode':'research', 'skill_id':'baseline-innovation', 'artifact_ids':[],
                   'text':'在已登记的自主研究委托内，围绕选定基线开展创新，按总时间预算完成设计、实验、分析与下一轮探索。'
                          '沿用冻结主指标与比较规则，优先评估用户建议，保存每轮证据。'}
        try:
            await self.s.submit(doc['conversation_id'], request)
        except Exception as exc:
            with self.s.store.connect(True) as db:
                current = self.ledger.get(db, doc['id'])
                if current['state']=='active':
                    self.ledger.transition(db, current, 'blocked', 'start_'+type(exc).__name__)
            raise

    def bind(self, db, context, turn, request):
        doc = self.ledger.latest(db, turn.conversation_id)
        if doc and request['request_key']=='loop_'+doc['id'] and doc['goal_id'] is None:
            goal = self.s.goals._latest(db, turn.conversation_id)
            doc['goal_id'] = goal['id']
            self.ledger.save(db, doc, 'goal_bound', goal_id=goal['id'])
        # Guidance, goal ownership and this state change commit with the same turn.
        expected=(context or {}).get('goal') or {}
        if (doc and context and not context['automatic'] and context.get('continuous')
            and expected.get('id')==doc.get('goal_id') and expected.get('state')=='waiting_input'
            and doc['conversation_id']==turn.conversation_id and doc['state']=='waiting_input'
            and doc.get('reason') in ('goal_user_choice','agent_needs_input')):
            current=self.s.goals._latest(db,turn.conversation_id)
            if not current or current['id']!=doc['goal_id'] or current['last_turn_id']!=turn.id or current['state']!='active':
                raise Conflict('innovation_loop_goal_changed')
            if remaining_seconds(doc)<=0:raise Conflict('innovation_loop_time_exhausted')
            doc.update(state='active',reason='user_feedback_received')
            self.ledger.save(db,doc,'user_feedback_received',turn_id=turn.id,
                             guidance_id=(request.get('guidance_selection') or {}).get('guidance_id'))


    def for_turn(self, db, tid):
        row = db.execute('''SELECT l.document FROM innovation_loops l JOIN goal_turns t
            ON t.goal_id=json_extract(l.document,'$.goal_id') JOIN turns r ON r.id=t.turn_id
            WHERE t.turn_id=? AND r.conversation_id=l.conversation_id''', (tid,)).fetchone()
        return json.loads(row[0]) if row else None

    def guard_turn(self, tid):
        with self.s.store.connect() as db:
            doc = self.for_turn(db, tid)
            if doc:
                self.ledger.require_active(db, doc['id'])

    def guard_submission(self, cid, automatic, request=None):
        doc = self.current(cid)
        with self.s.store.connect() as db:
            conv=self.s.store.conversation(cid);stage=self.s.stages.get(db,conv['project_id'])
            if stage and stage['conversation_id']==cid and stage['stage_id']=='innovation' and stage.get('innovation_entry_pending') and not doc:
                raise Conflict('innovation_loop_setup_required')
            goal=self.s.goals._latest(db,cid)
            if (not automatic and request and request.get('goal_mode')=='continuous' and doc
                and doc['conversation_id']==cid and goal and doc.get('goal_id')==goal['id']
                and goal['state'] not in ('paused','completed','cancelled')):
                awaiting=(doc['state']=='waiting_input' and doc.get('reason') in ('goal_user_choice','agent_needs_input')
                          and goal['state']=='waiting_input')
                if doc['state']!='active' and not awaiting:raise Conflict('innovation_loop_not_active')
                if remaining_seconds(doc)<=0:raise Conflict('innovation_loop_time_exhausted')

        if automatic and doc and doc['goal_id']==automatic['id']:
            with self.s.store.connect() as db:
                self.ledger.require_active(db, doc['id'])

    def prompt(self, tid):
        with self.s.store.connect() as db:
            doc = self.for_turn(db, tid)
        if not doc:
            return ''
        view=self.view(doc['conversation_id']).model_dump(mode='json')
        view.update(round_count=len(view['rounds']),rounds=view['rounds'][-3:],events=view['events'][:3],
                    resources={'gpu_uuid':doc['boundary']['gpu_uuid'],'memory_gib':doc['boundary']['memory_gib'],
                               'finalization_reserve_seconds':finalization_reserve_seconds(doc),
                               'new_run_admission_seconds':max(0.,view['remaining_seconds']-finalization_reserve_seconds(doc))})
        return '\nHOST AUTONOMOUS INNOVATION DELEGATION (not ordinary report completion): '+encoded(view)+'''
Use pathoreason_dialogue_innovation to inspect, propose, execute and review experiments. The user has authorized
new experiments inside this delegation; do not ask for each candidate, pilot or formal run. Keep every concrete
plan frozen and use the existing training tools for environment/prepare/pilot_prepare/pilot_freeze/repair.
Before execute, propose the new formal experiment with hypothesis and rationale; execute automatically checks
the delegation and any required pilot. Wait with the actual run_id using the normal goal checkpoint, never poll.
After a terminal receipt load innovation-checkpoint, inspect outputs, review this experiment, then propose the
next discriminating direction. Distinguish technical repair from a new scientific experiment. No extra data,
split, features, sealed evaluation, GPU, memory or total time may be added. Suggestions are priorities unless
direction_constraint explicitly limits the search. The original baseline and target never move.
Completed formal experiments in THIS loop may supply declared, hash-bound development outputs
(including copied checkpoints) to later plans. The host resolves their provenance at propose and
rechecks bytes before dispatch; this is not new patient data and needs no extra user approval.
Keep the original patient split. For an unrecognized checkpoint, inspect its completed source
attempt and declared output hash, then correct the reference; never substitute unrelated data.
For confirmation=true use the complete original comparison slots and frozen validation metric. Screening
scores do not satisfy a target. Only a confirmed, comparable result meeting an explicit user target allows
Agent completion before the deadline. With no numeric target, continue exploring until the total budget ends,
even after improvements or several reviewed rounds. A mechanism answer, plateau, failed candidates or a saved
summary do not finish the delegation. New hypotheses inside the frozen boundary already have authority;
do not reclassify another optimization direction as requiring a new delegation or user approval.
minimum_rounds is only a minimum evidence requirement for target completion, never a stopping quota.
If completion is rejected, save a continue checkpoint with the next discriminating experiment. A genuine
platform/input/permission/resource blocker stays blocked, not completed; lack of an idea is not such a blocker.
Use resources.finalization_reserve_seconds and resources.new_run_admission_seconds for the actual host
admission window. The estimated cost of your preferred full experiment is NOT the finalization reserve.
If that candidate does not fit, defer it and choose a smaller scientifically useful experiment, an explicitly
limited screening subset, matched control, or bounded analysis/preparation using existing receipts within
this same delegation. Record the reduced evidence scope and missing replications; incomplete screening
cannot establish a confirmed target. Keep estimates honest; do not lower them merely to pass admission,
change the frozen metric/split, increase allowances, or spend GPU time without a discriminating question.
An unaffordable preferred candidate alone is not a delegation-wide resource blocker and does not justify
asking for more time while useful affordable work remains. Reuse reviews and knowledge instead of
retraining completed units. If the host returns innovation_loop_finalize_with_remaining_time, new training
admission is closed for the actual reserve; finish only bounded, useful analysis and preserve its limitations.
A genuine independent platform/input/permission/resource blocker still stops autonomous work; never poll,
fabricate progress, or override a user stop. At the deadline the host closes admissions and stops model continuation; an already admitted
run may finish its complete frozen matrix within its own experiment/unit budgets. No new formal run after
a pilot, repair/retry, candidate or model analysis is admitted after the deadline. Actual overrun remains charged.
Deliver best comparable model and negative results;
do not begin manuscript work or claim scientific approval. Platform checks numerical receipts, not novelty or
causal scientific validity. Current loop state and remaining time override earlier dialogue and Skill text.
''' + (self.graph.prompt(tid) if doc.get('research_strategy','legacy')=='graph' else '')

    def validate_plan(self, doc, plan, db=None):
        b = doc['boundary']
        if plan['gpu_uuid'] != b['gpu_uuid'] or plan['memory_gib'] > b['memory_gib']:
            raise Conflict('innovation_loop_resource_outside_delegation')
        if plan['evaluation'] != 'development_only' or any(u['phase']!='fit' for u in plan['units']):
            raise Conflict('innovation_loop_validation_only')
        identities = {(f['path'], f['sha256'], f['role'], f['subject_id']) for f in b['inputs']}
        extra = [f for f in plan['inputs']
                 if (f['path'],f['sha256'],f['role'],f['subject_id']) not in identities]
        if db is None:
            with self.s.store.connect() as connection:
                return self.validate_plan(doc, plan, connection)
        origins = derived_inputs(db, doc, extra)
        splits = {(f['path'],f['sha256']) for f in b['splits']}
        files = {f['id']:f for f in plan['inputs']}
        for unit in plan['units']:
            split = files.get(unit.get('split_input_id'))
            if splits and (not split or (split['path'],split['sha256']) not in splits):
                raise Conflict('innovation_loop_patient_split_changed')
        return origins

    def guard_training(self,db,tid,experiment_id,operation):
        if not experiment_id or operation not in ('prepare','repair','pilot_prepare','pilot_freeze','launch','retry','stop'):
            return
        doc=self.for_turn(db,tid)
        if not doc:return
        link=db.execute('SELECT loop_id FROM innovation_loop_experiments WHERE experiment_id=?',(experiment_id,)).fetchone()
        if link and link[0]==doc['id']:return
        experiment=self.s.training.account.get(db,experiment_id,doc['project_id'])
        if (not link and operation in ('prepare','pilot_prepare','pilot_freeze') and experiment.get('goal_id')==doc['goal_id']
                and not experiment['authorized'] and not experiment['run_id']):return
        raise Conflict('innovation_loop_experiment_outside_delegation')

    def launch_guard(self, db, experiment, actor=None):
        row = db.execute('SELECT loop_id,document FROM innovation_loop_experiments WHERE experiment_id=?',
                         (experiment['id'],)).fetchone()
        if actor and actor.get('kind')=='agent':
            owner=self.for_turn(db,actor.get('turn_id'))
            if owner and (not row or row[0]!=owner['id']):
                raise Conflict('innovation_loop_propose_before_execute')
        if not row:
            return
        doc = self.ledger.require_active(db, row[0])
        self.validate_plan(doc, experiment['plan'], db)
        self.graph.validate_launch(db,doc,experiment)
        if science_digest(experiment['plan']) != json.loads(row[1])['science_digest']:
            raise Conflict('innovation_loop_register_new_scientific_experiment')
        require_experiment(db, experiment['id'])

    def admit_run(self, db, experiment):
        """Freeze drain authority atomically with dispatch; never inferred from Agent text."""
        row = db.execute('SELECT loop_id,document FROM innovation_loop_experiments WHERE experiment_id=?',
                         (experiment['id'],)).fetchone()
        if not row:
            return
        loop = self.ledger.require_active(db, row[0])
        other = db.execute('''SELECT 1 FROM training_experiments t JOIN innovation_loop_experiments e ON e.experiment_id=t.id
            WHERE e.loop_id=? AND t.id!=? AND json_extract(t.document,'$.status') IN ('queued','running','waiting_resource','stopping')''',
                           (row[0],experiment['id'])).fetchone()
        if other:
            raise Conflict('innovation_loop_training_still_active')
        member = json.loads(row[1])
        member['admitted_run'] = {k: experiment[k] for k in ('run_id','plan_digest','scope_digest')}
        member['admitted_run']['expires_at'] = time.time()+experiment['budget']['max_wall_seconds']
        member['admitted_run']['loop_used_seconds'] = used_seconds(loop)
        member['admitted_run']['max_seconds'] = experiment['budget']['max_wall_seconds']
        db.execute('UPDATE innovation_loop_experiments SET document=? WHERE experiment_id=?',
                   (encoded(member),experiment['id']))

    def call(self, body):
        row = self.s.training._authority(body)
        with self.s.store.connect() as db:
            doc = self.for_turn(db, row['id'])
        if body.operation=='planning_inspect' or (body.operation=='inspect' and not doc):return self.planning.inspect(row)
        if body.operation=='planning_draft':return self.planning.draft(row,body)
        if body.operation in ('graph_inspect','graph_update') and (body.graph_scope=='project' or (not doc and body.graph_scope!='loop')):
            if body.operation=='graph_inspect':
                from .research_planning import planning_graph_id
                return self.graph.snapshot(row['conversation_id'],loop_id=planning_graph_id(row['project_id'])).model_dump(mode='json')
            return self.planning.mutate(row,body.idempotency_key,body.graph)
        if not doc:
            raise Conflict('innovation_loop_delegation_required')
        if body.operation=='graph_inspect':
            return self.graph.snapshot(doc['conversation_id']).model_dump(mode='json')
        if body.operation=='graph_update':
            if not body.idempotency_key or body.graph is None:raise ValueError('graph_mutation_identity_required')
            return self.graph.mutate(row['id'],body.idempotency_key,body.graph)
        if body.operation=='inspect':
            return self.view(doc['conversation_id']).model_dump(mode='json')
        if not body.idempotency_key or not body.experiment_id:
            raise ValueError('innovation_loop_operation_identity_required')
        payload = body.model_dump(mode='json', exclude={'grant','turn_id'})
        key = 'agent:'+body.idempotency_key
        with self.s.store.connect() as db:
            prior = self.ledger.prior(db, doc['conversation_id'], key, payload)
        if prior:
            return prior
        self.guard_turn(row['id'])
        v = self.s.training.view(body.experiment_id, row['project_id'])
        raw = self.s.training.account.view(v.id, row['project_id'])
        if body.expected_revision != v.revision:
            raise Conflict('training_revision_conflict')
        actor = {'kind':'agent', 'turn_id':row['id'], 'conversation_id':row['conversation_id'], 'loop_id':doc['id']}
        if body.operation=='propose':
            result = self.propose(doc, raw, body)
        elif body.operation=='execute':
            result = self.execute(doc, raw, actor)
        else:
            result = self.review(doc, raw, body)
        with self.s.store.connect(True) as db:
            # A replay returns its recorded receipt, never restarts a paused run.
            prior = self.ledger.prior(db, doc['conversation_id'], key, payload)
            if prior:
                return prior
            self.ledger.remember(db, doc['conversation_id'], key, payload, result)
        return result

    def propose(self, doc, experiment, body):
        if not body.hypothesis or not body.rationale:
            raise ValueError('innovation_loop_hypothesis_and_rationale_required')
        if experiment['plan'].get('purpose','formal') != 'formal' or experiment['authorized'] or experiment['run_id']:
            raise Conflict('innovation_loop_new_unapproved_experiment_required')
        if experiment['conversation_id']!=doc['conversation_id']:
            raise Conflict('innovation_loop_experiment_conversation_mismatch')
        origins = self.validate_plan(doc, experiment['plan'])
        selected=body.comparison_unit_ids or [u['id'] for u in experiment['plan']['units']]
        units=[u for u in experiment['plan']['units'] if u['id'] in set(selected)]
        if len(units)!=len(selected):raise ValueError('innovation_loop_invalid_comparison_units')
        variants={canonical_digest({k:v for k,v in u['parameters'].items() if k not in ('seed','fold','run')}) for u in units}
        if len(variants)!=1:raise ValueError('innovation_loop_select_one_candidate_comparison')
        with self.s.store.connect(True) as db:
            self.ledger.require_active(db, doc['id'])
            binding=self.graph.bind_proposal(db,doc,body)
            old = db.execute('SELECT loop_id,round_id FROM innovation_loop_experiments WHERE experiment_id=?', (experiment['id'],)).fetchone()
            if old:
                if old[0] != doc['id']:
                    raise Conflict('innovation_loop_experiment_already_bound')
                previous=json.loads(db.execute('SELECT document FROM innovation_loop_rounds WHERE id=?',(old[1],)).fetchone()[0])
                if (any(previous[k]!=getattr(body,k) for k in ('hypothesis','rationale','parent_round_id','confirmation'))
                        or previous['comparison_unit_ids']!=selected):
                    raise Conflict('innovation_loop_proposal_changed')
                if binding and previous.get('graph_binding')!=binding:
                    earlier=previous.get('graph_binding');previous['graph_binding']=binding
                    db.execute('UPDATE innovation_loop_rounds SET document=? WHERE id=?',(encoded(previous),previous['id']))
                    self.ledger.save(db,doc,'graph_binding_revised',round_id=previous['id'],previous_binding=earlier,graph_binding=binding)
                return {'round_id':old[1], 'experiment_id':experiment['id'], 'status':'proposed',
                        'derived_inputs':previous.get('derived_inputs', [])}
            if body.parent_round_id and not db.execute('SELECT 1 FROM innovation_loop_rounds WHERE id=? AND loop_id=?',
                                                     (body.parent_round_id,doc['id'])).fetchone():
                raise Conflict('innovation_loop_parent_round_mismatch')
            if body.confirmation:
                parent=db.execute('SELECT document FROM innovation_loop_rounds WHERE id=? AND loop_id=?',
                                  (body.parent_round_id,doc['id'])).fetchone()
                parent=json.loads(parent[0]) if parent else None
                if not parent or parent['state']!='reviewed' or not (parent.get('result') or {}).get('comparable'):
                    raise Conflict('innovation_loop_confirmation_requires_screening')
                earlier=self.s.training.account.get(db,parent['experiment_id'],doc['project_id'])
                if (earlier['plan']['snapshot_id']!=experiment['plan']['snapshot_id'] or
                        earlier['plan']['environment_id']!=experiment['plan']['environment_id'] or
                        [u['parameters'] for u in earlier['plan']['units']]!=[u['parameters'] for u in experiment['plan']['units']]):
                    raise Conflict('innovation_loop_confirmation_candidate_changed')
            item = dict(id=uid('round'), hypothesis=body.hypothesis, rationale=body.rationale,
                        parent_round_id=body.parent_round_id, experiment_id=experiment['id'], state='proposed',
                        baseline_experiment_id=doc['baseline']['experiment_id'], confirmation=body.confirmation,
                        comparison_unit_ids=selected, derived_inputs=origins)
            if binding:item['graph_binding']=binding
            db.execute('INSERT INTO innovation_loop_rounds VALUES(?,?,?)', (item['id'],doc['id'],encoded(item)))
            db.execute('INSERT INTO innovation_loop_experiments VALUES(?,?,?,?)',
                       (experiment['id'],doc['id'],item['id'],encoded({'science_digest':science_digest(experiment['plan']),
                                                                     'derived_inputs':origins})))
            self.ledger.save(db, doc, 'experiment_proposed', round_id=item['id'], experiment_id=experiment['id'],
                             derived_inputs=origins)
        return {'round_id':item['id'], 'experiment_id':experiment['id'], 'status':'proposed', 'derived_inputs':origins}

    def execute(self, doc, experiment, actor):
        training = self.s.training
        with self.s.store.connect() as db:
            if not db.execute('SELECT 1 FROM innovation_loop_experiments WHERE experiment_id=? AND loop_id=?',
                              (experiment['id'],doc['id'])).fetchone():
                raise Conflict('innovation_loop_propose_before_execute')
        from .training_gpu_pilot import required_state
        policy = required_state(experiment)
        if policy and policy['status'] != 'frozen':
            # Agent uses pilot_prepare/freeze, retaining the existing admission checks.
            pilot_id = policy.get('pilot_experiment_id')
            if not pilot_id:
                raise Conflict('innovation_loop_prepare_gpu_pilot_first')
            with self.s.store.connect(True) as db:
                self.launch_guard(db, experiment)
                link = db.execute('SELECT round_id FROM innovation_loop_experiments WHERE experiment_id=?', (experiment['id'],)).fetchone()
                pilot = training.account.get(db, pilot_id, doc['project_id'])
                if pilot['plan']['gpu_pilot']['parent_experiment_id']!=experiment['id']:
                    raise Conflict('innovation_loop_pilot_parent_mismatch')
                self.validate_plan(doc, pilot['plan'], db)
                db.execute('INSERT OR IGNORE INTO innovation_loop_experiments VALUES(?,?,?,?)',
                           (pilot_id,doc['id'],link[0],encoded({'science_digest':science_digest(pilot['plan'])})))
            if pilot['status']=='completed':
                return {'status':'pilot_freeze_required', 'experiment_id':experiment['id'], 'pilot_experiment_id':pilot_id}
            experiment = pilot
        with training.account.db() as db:
            current = training.account.get(db, experiment['id'], doc['project_id'])
            self.launch_guard(db, current)
            if not db.execute('SELECT 1 FROM innovation_loop_experiments WHERE experiment_id=?', (current['id'],)).fetchone():
                raise Conflict('innovation_loop_propose_before_execute')
            if current['status'] in RUNNING or current['status']=='completed':
                return {
                    'experiment_id':current['id'], 'run_id':current['run_id'], 'status':current['status']}
            if current['status'] in ('stopped','cancelled','needs_reconciliation','budget_exhausted'):
                raise Conflict('innovation_loop_explicit_recovery_required')
            left = remaining_seconds(self.ledger.get(db, doc['id']))
            wall,gpu = training.account.usage(db, current['id'])
            if current['budget'] is None:
                proposed = current['plan'].get('proposed_budget') or {}
                reserve=finalization_reserve_seconds(doc)
                if left<=reserve:
                    raise Conflict('innovation_loop_finalize_with_remaining_time')
                # The deadline closes admissions; this finite frozen allowance bounds drain.
                allocation = proposed.get('max_wall_seconds',left-reserve)
                current['budget'] = TrainingBudget(max_wall_seconds=float(wall+allocation),
                    max_gpu_seconds=float(gpu+min(allocation,proposed.get('max_gpu_seconds',allocation))) if current['plan']['gpu_uuid'] else 0.,
                    max_unit_seconds=float(min(allocation,7*86400,proposed.get('max_unit_seconds',allocation))),
                    max_attempts_per_unit=min(3,proposed.get('max_attempts_per_unit',3))).model_dump()
                current['attempt_window'] = {'id':uid('loop_approval'), 'number':1,
                    'approved_revision':current['revision'], 'approved_at':time.time(), 'plan_digest':current['plan_digest']}
            current.update(authorized=True, approved_scope=current['scope_digest'], approved_plan=current['plan'], status='ready',error=None)
            current['revision']+=1
            training.account.save(db,current)
            training.account.event(db,current['id'],'delegation_authorized',actor=actor,loop_id=doc['id'],remaining_seconds=left)
        return training.receipt(training.launch(current['id'], doc['project_id'], actor, current['revision']))

    def review(self, doc, experiment, body):
        if experiment['status'] not in ('completed','failed','stopped','budget_exhausted','cancelled'):
            raise Conflict('innovation_loop_terminal_receipt_required')
        if not body.conclusion or not body.next_action:
            raise ValueError('innovation_loop_conclusion_and_next_action_required')
        with self.s.store.connect() as db:
            membership = db.execute('SELECT round_id FROM innovation_loop_experiments WHERE experiment_id=? AND loop_id=?',
                                    (experiment['id'],doc['id'])).fetchone()
            if not membership:
                raise Conflict('innovation_loop_experiment_not_bound')
            item = json.loads(db.execute('SELECT document FROM innovation_loop_rounds WHERE id=?', (membership[0],)).fetchone()[0])
        if item['experiment_id']!=experiment['id']:
            raise Conflict('innovation_loop_review_formal_experiment')
        score = None
        if experiment['status']=='completed':
            units = [u for u in experiment['plan']['units'] if u['id'] in item['comparison_unit_ids']]
            score = read_metrics(self.s.training, experiment, [u['id'] for u in units], doc['metric'])
            files = {f['id']:f for f in experiment['plan']['inputs']}
            slots = sorted(comparison_slot(u,files) for u in units)
            score['comparable'] = slots == doc['boundary']['comparison_slots']
            score['confirmed'] = item['confirmation'] and score['comparable']
        with self.s.store.connect(True) as db:
            current = self.ledger.require_active(db, doc['id'])
            self.graph.bind_review(db,current,item,body,experiment)
            item.update(state='reviewed', conclusion=body.conclusion, next_action=body.next_action,
                        result=score, experiment_status=experiment['status'], plan_digest=experiment['plan_digest'])
            db.execute('UPDATE innovation_loop_rounds SET document=? WHERE id=?', (encoded(item),item['id']))
            best = current['best_result']
            if score and score['comparable'] and (best is None or
                    score['confirmed'] and not best['confirmed'] or
                    score['confirmed']==best['confirmed'] and
                    (score['mean']>best['mean'] if doc['metric']['direction']=='maximize' else score['mean']<best['mean'])):
                current['best_result']={**score,'round_id':item['id'],'experiment_id':experiment['id'],
                                        'snapshot_id':experiment['plan']['snapshot_id'], 'environment_id':experiment['plan']['environment_id']}
            self.ledger.save(db,current,'experiment_reviewed',round_id=item['id'],result=score)
        return {'round_id':item['id'], 'status':'reviewed', 'result':score, 'next_action':body.next_action}

    def completion(self, db, tid):
        doc = self.for_turn(db, tid)
        if not doc:
            return
        self.ledger.require_active(db, doc['id'])
        rows = [json.loads(r[0]) for r in db.execute('SELECT document FROM innovation_loop_rounds WHERE loop_id=?', (doc['id'],))]
        if sum(r['state']=='reviewed' and r.get('result') is not None for r in rows)<doc.get('minimum_rounds',1):
            raise Conflict('innovation_loop_more_reviewed_rounds_required')
        if not any(r['state']=='reviewed' and (r.get('result') or {}).get('comparable') for r in rows):
            raise Conflict('innovation_loop_reviewed_experiment_required')
        for item in rows:
            if not item.get('result'):continue
            experiment=self.s.training.account.get(db,item['experiment_id'],doc['project_id'])
            if experiment['plan_digest']!=item['plan_digest']:
                raise Conflict('innovation_loop_reviewed_plan_changed')
            verified=read_metrics(self.s.training,experiment,item['comparison_unit_ids'],doc['metric'],
                                  attempts=self.s.training.account.attempts(db,experiment['id']))
            if verified['receipts']!=item['result']['receipts']:
                raise Conflict('innovation_loop_metric_evidence_changed')
        target = doc['baseline']['target']
        if target is None:
            raise Conflict('innovation_loop_budget_remaining_continue')
        eligible = [r['result'] for r in rows if r.get('result') and r['result']['confirmed']]
        met = any(r['mean']>=target if doc['metric']['direction']=='maximize' else r['mean']<=target for r in eligible) if target is not None else False
        if target is not None and not met:
            raise Conflict('innovation_loop_target_not_met_continue')
        if db.execute('''SELECT 1 FROM training_experiments t JOIN innovation_loop_experiments e
            ON t.id=e.experiment_id WHERE e.loop_id=? AND json_extract(t.document,'$.status') IN
            ('queued','running','waiting_resource','stopping')''',(doc['id'],)).fetchone():
            raise Conflict('innovation_loop_training_still_active')

    def settled(self, db, tid, goal):
        doc = self.for_turn(db, tid)
        if not doc or doc['state'] in TERMINAL:
            return
        if goal['state']=='completed':
            self.completion(db,tid)
            self.ledger.transition(db, doc, 'target_met' if doc['baseline']['target'] is not None else 'completed', 'agent_completed_with_receipts')

    def request_stop(self, db, doc, state, reason):
        self.ledger.transition(db,doc,state,reason)
        for row in db.execute('''SELECT t.document FROM training_experiments t
            JOIN innovation_loop_experiments e ON e.experiment_id=t.id WHERE e.loop_id=?''',(doc['id'],)).fetchall():
            experiment = json.loads(row[0])
            if experiment['status'] in RUNNING:
                experiment.update(status='stopping', loop_stop_reason=reason, revision=experiment['revision']+1)
                self.s.training.account.save(db,experiment)
                self.s.training.account.event(db,experiment['id'],'loop_stop_requested',loop_id=doc['id'],reason=reason)
        if doc.get('goal_id'):
            row = db.execute('SELECT document FROM research_goals WHERE id=?',(doc['goal_id'],)).fetchone()
            if row:
                goal=json.loads(row[0]);goal.update(state='paused',reason='innovation_loop_'+reason)
                self.s.goals._save(db,goal,'innovation_loop_stop')

    def close_admissions(self, db, doc):
        self.ledger.transition(db,doc,'finishing','time_exhausted')
        if doc.get('goal_id'):
            row=db.execute('SELECT document FROM research_goals WHERE id=?',(doc['goal_id'],)).fetchone()
            if row:
                goal=json.loads(row[0]);goal.update(state='paused',reason='innovation_loop_deadline_draining',
                    summary='研究时间已到，不再启动新实验；当前已启动实验按冻结计划和训练上限完成后收尾。')
                self.s.goals._save(db,goal,'innovation_loop_deadline_draining')

    async def control(self, cid, body):
        async with self.s.lock:
            self.s.store.conversation(cid,writable=True)
            with self.s.store.connect(True) as db:
                doc=self.ledger.latest(db,cid)
                if not doc:
                    raise Missing('innovation_loop_not_found')
                payload=request_payload(body);key='control:'+body.request_key
                if self.ledger.prior(db,cid,key,payload):
                    return self.view(cid)
                workflow=self.s.stages.get(db,doc['project_id'])
                if workflow and ((workflow.get('handoff') or {}).get('loop_closeout',{}).get('loop_id')==doc['id']
                    or any((x.get('handoff') or {}).get('loop_closeout',{}).get('loop_id')==doc['id'] for x in workflow['history'])):
                    raise Conflict('innovation_loop_stage_closed')
                if doc['revision']!=body.expected_revision:
                    raise Conflict('innovation_loop_revision_conflict')
                reopen = (doc['state']=='completed' and doc.get('reason')=='agent_completed_with_receipts'
                          and doc['baseline']['target'] is None and body.action in ('resume','extend'))
                expired_resume = (doc['state']=='time_exhausted' and body.action=='resume'
                                  and body.additional_seconds is not None)
                if doc['state'] in TERMINAL and not (reopen or expired_resume
                        or body.action=='extend' and doc['state']=='time_exhausted'):
                    raise Conflict('innovation_loop_already_terminal')
                if reopen or expired_resume or doc['state']=='time_exhausted' and body.action=='extend':
                    for row in db.execute('SELECT document FROM innovation_loops WHERE project_id=?',(doc['project_id'],)):
                        other=json.loads(row[0])
                        if other['id']!=doc['id'] and other['state'] not in TERMINAL:
                            raise Conflict('innovation_loop_project_already_active')
                if reopen:
                    if remaining_seconds(doc)<=0 and body.additional_seconds is None:
                        raise Conflict('innovation_loop_not_resumable')
                    goal=self.s.goals._latest(db,cid)
                    if not goal or goal['id']!=doc['goal_id'] or goal.get('continued_in') or goal['state']!='completed':
                        raise Conflict('innovation_loop_goal_changed')
                    previous={'state':doc['state'],'reason':doc['reason'],'goal_summary':goal['summary'],
                              'completion_criteria':goal['completion_criteria'],'completion_scope':goal['completion_scope']}
                    doc.update(state='paused',reason='user_reopened')
                    self.ledger.save(db,doc,'user_reopened',previous=previous,remaining_seconds=remaining_seconds(doc))
                    goal.update(state='paused',reason='innovation_loop_user_reopened',completion_scope='not_complete',
                        completion_criteria=['在原冻结边界和剩余时间内持续探索；仅显式目标确认达标可提前完成。'],
                        summary='用户要求沿用原委托及剩余预算继续；此前总结与结果保留。',
                        next_action='读取已有轮次与负结果，提出并执行下一个范围内优化方向，不重复已完成实验。')
                    goal['user_instructions']=[*goal['user_instructions'],{'source':'innovation_loop_user_reopen',
                        'text':'用户要求沿用此研究及剩余（含明确追加的）预算继续；此前阶段总结不等于整项研究完成。按当前宿主结束规则持续探索，不要求用户重新授权范围内优化方向。'}][-12:]
                    self.s.goals._save(db,goal,'innovation_loop_user_reopened')
                if body.action=='extend' or body.action=='resume' and body.additional_seconds is not None:
                    doc['max_seconds']+=body.additional_seconds
                    if doc['max_seconds']>30*86400:
                        raise ValueError('innovation_loop_budget_limit')
                    if doc['state']=='time_exhausted':doc.update(state='paused',reason='user_extended')
                    self.ledger.save(db,doc,'user_extended',additional_seconds=body.additional_seconds)
                    self.reserve_project(db,doc,remaining_seconds(doc))
                    if doc.get('goal_id'):
                        row=db.execute('SELECT document FROM research_goals WHERE id=?',(doc['goal_id'],)).fetchone()
                        goal=json.loads(row[0]) if row else None
                        if goal and goal['state']=='budget_exhausted':
                            goal.update(state='paused',reason='innovation_loop_extended')
                            self.s.goals._save(db,goal,'innovation_loop_budget_available')
                if body.action=='resume':
                    if doc['state'] not in ('paused','blocked','waiting_input') or remaining_seconds(doc)<=0:
                        raise Conflict('innovation_loop_not_resumable')
                    if self.s.active_for(doc['project_id']):
                        raise Conflict('innovation_loop_wait_for_active_turn')
                    if not doc.get('goal_id') and self.s.routing.enabled:
                        template=self.s.goals.selected_template(doc)
                        hints={k:getattr(body,k) for k in ('provider_id','selection_revision') if getattr(body,k) is not None}
                        self.s.routing.snapshot(doc['project_id'],{**template,**hints})
                        template.update({k:getattr(body,k) for k in ('model','reasoning_effort','output_limit_tokens') if getattr(body,k) is not None})
                        doc['request_template']=template
                    self.ledger.transition(db,doc,'active','user_resumed')
                    if doc.get('goal_id'):
                        from .goals import GoalControl
                        goal=self.s.goals._latest(db,cid)
                        if goal['id']!=doc['goal_id'] or goal.get('continued_in'):
                            raise Conflict('innovation_loop_goal_changed')
                        goal.pop('wait_for',None);goal.pop('wait_started_at',None)
                        self.s.goals.resume_in_transaction(db,goal,GoalControl(expected_revision=goal['revision'],action='resume',
                            provider_id=body.provider_id,selection_revision=body.selection_revision,model=body.model,reasoning_effort=body.reasoning_effort,output_limit_tokens=body.output_limit_tokens))
                        self.s.goals._save(db,goal,'innovation_loop_resume')
                    for row in db.execute('''SELECT t.document FROM training_experiments t JOIN innovation_loop_experiments e
                        ON e.experiment_id=t.id WHERE e.loop_id=?''',(doc['id'],)).fetchall():
                        experiment=json.loads(row[0])
                        if experiment.get('loop_stop_reason') in ('user_pause','user_revised') and experiment['status']=='stopped':
                            experiment.update(status='ready',error=None,revision=experiment['revision']+1)
                            experiment.pop('loop_stop_reason',None);self.s.training.account.save(db,experiment)
                elif body.action=='revise':
                    before={k:doc[k] for k in ('metric','suggestions','direction_constraint')}
                    self.request_stop(db,doc,'pausing','user_revised')
                    if {'target','improvement'} & body.model_fields_set:
                        doc['metric']={**doc['metric'],'target':body.target,'improvement':body.improvement}
                        doc['baseline']={**doc['baseline'],'target':body.target if body.improvement is None else
                            doc['baseline']['metric']['mean']+(1 if doc['metric']['direction']=='maximize' else -1)*body.improvement}
                    for field in ('suggestions','direction_constraint'):
                        if getattr(body,field) is not None:doc[field]=getattr(body,field)
                    self.ledger.save(db,doc,'user_revised',before=before,after={k:doc[k] for k in before})
                elif body.action in ('pause','finish','cancel'):
                    self.request_stop(db,doc,'pausing' if body.action=='pause' else 'finishing',
                                      {'pause':'user_pause','finish':'user_finish','cancel':'user_cancel'}[body.action])
                self.ledger.remember(db,cid,key,payload,{'accepted':True})
        await self.tick()
        if body.action=='resume' and not doc.get('goal_id'):
            await self.bootstrap(doc)
        self.s.goals.start()
        return self.view(cid)

    async def tick(self):
        abort=[];recover=[]
        with self.s.store.connect(True) as db:
            docs=[json.loads(r[0]) for r in db.execute('SELECT document FROM innovation_loops')]
            for doc in docs:
                if doc['state'] in TERMINAL or doc['state']=='paused':
                    continue
                if doc['state'] in ('active','blocked','waiting_input') and remaining_seconds(doc)<=0:
                    self.close_admissions(db,doc)
                if doc['state'] in ('active','waiting_input') and doc.get('goal_id'):
                    row=db.execute('SELECT document FROM research_goals WHERE id=?',(doc['goal_id'],)).fetchone()
                    goal=json.loads(row[0]) if row else None
                    if goal and goal['state']=='paused':
                        self.request_stop(db,doc,'pausing','user_pause')
                    elif goal and goal['state'] in ('blocked','waiting_input','budget_exhausted'):
                        state='waiting_input' if goal['state']=='waiting_input' else 'blocked'
                        reason=goal.get('reason') or 'goal_blocked'
                        if doc['state']!=state or doc.get('reason')!=reason:self.ledger.transition(db,doc,state,reason)
                        if goal.get('reason')=='context_window_requires_compaction_or_handoff':
                            recover.append((doc['conversation_id'],goal['id'],goal['revision']))
                if doc['state'] in ('pausing','finishing'):
                    abort.extend(r[0] for r in db.execute('''SELECT t.id FROM turns t JOIN goal_turns g ON g.turn_id=t.id
                        WHERE g.goal_id=? AND t.status IN ('queued','running','interrupt_requested','recovery_required')''',(doc.get('goal_id'),)))
        for tid in abort:
            await self.s.interrupt(tid)
        from .goals import GoalRecoveryInput
        for cid,gid,revision in recover:
            try:
                await self.s.goals.recover_context(cid,GoalRecoveryInput(goal_id=gid,expected_revision=revision,action='new_conversation'))
            except (Conflict,Missing):
                pass  # Retain the actual blocker; unknown recovery is never replayed.
            except Exception as exc:
                with self.s.store.connect(True) as db:
                    current=self.ledger.latest(db,cid)
                    if current and current['state']=='blocked':
                        current['reason']='context_handoff_'+type(exc).__name__
                        self.ledger.save(db,current,'context_handoff_failed',error=type(exc).__name__)
        for doc in docs:
            if doc['state'] not in ('pausing','finishing'):
                continue
            # Reconcile supervisors before freezing pause time. Unknown execution remains visible.
            with self.s.store.connect() as db:
                ids=[r[0] for r in db.execute('SELECT experiment_id FROM innovation_loop_experiments WHERE loop_id=?',(doc['id'],))]
            for eid in ids:
                self.s.training.account.reconcile(eid)
            with self.s.store.connect(True) as db:
                current=self.ledger.get(db,doc['id'])
                if current['revision']!=doc['revision']:
                    continue
                running=db.execute('''SELECT 1 FROM training_experiments t JOIN innovation_loop_experiments e ON e.experiment_id=t.id
                    WHERE e.loop_id=? AND json_extract(t.document,'$.status') IN ('queued','running','waiting_resource','stopping')''',(doc['id'],)).fetchone()
                active=db.execute('''SELECT 1 FROM turns t JOIN goal_turns g ON g.turn_id=t.id
                    WHERE g.goal_id=? AND t.status IN ('queued','running','interrupt_requested','recovery_required')''',(doc.get('goal_id'),)).fetchone()
                if running or active:
                    continue
                state='paused' if current['state']=='pausing' else {
                    'time_exhausted':'time_exhausted','user_cancel':'cancelled','user_finish':'completed'}[current['reason']]
                self.ledger.transition(db,current,state,current['reason'])
                if state!='paused' and current.get('goal_id'):
                    row=db.execute('SELECT document FROM research_goals WHERE id=?',(current['goal_id'],)).fetchone()
                    if row:
                        goal=json.loads(row[0]);goal.update(state={'cancelled':'cancelled','time_exhausted':'budget_exhausted','completed':'completed'}[state],
                            reason='innovation_loop_'+current['reason'],completion_scope='not_complete',
                            summary='自主研究总时间已用完，已有结果和消耗保留。' if state=='time_exhausted' else '用户已结束自主研究，已有结果和消耗保留。')
                        self.s.goals._save(db,goal,'innovation_loop_settled')
