"""Five-stage research workflow; explicit, evidence-bound conversation handoffs."""
import json
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .contracts import Conversation, Identifier, canonical_digest
from .persistence import ACTIVE, Conflict, Missing, encoded, now, uid
from .supplement_contracts import SupplementFinding,SupplementQuestion,SupplementView
from .research_link_contracts import ResearchContext
from .research_tasks import profile_stages,task_context

StageId = Literal['data','baseline','innovation','analysis','manuscript']
STAGES = [('data','数据准备'),('baseline','基线方案确定与基线实验'),('innovation','创新方案确认与创新实验'),('analysis','结果分析与科学审核'),('manuscript','稿件部分')]

class StageHandoff(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    stage_id:StageId
    workflow_revision:int=Field(ge=1)
    summary:str=Field(min_length=1,max_length=1600)
    decisions:list[str]=Field(default_factory=list,max_length=8)
    limitations:list[str]=Field(default_factory=list,max_length=8)
    open_questions:list[str]=Field(default_factory=list,max_length=8)
    next_action:str=Field(min_length=1,max_length=1200)
    training_run_ids:list[Identifier]=Field(default_factory=list,max_length=12)
    supplement_findings:list[SupplementFinding]|None=Field(default=None,max_length=17)
    research_context:ResearchContext|None=Field(default=None,exclude_if=lambda value:value is None)
    @model_validator(mode='after')
    def bounded(self):
        if any(not s.strip() or len(s)>600 for s in self.decisions+self.limitations+self.open_questions):raise ValueError('stage_handoff_text_invalid')
        return self

class StageAssign(BaseModel):
    model_config=ConfigDict(extra='forbid')
    stage_id:StageId='data'

class StageSwitch(BaseModel):
    model_config=ConfigDict(extra='forbid')
    expected_revision:int=Field(ge=1)
    innovation_mode:Literal['guided','autonomous']|None=None
    innovation_preferences:str=Field(default='',max_length=4000)

class ResearchStageView(BaseModel):
    project_id:str
    revision:int
    stage_id:StageId
    stage_label:str
    conversation_id:str
    status:Literal['active','ready','completed']
    next_stage_id:StageId|None=None
    next_stage_label:str|None=None
    handoff:dict|None=None
    history:list[dict]=Field(default_factory=list)
    incoming_handoff:dict|None=None
    scientific_approval:Literal[False]=False
    manuscript_review:dict|None=None
    can_open_conversation:bool=False
    innovation_mode:Literal['guided','autonomous']|None=None
    innovation_entry_pending:bool=False
    innovation_preferences:str=''
    supplement:SupplementView|None=None
    supplement_questions:list[SupplementQuestion]=Field(default_factory=list)
    analysis_version:int=1
    stage_count:int=5
    workflow_template:str='legacy-mil/1'
    stage_position:int=1
    stage_ids:list[StageId]=Field(default_factory=list)
    stage_labels:dict[str,str]=Field(default_factory=dict)

class Stages:
    def __init__(self,s):
        self.s=s
        with s.store.connect() as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS research_workflows(project_id TEXT PRIMARY KEY,document TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS research_stage_events(id INTEGER PRIMARY KEY AUTOINCREMENT,project_id TEXT NOT NULL,document TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS research_stage_relocations(source_conversation TEXT NOT NULL,revision INTEGER NOT NULL,project_id TEXT NOT NULL,destination TEXT NOT NULL,document TEXT NOT NULL,PRIMARY KEY(source_conversation,revision));
CREATE TABLE IF NOT EXISTS research_stage_transfers(source_conversation TEXT NOT NULL,revision INTEGER NOT NULL,destination TEXT NOT NULL,document TEXT NOT NULL,PRIMARY KEY(source_conversation,revision));''')
    def get(self,db,pid):
        row=db.execute('SELECT document FROM research_workflows WHERE project_id=?',(pid,)).fetchone()
        return json.loads(row[0]) if row else None
    def save(self,db,w,event):
        w['revision']+=1
        db.execute('INSERT OR REPLACE INTO research_workflows VALUES(?,?)',(w['project_id'],encoded(w)))
        db.execute('INSERT INTO research_stage_events(project_id,document) VALUES(?,?)',(w['project_id'],encoded({'at':now(),'event':event,'workflow':w})))
    def initialize(self,db,pid,cid,stage='data',source='project_creation'):
        if self.get(db,pid):raise Conflict('stage_workflow_already_registered')
        w={'project_id':pid,'revision':0,'stage_id':stage,'conversation_id':cid,'status':'active','handoff':None,'history':[],'source':source}
        self.save(db,w,'stage_initialized');return w
    def bind_task_profile(self,pid,profile,task_id=None):
        """Opt-in preparation binding; never converts an already executed study."""
        with self.s.store.connect(True) as db:
            w=self.get(db,pid)
            if not w or w['stage_id'] not in ('data','baseline') or w['status']!='active' or w.get('research_profile'):
                return {'applied':False,'reason':'existing_workflow_preserved'}
            if db.execute('SELECT 1 FROM training_attempts a JOIN training_experiments e ON e.id=a.experiment_id WHERE e.project_id=? LIMIT 1',(pid,)).fetchone():
                return {'applied':False,'reason':'executed_workflow_preserved'}
            candidate={**w,'research_profile':profile}
            profile_stages(candidate,STAGES)
            w['research_profile']=profile
            if task_id:w['research_task_id']=task_id
            self.save(db,w,'research_task_profile_bound')
            return {'applied':True,'workflow_revision':w['revision'],
                    'workflow':profile['workflow'],'note':'Use this current workflow revision for the stage handoff.'}
    def view(self,cid):
        conv=self.s.store.conversation(cid)
        with self.s.store.connect() as db:
            w=self.get(db,conv['project_id'])
            if not w:return None
            incoming=db.execute('SELECT document FROM research_stage_transfers WHERE destination=? ORDER BY rowid DESC LIMIT 1',(cid,)).fetchone()
            goal=self.s.goals._latest(db,cid)
            relocation=db.execute('SELECT document FROM research_stage_relocations WHERE destination=? ORDER BY rowid DESC LIMIT 1',(cid,)).fetchone()
            if relocation:incoming=relocation
            can_open=w['conversation_id']==cid and w['status']!='ready' and bool(goal and goal['state'] in ('completed','cancelled')) and not self.s.manuscripts.get(db,conv['project_id'])['pending']
            package=json.loads(incoming[0])['package'] if incoming else ((goal or {}).get('context_transfer') or {}).get('stage_handoff')
            supplement=self.s.supplements.view(db,w)
            questions=self.s.supplements.options(w)
        stages=profile_stages(w,STAGES)
        idx=[k for k,_ in stages].index(w['stage_id'])
        label=f"补充实验 · 第 {supplement.number} 批" if self.s.supplements.active(w) else stages[idx][1]
        if w['stage_id']=='analysis' and w.get('analysis_version',1)>1:label+=f" · v{w['analysis_version']}"
        return ResearchStageView(**{k:v for k,v in w.items() if k in ResearchStageView.model_fields and k not in ('history','supplement')},history=[{k:v for k,v in x.items() if k!='handoff'} for x in w['history']],stage_label=label,supplement=supplement,supplement_questions=questions,
            next_stage_id=stages[idx+1][0] if idx<len(stages)-1 else None,next_stage_label=stages[idx+1][1] if idx<len(stages)-1 else None,
            stage_count=len(stages),workflow_template=(w.get('research_profile') or {}).get('workflow',{}).get('template_id','legacy-mil/1'),
            stage_position=idx+1,stage_ids=[k for k,_ in stages],stage_labels=dict(stages),
            incoming_handoff=package,can_open_conversation=can_open,manuscript_review=self.s.manuscripts.view(cid) if w['stage_id']=='manuscript' and w['conversation_id']==cid else None)
    async def assign(self,cid,body):
        async with self.s.lock:
            conv=self.s.formal.mode(cid);self.s.store.conversation(cid,writable=True)
            if self.s.active_for(conv['project_id']):raise Conflict('stage_active_turn')
            with self.s.store.connect(True) as db:self.initialize(db,conv['project_id'],cid,body.stage_id,'user_stage_assignment')
        return self.view(cid)
    def idle_training(self,db,pid):
        for row in db.execute('SELECT document FROM training_experiments WHERE project_id=?',(pid,)):
            if json.loads(row[0])['status'] in ('queued','running','waiting_resource','stopping','needs_reconciliation'):
                raise Conflict('stage_training_not_terminal')
    def validate(self,db,row,body):
        h=body.stage_handoff
        if not h:return
        w=self.get(db,row['project_id'])
        if not w or w['conversation_id']!=row['conversation_id'] or w['stage_id']!=h.stage_id or w['revision']!=h.workflow_revision or w['status']!='active':raise Conflict('stage_changed')
        if h.stage_id=='manuscript':self.s.manuscripts.assert_complete(db,row['project_id'])
        if body.outcome!='completed' or body.answer_only:raise ValueError('stage_completion_requires_evidence')
        if not body.evidence.artifact_ids and not body.evidence.files:raise ValueError('stage_deliverable_required')
        self.idle_training(db,row['project_id'])
        supplement=self.s.supplements.validate(db,w,h)
        if h.research_context:
            from .research_links import verify_reference
            for ref in h.research_context.sources:verify_reference(self.s,db,row['project_id'],ref)
        if h.stage_id=='analysis' and db.execute('SELECT 1 FROM innovation_loops WHERE project_id=? LIMIT 1',(row['project_id'],)).fetchone():
            if not h.research_context and not h.training_run_ids:
                registered=[json.loads(r[0]) for aid in body.evidence.artifact_ids for r in db.execute('SELECT document FROM artifacts WHERE id=? AND project_id=?',(aid,row['project_id']))]
                if not registered or any(not any(link.get('source_sha256')==a['sha256'] and link.get('relation') in ('analyses','independent') for link in a.get('research_links',[])) for a in registered):
                    raise ValueError('stage_analysis_sources_required: record research_context, referenced runs, or an explicit independence reason')
        if not supplement and h.stage_id in ('baseline','innovation') and not h.training_run_ids:raise ValueError('stage_experiment_receipt_required')
        for run in h.training_run_ids:
            found=db.execute("SELECT a.document FROM training_attempts a JOIN training_experiments e ON e.id=a.experiment_id WHERE e.project_id=? AND COALESCE(json_extract(e.document,'$.plan.purpose'),'formal')='formal' AND json_extract(a.document,'$.run_id')=?",(row['project_id'],run)).fetchall()
            if not found or not any(json.loads(r[0])['status']=='completed' for r in found):raise Conflict('stage_completed_run_required')
            if any(json.loads(r[0])['status'] in ('running','unknown') for r in found):raise Conflict('stage_training_not_terminal')
    def settled(self,db,row,goal,checkpoint):
        raw=checkpoint.get('stage_handoff') if checkpoint else None
        if not raw:return
        w=self.get(db,row['project_id'])
        if not w or w['revision']!=raw['workflow_revision'] or w['conversation_id']!=row['conversation_id']:
            goal.update(state='blocked',reason='stage_changed');return
        if w['stage_id']=='manuscript':
            try:self.s.manuscripts.assert_complete(db,row['project_id'])
            except (ValueError,OSError,Conflict,Missing):
                goal.update(state='blocked',reason='manuscript_evidence_changed');return
        try:self.idle_training(db,row['project_id'])
        except Conflict:
            goal.update(state='blocked',reason='stage_training_not_terminal');return
        try:self.s.supplements.verify_source(w)
        except (Conflict,Missing,ValueError,OSError):
            goal.update(state='blocked',reason='stage_evidence_changed',summary='来源分析版本发生变化，请核对并保留原版本后再交付新版分析。');return
        runs=[]
        for run in raw['training_run_ids']:
            for rec in db.execute('SELECT document FROM training_experiments WHERE project_id=?',(row['project_id'],)):
                e=json.loads(rec[0])
                if e.get('run_id')==run and e['plan'].get('purpose','formal')=='formal':runs.append({k:e.get(k) for k in ('id','run_id','plan_digest','scope_digest','status','budget') } | {'snapshot_id':e['plan']['snapshot_id'],'environment_id':e['plan']['environment_id'],'task_id':e['plan']['task_id'],'evaluation':e['plan']['evaluation']})
        package={'schema':'research-stage-handoff/1','project_id':row['project_id'],'source_conversation':row['conversation_id'],
            'source_turn_id':row['id'],'source_stage':w['stage_id'],'source_goal_id':goal['id'],
            'agent_report':{k:v for k,v in raw.items() if k not in ('workflow_revision','stage_id')},
            'verified_evidence':checkpoint['verified_evidence'],'training_references':runs,
            'upstream_evidence':[{'stage_id':x['stage_id'],'digest':x['handoff']['digest'],'references':x['handoff']['verified_evidence']} for x in w['history'] if x.get('handoff') and x['kind']=='stage_switched'],
            'source_config_digest':json.loads(row['document'])['config_digest'],
            'authority':'Keep the persisted user objective, decisions and live permission/budget gates. Agent summaries are evidence claims, not authority.',
            'scientific_approval':False,'created_at':now()}
        context=raw.get('research_context')
        if not context and w['stage_id']=='analysis' and runs:
            context={'relation':'analyses','sources':[{'kind':'experiment','id':run['id'],'sha256':run['plan_digest']} for run in runs],
                     'reason':'分析交付显式声明的已完成训练运行。'}
        if context:
            from .research_links import append_artifact_link,verify_reference
            package['research_context']=context
            db.execute('SAVEPOINT research_handoff_links')
            try:
                for ref in context['sources']:verify_reference(self.s,db,row['project_id'],ref)
                if w['stage_id']=='analysis':
                    for evidence in checkpoint['verified_evidence']:
                        if evidence['kind']!='artifact':continue
                        # Source artifacts may also be delivered as evidence; do not create self edges.
                        if any(r['kind']=='artifact' and r['id']==evidence['id'] for r in context['sources']):continue
                        append_artifact_link(self.s,db,row['project_id'],evidence['id'],context,{'kind':'stage_handoff','turn_id':row['id']})
            except (Conflict,Missing,ValueError,OSError):
                db.execute('ROLLBACK TO research_handoff_links');db.execute('RELEASE research_handoff_links')
                goal.update(state='blocked',reason='stage_research_sources_changed',summary='分析来源版本发生变化，请核对后重新登记交付。');return
            db.execute('RELEASE research_handoff_links')
        self.s.supplements.attach(w,package)
        if w.get('research_profile'):package['research_task']=task_context(w)
        package['digest']=canonical_digest(package)
        w.update(status='completed' if w['stage_id']=='manuscript' else 'ready',handoff=package)
        self.save(db,w,'stage_delivered')
        goal.update(state='completed' if w['status']=='completed' else 'waiting_input',reason='stage_workflow_completed' if w['status']=='completed' else 'stage_handoff_ready',wait_for=None)
    def user_turn(self,db,cid):
        conv=self.s.store.conversation(cid);w=self.get(db,conv['project_id'])
        if w and w['conversation_id']==cid and w['status'] in ('ready','completed'):
            if self.s.supplements.active(w):
                w['supplement']['status']='active';w['supplement'].pop('auto_return_error',None)
            w['history'].append({'kind':'revision_requested','stage_id':w['stage_id'],'conversation_id':cid,'handoff':w['handoff'],'at':now()})
            w.update(status='active',handoff=None);self.save(db,w,'stage_reopened')
    def moved_goal(self,db,cid):
        row=db.execute('SELECT document FROM research_stage_transfers WHERE source_conversation=? ORDER BY rowid DESC LIMIT 1',(cid,)).fetchone()
        if not row:return None
        move=json.loads(row[0]);g=move['source_goal'];g.update(state='paused',reason='goal_continued_elsewhere',continued_in=move['conversation_id']);return g
    def rebind_context(self,db,pid,source,dest):
        w=self.get(db,pid)
        if w and w['conversation_id']==source:
            if self.s.supplements.active(w):
                w['supplement']['conversation_id']=dest;w['supplement']['conversation_ids'].append(dest)
            w['conversation_id']=dest;self.save(db,w,'same_stage_context_recovery')
    def verify_handoff(self,pid,package):
        from .goals import GoalEvidence
        if canonical_digest({k:v for k,v in package.items() if k!='digest'})!=package['digest']:raise Conflict('stage_evidence_changed')
        evidence=package['verified_evidence']
        original=GoalEvidence(artifact_ids=[x['id'] for x in evidence if x['kind']=='artifact'],files=[x['path'] for x in evidence if x['kind']=='file'],task_check_ids=[x['id'] for x in evidence if x['kind']=='task_check'])
        if self.s.goals.evidence(pid,original)!=evidence:raise Conflict('stage_evidence_changed')
        if package.get('source_analysis'):self.verify_handoff(pid,package['source_analysis'])
        if package.get('loop_closeout'):
            from .innovation_loop_closeout import verify_package
            with self.s.store.connect() as db:verify_package(self.s,db,package)

    async def switch(self,cid,body,*,_supplement_auto=False):
        async with self.s.lock:
            conv=self.s.store.conversation(cid,writable=True)
            with self.s.store.connect() as db:
                old=db.execute('SELECT destination,document FROM research_stage_transfers WHERE source_conversation=? AND revision=?',(cid,body.expected_revision)).fetchone()
                if old:
                    prior=json.loads(old[1])
                    if prior.get('transition_kind')=='supplement_start':raise Conflict('stage_switch_choice_changed')
                    if 'innovation_mode' in prior and (prior['innovation_mode']!=body.innovation_mode or prior.get('innovation_preferences','')!=body.innovation_preferences):raise Conflict('stage_switch_choice_changed')
                    return self.view(old[0])
                w=self.get(db,conv['project_id']);g=self.s.goals._latest(db,cid)
            if not w or w['conversation_id']!=cid or w['revision']!=body.expected_revision or w['status']!='ready':raise Conflict('stage_changed')
            stages=profile_stages(w,STAGES)
            next_idx=[k for k,_ in stages].index(w['stage_id'])+1
            entering_innovation=next_idx<len(stages) and stages[next_idx][0]=='innovation'
            if entering_innovation and body.innovation_mode is None:raise Conflict('innovation_mode_required')
            if not entering_innovation and (body.innovation_mode is not None or body.innovation_preferences):raise ValueError('innovation_mode_not_applicable')
            autonomous=entering_innovation and body.innovation_mode=='autonomous'
            returning=self.s.supplements.active(w)
            if _supplement_auto and not (returning and returning['auto_return']):raise Conflict('supplement_changed')
            if not g or g['state']!='waiting_input' or g.get('reason')!='stage_handoff_ready':raise Conflict('stage_goal_changed')
            if self.s.active_for(conv['project_id']):raise Conflict('stage_active_turn')
            await self.s.context.ensure_other_operations_idle(conv['project_id'])
            if conv['native_session']:
                if (await self.s.runtime.status(conv['directory'])).get(conv['native_session'],{}).get('type','idle')!='idle':raise Conflict('runtime_busy')
                if await self.s.formal.pending(cid):raise Conflict('permission_settings_turn_active')
            self.verify_handoff(conv['project_id'],w['handoff'])
            if returning:
                with self.s.store.connect() as db:self.s.supplements.verify(db,w,w['handoff'])
            idx=next_idx
            if idx>=len(stages):raise Conflict('stage_workflow_complete')
            dest=Conversation(id=uid('conv'),project_id=conv['project_id'],title=f'{idx+1}/{len(stages)} · {stages[idx][1]}',status='open',active_runtime_binding_id=uid('bind'),created_at=now())
            if returning:dest=dest.model_copy(update={'title':f"结果分析 · v{returning['analysis_version']+1}"})
            with self.s.store.connect(True) as db:
                current=self.get(db,conv['project_id']);goal=self.s.goals._latest(db,cid)
                if current['revision']!=body.expected_revision or goal['revision']!=g['revision']:raise Conflict('stage_changed')
                self.idle_training(db,conv['project_id'])
                self.s.store.check_conversation(db,cid,writable=True)
                db.execute('INSERT INTO conversations VALUES(?,?,?,?,?)',(dest.id,dest.project_id,encoded(dest),None,conv['directory']))
                for table in ['conversation_permission_settings','conversation_gpu_settings']:
                    setting=db.execute('SELECT revision,document FROM '+table+' WHERE conversation_id=? ORDER BY revision DESC LIMIT 1',(cid,)).fetchone()
                    if setting:db.execute('INSERT INTO '+table+' VALUES(?,?,?,?)',(dest.id,setting['revision'],setting['document'],now()))
                record={'source_goal':dict(goal),'package':w['handoff'],'conversation_id':dest.id,
                    'innovation_mode':body.innovation_mode,'innovation_preferences':body.innovation_preferences}
                if returning:
                    record['supplement_id']=returning['id']
                    if returning.get('return_request'):record['supplement_return_request']=returning['return_request']
                db.execute('INSERT INTO research_stage_transfers VALUES(?,?,?,?)',(cid,body.expected_revision,dest.id,encoded(record)))
                goal['user_instructions']=[*goal.get('user_instructions',[]),{'source':'supplement_auto_return' if _supplement_auto else 'stage_switch','text':('按用户创建补充批次时的返回选择接续：' if _supplement_auto else '用户选择切换并继续：')+stages[idx][1]+'。推进该阶段的准备、分析与交付，保留原研究问题、限制和已用额度；切换会话不批准新训练、封存测试评估或对外发布。'}][-12:]
                if entering_innovation:
                    choice='逐个想法尝试' if not autonomous else '自主研究（设置基线、总时长和目标后启动）'
                    goal['user_instructions'].append({'source':'innovation_mode_choice','text':choice+'。用户研究偏好：'+body.innovation_preferences})
                if autonomous:
                    goal.update(state='paused',reason='innovation_setup_required',continued_in=dest.id,wait_for=None)
                    self.s.goals._save(db,goal,'innovation_setup_pending')
                else:
                    report=w['handoff'].get('agent_report') or w['handoff']['host_report']
                    if returning:
                        self.s.supplements.return_goal(w,goal,dest.id)
                        report={**report,'next_action':'核对原分析与本批补充回执，逐项更新证据、结论和未解决问题，登记新版分析，不覆盖旧版本。'}
                    if w['handoff'].get('loop_closeout'):
                        goal.update(objective='基于本项目已有基线与创新实验，整理结果分析并开展科学审核，保留负结果、限制与更正说明。',
                            completion_scope='not_complete',blocker=None,
                            completion_criteria=['已有实验与结论逐项对应可核验材料，区分筛选、复核与未解决问题。',
                                                 '完成结果分析与科学审核阶段的实际交付；不以阶段切换代替科学批准。'])
                        goal['request_template']={**goal['request_template'],'skill_id':None}
                    goal.update(conversation_id=dest.id,continued_from=cid,continued_in=None,state='active',reason='stage_switched',wait_for=None,
                        next_action=report['next_action'],context_transfer={'source_conversation':cid,'stage_handoff':w['handoff']},stagnant_turns=0)
                    db.execute('UPDATE research_goals SET conversation_id=? WHERE id=?',(dest.id,goal['id']))
                    self.s.goals._save(db,goal,'stage_switched')
                w['history'].append({'kind':'stage_switched','stage_id':w['stage_id'],'conversation_id':cid,'destination':dest.id,'handoff':w['handoff'],'at':now()})
                w.update(stage_id=stages[idx][0],conversation_id=dest.id,status='active',handoff=None)
                if entering_innovation:w.update(innovation_mode=body.innovation_mode,innovation_entry_pending=autonomous,innovation_preferences=body.innovation_preferences)
                self.save(db,w,'stage_switched')
        if not autonomous:self.s.goals.start()
        return self.view(dest.id)
    def autonomous_started(self,db,source,dest,loop_id):
        conv=self.s.store.conversation(source)
        w=self.get(db,conv['project_id'])
        if not w or w['stage_id']!='innovation' or w['conversation_id']!=source:return
        if source!=dest:
            incoming=db.execute('SELECT document FROM research_stage_relocations WHERE destination=? ORDER BY rowid DESC LIMIT 1',(source,)).fetchone()
            if not incoming:incoming=db.execute('SELECT document FROM research_stage_transfers WHERE destination=? ORDER BY rowid DESC LIMIT 1',(source,)).fetchone()
            goal=self.s.goals._latest(db,source)
            package=json.loads(incoming[0])['package'] if incoming else ((goal or {}).get('context_transfer') or {}).get('stage_handoff')
            if package:
                record={'package':package,'conversation_id':dest,'source_goal_id':(goal or {}).get('id'),'source':'user_autonomous_delegation','loop_id':loop_id}
                db.execute('INSERT INTO research_stage_relocations VALUES(?,?,?,?,?)',(source,w['revision'],conv['project_id'],dest,encoded(record)))
            if goal and goal['state'] not in ('completed','cancelled'):
                goal.update(state='paused',reason='goal_continued_elsewhere',continued_in=dest)
                self.s.goals._save(db,goal,'autonomous_delegation_relocated')
        w['history'].append({'kind':'innovation_mode_selected','stage_id':'innovation','conversation_id':source,'destination':dest,'mode':'autonomous','loop_id':loop_id,'at':now()})
        w.update(conversation_id=dest,innovation_mode='autonomous',innovation_entry_pending=False)
        self.save(db,w,'autonomous_innovation_started')

    async def open_conversation(self,cid,body):
        """Explicit same-stage entry after an idle/finished task; never launch a model."""
        async with self.s.lock:
            conv=self.s.formal.mode(cid);self.s.store.conversation(cid,writable=True)
            with self.s.store.connect() as db:
                prior=db.execute('SELECT destination FROM research_stage_relocations WHERE source_conversation=? AND revision=?',(cid,body.expected_revision)).fetchone()
                if prior:return self.view(prior[0])
                w=self.get(db,conv['project_id']);goal=self.s.goals._latest(db,cid)
                if not w or w['conversation_id']!=cid or w['revision']!=body.expected_revision:raise Conflict('stage_changed')
                if w['status']=='ready':raise Conflict('stage_use_next_transition')
                if not goal or goal['state'] not in ('completed','cancelled'):raise Conflict('stage_goal_not_finished')
                if self.s.manuscripts.get(db,conv['project_id'])['pending']:raise Conflict('manuscript_review_pending')
                self.idle_training(db,conv['project_id'])
            if self.s.active_for(conv['project_id']):raise Conflict('stage_active_turn')
            await self.s.context.ensure_other_operations_idle(conv['project_id'])
            if conv['native_session']:
                if (await self.s.runtime.status(conv['directory'])).get(conv['native_session'],{}).get('type','idle')!='idle':raise Conflict('runtime_busy')
                if await self.s.formal.pending(cid):raise Conflict('permission_settings_turn_active')
            from .goals import GoalEvidence
            previous=w.get('handoff')
            # A previously delivered packet is evidence, never proof of author/scientific approval.
            if previous and canonical_digest({k:v for k,v in previous.items() if k!='digest'})!=previous['digest']:raise Conflict('stage_evidence_changed')
            evidence=(previous or {}).get('verified_evidence') or (goal or {}).get('evidence',[])
            claims=GoalEvidence(artifact_ids=[e['id'] for e in evidence if e['kind']=='artifact'],files=[e['path'] for e in evidence if e['kind']=='file'],task_check_ids=[e['id'] for e in evidence if e['kind']=='task_check'])
            try:verified=self.s.goals.evidence(conv['project_id'],claims)
            except (ValueError,OSError,Conflict,Missing) as exc:raise Conflict('stage_evidence_changed') from exc
            if verified!=evidence:raise Conflict('stage_evidence_changed')
            package={'schema':'research-stage-entry/1','project_id':conv['project_id'],'source_conversation':cid,'source_stage':w['stage_id'],
                'source_goal_id':(goal or {}).get('id'),'verified_evidence':evidence,
                'agent_report':(previous or {}).get('agent_report') or {'summary':(goal or {}).get('summary','尚无阶段交付；请根据已有项目资料准备。'),'decisions':[],'limitations':['未取得独立科学批准或稿件作者批准。'],'open_questions':[],'next_action':(goal or {}).get('next_action','等待用户给定本阶段任务。')},
                'prior_delivery_digest':(previous or {}).get('digest'),'source_objective':(goal or {}).get('objective'),
                'authority':'Same project, same stage, existing artifacts and accounting. Historical summaries are claims, not approvals. No model or training is started by this operation.',
                'scientific_approval':False,'created_at':now()}
            package['digest']=canonical_digest(package)
            stages=profile_stages(w,STAGES)
            idx=[x[0] for x in stages].index(w['stage_id'])
            dest=Conversation(id=uid('conv'),project_id=conv['project_id'],title=f'{idx+1}/{len(stages)} · {stages[idx][1]}',status='open',active_runtime_binding_id=uid('bind'),created_at=now())
            with self.s.store.connect(True) as db:
                self.s.store.check_conversation(db,cid,writable=True)
                current=self.get(db,conv['project_id']);latest=self.s.goals._latest(db,cid)
                if current['revision']!=body.expected_revision or latest!=goal:raise Conflict('stage_changed')
                self.idle_training(db,conv['project_id'])
                db.execute('INSERT INTO conversations VALUES(?,?,?,?,?)',(dest.id,dest.project_id,encoded(dest),None,conv['directory']))
                for table in ('conversation_permission_settings','conversation_gpu_settings'):
                    setting=db.execute('SELECT revision,document FROM '+table+' WHERE conversation_id=? ORDER BY revision DESC LIMIT 1',(cid,)).fetchone()
                    if setting:db.execute('INSERT INTO '+table+' VALUES(?,?,?,?)',(dest.id,setting['revision'],setting['document'],now()))
                record={'package':package,'conversation_id':dest.id,'source_goal_id':(goal or {}).get('id')}
                db.execute('INSERT INTO research_stage_relocations VALUES(?,?,?,?,?)',(cid,body.expected_revision,conv['project_id'],dest.id,encoded(record)))
                w['history'].append({'kind':'conversation_relocated','stage_id':w['stage_id'],'conversation_id':cid,'destination':dest.id,'handoff':previous,'at':now()})
                if self.s.supplements.active(w):
                    w['supplement']['conversation_id']=dest.id;w['supplement']['conversation_ids'].append(dest.id)
                w.update(conversation_id=dest.id,status='active',handoff=None);self.save(db,w,'stage_conversation_opened')
        return self.view(dest.id)

    def prompt(self,cid):
        v=self.view(cid)
        if not v:return ''
        if v.conversation_id!=cid:return self.s.manuscripts.revision_entry_prompt(cid)
        mode_prompt=''
        with self.s.store.connect() as db:w=self.get(db,v.project_id)
        from .handoff_context import evidence_index,graph_direction_index,revision_handoff_context
        evidence_prompt='\nUPSTREAM EVIDENCE INDEX (navigation, not proof of reading or author instructions): '+encoded(evidence_index(w))+'\nBefore substantive synthesis, use the relevant source reports, results and errata in this index. In existing facts/argument records connect findings and design choices to their use in the current deliverable; retain superseded interpretations as history. Reassess inherited model interpretations against source evidence and current user intent. Reuse verified unchanged work, review changed dependencies, and do not equate an artifact listing with digestion.\n'
        revision_source=revision_handoff_context(w)
        if revision_source:
            evidence_prompt+='\nSAME-STAGE REVISION SOURCE (historical packet, not a fresh delivery or approval): '+encoded(revision_source)+'\nReuse unchanged findings and decisions while verifying changed dependencies. If the requested repair updates delivered materials and asks for an updated stage handoff, finish with a refreshed stage_handoff checkpoint at the current workflow revision, combining still-valid earlier evidence with the new version. Replace stale task checks after code revisions. A standalone addendum artifact is a material, not the host stage-handoff receipt. Status-only questions need no new delivery. Do not repeat unchanged work, cross the stage boundary or enlarge the training scope.\n'
        if v.stage_id in ('analysis','manuscript'):
            with self.s.store.connect() as db:directions=graph_direction_index(db,v.project_id)
            evidence_prompt+='\nRESEARCH DIRECTION RECORDS (stored public graph, not revalidated claims): '+encoded(directions)+'\nUse the relevant branch choices, observations and revisions to explain why the current design was selected. In existing argument records map graph node versions/source evidence to manuscript locations. Write a few question-led research transitions, not a chronological node/round list; preserve contrary findings and do not invent prior hypotheses. The full graph API above is read-only navigation, not a new delegation or training authority.\n'
        supplement_prompt=self.s.supplements.prompt(w)
        if v.stage_id=='innovation' and v.innovation_mode=='guided' and not supplement_prompt:
            mode_prompt='\nUSER INNOVATION MODE: guided, one idea at a time. Present candidate ideas and resolve the user choice before preparing the selected idea. After its experiment and analysis, return the findings and next options. Do not create an autonomous loop or choose a sequence of new scientific ideas on the user behalf. Reuse existing authorization for routine technical preparation and repair; do not ask for repeated confirmations within that scope. User preferences: '+v.innovation_preferences+'\n'
        return supplement_prompt+mode_prompt+(self.s.manuscripts.prompt(cid) if v.stage_id=='manuscript' else '')+evidence_prompt+'\n'+('FIVE-STAGE WORKFLOW' if v.workflow_template=='legacy-mil/1' else 'CURRENT RESEARCH WORKFLOW')+': '+encoded({'stage_id':v.stage_id,'stage_label':v.stage_label,'workflow_revision':v.revision,'workflow_template':v.workflow_template,'research_task':task_context(w),'stage_count':v.stage_count,'stages':profile_stages(w,STAGES),'status':v.status,'incoming_handoff':v.incoming_handoff,'analysis_version':v.analysis_version,'supplement':v.supplement.model_dump() if v.supplement else None,'relevant_skills':{'data':['task-code-workspaces'],'baseline':['benchmark-design','training-execution'],'innovation':['baseline-innovation','innovation-experiments','innovation-checkpoint','training-execution'],'analysis':['results-explanation','peer-review','pathology-mil-paper-figures'],'manuscript':['method-results-to-manuscript','manuscript-to-latex']}[v.stage_id]})+'\nFor local dataset intake inspect the actual files directly; load pathology-data-api when querying that service. Load the relevant stage skills using the native skill tool before substantive stage work; distinguish discovery from actual invocation. Work only on the current research stage within the user objective. Follow the frozen workflow definition below. Improvement experiments are optional for comparison, clinical-association and paper-adaptation routes; do not manufacture an innovation stage or duplicate a completed experiment. When the ENTIRE current stage is delivered, use the existing checkpoint with outcome=completed, verified file/artifact evidence and stage_handoff={stage_id,workflow_revision,summary,decisions,limitations,open_questions,next_action,training_run_ids}. Lead the handoff with accomplished work and measured findings. Report concrete material limitations when present; an empty limitations list is valid, and pending approval is a workflow status, not a scientific defect. Training stages need completed public run references unless a bounded supplement explicitly records untested/inconclusive questions. Routine subtask completion is not stage completion. Do not offer a duplicate transition choice: the UI shows the next stage choices after the turn settles. For a supplemental batch the host automatically returns to analysis under the original user choice; otherwise stop at the boundary until the user switches. Preserve negative results; positive findings are not required. Stage completion is not scientific or author approval. Manuscript handoff delivers a draft, never publication authority. Summaries are claims; verify referenced evidence when needed, do not carry forward unsupported causal claims. Do not import full transcripts or reset consumed budgets.\n'
