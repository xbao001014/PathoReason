"""Evidence-preserving supplemental batches. Reuse goals, training and transfers.

No new execution authority is granted by selecting questions. Concrete training
still uses the existing user-reviewed plan/budget path. No old loop is reopened.
"""
import json
from .contracts import Conversation, canonical_digest
from .persistence import Conflict, Missing, encoded, now, uid
from .supplement_contracts import SupplementQuestion, SupplementFinding, SupplementView


class Supplements:
    def __init__(self, service): self.s=service

    def active(self,w):
        b=(w or {}).get('supplement')
        return b if b and b['status'] in ('active','ready') and w['stage_id']=='innovation' else None

    def options(self,w):
        if w['stage_id']!='analysis' or w['status']!='ready':return []
        p=w['handoff'];report=p.get('agent_report') or p.get('host_report') or {}
        return [SupplementQuestion(id='q_'+canonical_digest([p['digest'],i,text])[:24],text=text)
                for i,text in enumerate(report.get('open_questions',[]))]

    def experiments(self,db,b,formal=True):
        return [json.loads(r[0]) for r in db.execute("SELECT document FROM training_experiments WHERE json_extract(document,'$.conversation_id') IN ("+
                ','.join('?' for _ in b['conversation_ids'])+') ORDER BY rowid',b['conversation_ids'])
                if not formal or json.loads(r[0])['plan'].get('purpose','formal')=='formal']

    def snapshot(self,db,b,*,verify=False):
        result=[];completed=0;unresolved=False
        for e in self.experiments(db,b,formal=False):
            attempts=self.s.training.account.attempts(db,e['id'])
            if verify:
                from .training_files import canonical,relative,file_digest
                for a in attempts:
                    if a['status']!='completed':continue
                    try:
                        output=canonical(a['output'])
                        for name,sha in a.get('files',{}).items():
                            if file_digest(output/relative(name))!=sha:raise ValueError('changed output')
                    except (ValueError,OSError):raise Conflict('supplement_output_evidence_changed') from None
            fits={a['unit_id'] for a in attempts if a['status']=='completed' and a.get('phase')=='fit'}
            purpose=e['plan'].get('purpose','formal')
            completed+=len(fits) if purpose=='formal' else 0
            unresolved |= e['status'] in ('queued','running','waiting_resource','stopping','needs_reconciliation') or any(a['status'] in ('running','unknown') for a in attempts)
            result.append({k:e.get(k) for k in ('id','run_id','status','plan_digest','scope_digest','budget')} |
                          {'task_id':e['plan']['task_id'],'snapshot_id':e['plan']['snapshot_id'],
                           'environment_id':e['plan']['environment_id'],'evaluation':e['plan']['evaluation'],
                           'purpose':purpose,'completed_fit_units':len(fits) if purpose=='formal' else 0,'attempts_digest':canonical_digest(attempts)})
        return {'experiments':result,'completed_fit_units':completed,'unresolved':unresolved}

    def view(self,db,w):
        b=w.get('supplement')
        if not b:return None
        snap=self.snapshot(db,b);blocker='stage_training_not_terminal' if snap['unresolved'] else b.get('auto_return_error')
        return SupplementView(**{k:b[k] for k in ('id','request_key','number','status','origin_conversation_id','origin_analysis_digest',
            'conversation_id','analysis_version','questions')},analysis_conversation_id=b.get('analysis_conversation_id'),
            findings=b.get('findings',[]),experiments=sum(e['purpose']=='formal' for e in snap['experiments']),completed_fit_units=snap['completed_fit_units'],
            can_return=self.active(w) is not None and not snap['unresolved'],return_blocker=blocker)

    async def idle(self,cid):
        conv=self.s.store.conversation(cid,writable=True)
        if self.s.active_for(conv['project_id']):raise Conflict('stage_active_turn')
        await self.s.context.ensure_other_operations_idle(conv['project_id'])
        if conv['native_session']:
            if (await self.s.runtime.status(conv['directory'])).get(conv['native_session'],{}).get('type','idle')!='idle':raise Conflict('runtime_busy')
            if await self.s.formal.pending(cid):raise Conflict('permission_settings_turn_active')
        return conv

    def copy_settings(self,db,source,dest):
        for table in ('conversation_permission_settings','conversation_gpu_settings'):
            row=db.execute('SELECT revision,document FROM '+table+' WHERE conversation_id=? ORDER BY revision DESC LIMIT 1',(source,)).fetchone()
            if row:db.execute('INSERT INTO '+table+' VALUES(?,?,?,?)',(dest,row['revision'],row['document'],now()))

    async def start(self,cid,body):
        choice=canonical_digest(body.model_dump(mode='json',exclude={'request_key'}))
        async with self.s.lock:
            self.s.formal.mode(cid);conv=self.s.store.conversation(cid,writable=True)
            with self.s.store.connect() as db:
                prior=db.execute('SELECT destination,document FROM research_stage_transfers WHERE source_conversation=? AND revision=?',(cid,body.expected_revision)).fetchone()
                if prior:
                    rec=json.loads(prior[1])
                    if rec.get('transition_kind')!='supplement_start' or rec.get('choice_digest')!=choice:raise Conflict('stage_switch_choice_changed')
                    return self.s.stages.view(prior[0])
                w=self.s.stages.get(db,conv['project_id']);g=self.s.goals._latest(db,cid)
                if not w or w['conversation_id']!=cid or w['revision']!=body.expected_revision or w['stage_id']!='analysis' or w['status']!='ready':raise Conflict('stage_changed')
                if not g or g['revision']!=body.expected_goal_revision or g['state']!='waiting_input' or g.get('reason')!='stage_handoff_ready':raise Conflict('stage_goal_changed')
                options={q.id:q.model_dump() for q in self.options(w)}
                if any(k not in options for k in body.question_ids):raise Conflict('supplement_question_changed')
                questions=[options[k] for k in body.question_ids]
                if body.question_text:questions.append({'id':'q_'+canonical_digest([w['handoff']['digest'],body.question_text])[:24],'text':body.question_text})
            await self.idle(cid)
            self.s.stages.verify_handoff(conv['project_id'],w['handoff'])
            number=1+sum(h['kind']=='supplement_requested' for h in w['history'])
            dest=Conversation(id=uid('conv'),project_id=conv['project_id'],title=f'补充实验 · 第 {number} 批',status='open',active_runtime_binding_id=uid('bind'),created_at=now())
            with self.s.store.connect(True) as db:
                current=self.s.stages.get(db,conv['project_id']);goal=self.s.goals._latest(db,cid)
                if current['revision']!=w['revision'] or goal['revision']!=g['revision']:raise Conflict('stage_changed')
                self.s.store.check_conversation(db,cid,writable=True);self.s.stages.idle_training(db,conv['project_id'])
                db.execute('INSERT INTO conversations VALUES(?,?,?,?,?)',(dest.id,dest.project_id,encoded(dest),None,conv['directory']))
                self.copy_settings(db,cid,dest.id)
                b={'id':uid('supp'),'number':number,'status':'active','origin_conversation_id':cid,
                   'origin_analysis_digest':w['handoff']['digest'],'analysis_version':w.get('analysis_version',1),
                   'conversation_id':dest.id,'conversation_ids':[dest.id],'questions':questions,'notes':body.notes,
                   'source_analysis':w['handoff'],'auto_return':True,'created_at':now(),'request_key':body.request_key}
                record={'source_goal':dict(goal),'package':w['handoff'],'conversation_id':dest.id,
                        'transition_kind':'supplement_start','choice_digest':choice,'supplement_id':b['id']}
                db.execute('INSERT INTO research_stage_transfers VALUES(?,?,?,?)',(cid,w['revision'],dest.id,encoded(record)))
                goal.update(conversation_id=dest.id,continued_from=cid,continued_in=None,state='active',reason='supplement_requested',
                    wait_for=None,blocker=None,stagnant_turns=0,completion_scope='not_complete',
                    objective='围绕用户选定问题形成并完成一批有边界的补充实验，逐项记录结果与未完成事项，随后返回结果分析。',
                    completion_criteria=['先登记明确对照、判断标准、数据范围与预算的补充方案。',
                                         '训练沿用现有方案审阅和预算授权；每个选定问题都有带来源的结果或未执行说明。'],
                    next_action='读取来源分析与选定问题，形成具体补充方案并登记到训练栏；用户审阅训练范围与预算后再执行。',
                    context_transfer={'source_conversation':cid,'stage_handoff':w['handoff']},
                    request_template={**goal['request_template'],'skill_id':None})
                goal['user_instructions']=[*goal.get('user_instructions',[]),{'source':'supplement_choice','text':
                    '用户选定的补充问题：'+encoded(questions)+'。补充要求：'+body.notes+
                    '。先形成方案，训练仍按具体方案与预算审阅；不恢复旧自主循环或扩大数据/测试范围。完成后自动回到分析，保留旧分析和所有消耗。'}][-12:]
                db.execute('UPDATE research_goals SET conversation_id=? WHERE id=?',(dest.id,goal['id']))
                self.s.goals._save(db,goal,'supplement_requested')
                w['history'].append({'kind':'supplement_requested','stage_id':'analysis','conversation_id':cid,'destination':dest.id,
                                     'handoff':w['handoff'],'supplement_id':b['id'],'at':now()})
                w.update(stage_id='innovation',conversation_id=dest.id,status='active',handoff=None,supplement=b,
                         innovation_mode='guided',innovation_entry_pending=False)
                self.s.stages.save(db,w,'supplement_requested')
        self.s.goals.start()
        return self.s.stages.view(dest.id)

    def validate(self,db,w,h):
        self.verify_source(w)
        b=self.active(w)
        if not b:
            if h.supplement_findings:raise ValueError('supplement_not_active')
            return False
        findings=h.supplement_findings or []
        if {f.question_id for f in findings}!={q['id'] for q in b['questions']} or len(findings)!=len(b['questions']):raise ValueError('supplement_findings_required')
        experiments=self.experiments(db,b)
        known={e['run_id']:e for e in experiments if e.get('run_id')}
        if any(r not in known for r in h.training_run_ids):raise Conflict('supplement_run_outside_batch')
        for f in findings:
            if any(r not in h.training_run_ids for r in f.training_run_ids):raise ValueError('supplement_finding_run_missing')
            if f.status in ('supported','not_supported') and not f.training_run_ids:raise ValueError('supplement_test_receipt_required')
            if f.status in ('supported','not_supported') and any(known[r]['status']!='completed' for r in f.training_run_ids):raise Conflict('supplement_complete_run_required')
        return True

    def verify_source(self,w):
        b=(w or {}).get('supplement')
        if b and w['stage_id']=='analysis' and b['status']=='returned':
            self.s.stages.verify_handoff(w['project_id'],b['source_analysis'])

    def attach(self,w,package):
        b=self.active(w)
        if not b:
            prior=w.get('supplement')
            if prior and w['stage_id']=='analysis' and prior['status']=='returned':
                package.update(source_analysis=prior['source_analysis'],supplement_id=prior['id'],
                               supplement_questions=prior['questions'],supplement_findings=prior.get('findings',[]))
            return
        package['supplement_id']=b['id'];package['source_analysis']=b['source_analysis']
        package['supplement_questions']=b['questions']
        package['supplement_findings']=package['agent_report'].get('supplement_findings',[])
        b.update(status='ready',findings=package['supplement_findings'])
        b.pop('auto_return_error',None)

    def return_goal(self,w,goal,dest):
        b=self.active(w)
        if not b:return False
        version=b['analysis_version']+1
        goal.update(objective=f'基于原分析及第 {b["number"]} 批补充结果，完成结果分析 v{version} 与科学审核，逐项更新主张和证据。',
            completion_scope='not_complete',blocker=None,completion_criteria=['保留原分析版本，核对补充回执并更新问题—结果—主张对应关系。',
            '区分支持、不支持、仍不确定与未执行；完成新的分析交付，不将交接或内部结果当作独立科学批准。'])
        goal['request_template']={**goal['request_template'],'skill_id':None}
        goal['user_instructions']=[*goal.get('user_instructions',[]),{'source':'supplement_return','text':
            '按创建补充批次时用户选择的自动返回流程，合并补充结果形成新版分析；保留旧版及所有负结果。原问题未获支持也应正常收口，不继续无边界探索。'}][-12:]
        b.update(status='returned',analysis_conversation_id=dest)
        w['analysis_version']=version
        return True

    async def finish(self,cid,body):
        """Explicit early return, including zero/failed/unreviewed experiments.

        Builds a host receipt index, never an Agent scientific completion claim.
        An idle check and exact hashes still gate the standard stage transfer.
        """
        signature=canonical_digest(body.model_dump(mode='json'))
        async with self.s.lock:
            conv=self.s.store.conversation(cid,writable=True)
            with self.s.store.connect() as db:
                prior_transfer=db.execute("SELECT destination,document FROM research_stage_transfers WHERE source_conversation=? AND json_extract(document,'$.supplement_return_request.key')=?",(cid,body.request_key)).fetchone()
                if prior_transfer:
                    rec=json.loads(prior_transfer[1])['supplement_return_request']
                    if rec['digest']!=signature:raise Conflict('supplement_request_conflict')
                    return self.s.stages.view(prior_transfer[0])
                w=self.s.stages.get(db,conv['project_id']);b=(w or {}).get('supplement')
                prior=(b or {}).get('return_request')
                if prior and prior['key']==body.request_key:
                    if prior['digest']!=signature:raise Conflict('supplement_request_conflict')
                    prepared=prior['revision']
                else:
                    if not self.active(w) or w['conversation_id']!=cid or w['revision']!=body.expected_revision:raise Conflict('stage_changed')
                    goal=self.s.goals._latest(db,cid)
                    if not goal or goal['revision']!=body.expected_goal_revision:raise Conflict('stage_goal_changed')
                    prepared=None
            if prepared is None:
                await self.idle(cid)
                self.s.stages.verify_handoff(conv['project_id'],b['source_analysis'])
                with self.s.store.connect(True) as db:
                    current=self.s.stages.get(db,conv['project_id']);g=self.s.goals._latest(db,cid)
                    if current['revision']!=w['revision'] or g['revision']!=goal['revision']:raise Conflict('stage_changed')
                    self.s.store.check_conversation(db,cid,writable=True);self.s.stages.idle_training(db,conv['project_id'])
                    snap=self.snapshot(db,b,verify=True)
                    if snap['unresolved']:raise Conflict('stage_training_not_terminal')
                    if w['status']!='ready':
                        from .goals import GoalEvidence
                        refs={}
                        for row in db.execute("SELECT t.conversation_id,g.checkpoint FROM goal_turns g JOIN turns t ON t.id=g.turn_id WHERE t.conversation_id IN ("+','.join('?' for _ in b['conversation_ids'])+") AND g.processed=1 AND t.status='completed' AND g.checkpoint IS NOT NULL ORDER BY t.created_at DESC",b['conversation_ids']):
                            if row[0] not in b['conversation_ids']:continue
                            for ref in json.loads(row[1]).get('verified_evidence',[]):
                                if ref['kind']=='artifact' and ref['id'] not in refs and len(refs)<24:refs[ref['id']]=ref
                        evidence=self.s.goals.evidence(conv['project_id'],GoalEvidence(artifact_ids=list(refs)))
                        if evidence!=list(refs.values()):raise Conflict('stage_evidence_changed')
                        findings=[{'question_id':q['id'],'status':'inconclusive' if snap['completed_fit_units'] else 'not_tested',
                                   'summary':'用户结束本批；已有执行回执保留，具体问题的结论由返回后的分析核对。','training_run_ids':[]} for q in b['questions']]
                        source=self.s.store.turn(g['last_turn_id'])
                        package={'schema':'research-stage-handoff/1','project_id':conv['project_id'],'source_conversation':cid,
                            'source_turn_id':g['last_turn_id'],'source_turn_status':source['status'],'source_goal_id':g['id'],
                            'source_stage':'innovation','source':'user_requested_supplement_return','supplement_id':b['id'],
                            'source_config_digest':json.loads(source['document'])['config_digest'],
                            'host_report':{'summary':f"用户结束第 {b['number']} 批补充实验：{snap['completed_fit_units']} 个正式拟合单元已完成，待分析结果如实保留。",
                                'decisions':['按用户选择返回分析，保留未执行和未确定的问题。'],
                                'limitations':['平台只整理现有回执，未对补充问题作科学判定。'],
                                'open_questions':[q['text'] for q in b['questions']],
                                'next_action':'核对本批回执与已有分析，形成新版结果分析；未执行或无充分证据的问题继续保留。'},
                            'source_analysis':b['source_analysis'],'verified_evidence':evidence,
                            'supplement_questions':b['questions'],
                            'training_references':snap['experiments'],'supplement_findings':findings,
                            'supplement_receipts_digest':canonical_digest(snap),'scientific_approval':False,'created_at':now()}
                        package['digest']=canonical_digest(package)
                        w.update(status='ready',handoff=package);b.update(status='ready',findings=findings)
                    g.update(state='waiting_input',reason='stage_handoff_ready',wait_for=None,blocker=None)
                    self.s.goals._save(db,g,'user_requested_supplement_return')
                    b['return_request']={'key':body.request_key,'digest':signature,'revision':w['revision']+1}
                    b.pop('auto_return_error',None)
                    self.s.stages.save(db,w,'user_requested_supplement_return')
                    prepared=w['revision']
        from .stages import StageSwitch
        return await self.s.stages.switch(cid,StageSwitch(expected_revision=prepared))

    def verify(self,db,w,package):
        b=self.active(w)
        if not b or package.get('supplement_id')!=b['id']:raise Conflict('supplement_changed')
        snap=self.snapshot(db,b,verify=True)
        if package.get('supplement_receipts_digest') and canonical_digest(snap)!=package['supplement_receipts_digest']:
            raise Conflict('stage_evidence_changed')

    async def tick(self):
        if not self.s.routing.enabled and self.s.store.active():return
        with self.s.store.connect() as db:
            rows=[json.loads(r[0]) for r in db.execute('SELECT document FROM research_workflows')]
        for w in rows:
            if self.s.active_for(w['project_id']):continue
            b=self.active(w)
            if not b or b['status']!='ready' or w['status']!='ready' or not b['auto_return'] or b.get('auto_return_error'):continue
            with self.s.store.connect() as db:g=self.s.goals._latest(db,w['conversation_id'])
            if not g or g['state']!='waiting_input' or g.get('reason')!='stage_handoff_ready':continue
            from .stages import StageSwitch
            try:await self.s.stages.switch(w['conversation_id'],StageSwitch(expected_revision=w['revision']),_supplement_auto=True)
            except (Conflict,Missing,ValueError,OSError) as exc:
                reason=str(exc) if isinstance(exc,Conflict) else 'supplement_return_verification_failed'
                if reason in ('runtime_busy','stage_active_turn','context_operation_active','permission_settings_turn_active','stage_training_not_terminal'):continue
                with self.s.store.connect(True) as db:
                    current=self.s.stages.get(db,w['project_id'])
                    if current['revision']==w['revision']:
                        current['supplement']['auto_return_error']=reason
                        self.s.stages.save(db,current,'supplement_return_blocked')

    def prompt(self,w):
        b=self.active(w)
        if not b:return ''
        return '\nBOUNDED SUPPLEMENTAL BATCH: '+encoded({k:b[k] for k in ('id','number','analysis_version','questions','notes','origin_analysis_digest')})+'''
The user selected these questions, not a new open-ended innovation search. Read the incoming analysis and
first check which can be addressed with existing evidence. Audit/report corrections need no new fit;
use reviewed_existing with verified report/artifact evidence and a precise explanation, not a new experiment.
For remaining questions form one concrete discriminating plan: controls, decision criteria, data/evaluation boundaries and budget.
Use existing task-code and training preparation tools, then the existing Training plan/budget UI for launch.
Question selection is not training authorization. Do not ask again to select these questions or create an
autonomous loop. Routine preparation, receipt-driven continuation and in-scope technical repairs are automatic.
Do not change old splits, features, test exposure, datasets or resource limits. Scope changes need a concrete
user decision; record unaffordable/unavailable items as not_tested rather than polling or inventing results.
When handing off this ENTIRE batch, include stage_handoff.supplement_findings with exactly one item per question:
{question_id,status:supported|not_supported|inconclusive|not_tested|reviewed_existing,summary,training_run_ids}.
Use only completed public formal runs FROM THIS batch for tested findings; include those runs in the handoff's
training_run_ids. A negative or inconclusive result is valid; scientific approval remains separate. Record
unexecuted questions honestly. Preserve old reports and write new versioned files/artifacts.
After the successful handoff the host returns to analysis automatically under the user's original choice.
Do not ask for another return confirmation, start manuscript work, reopen an old loop or expand the question list.
'''
