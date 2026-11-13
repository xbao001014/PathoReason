"""User-controlled limits with append-only receipts; never reset consumption."""
import json
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .contracts import Identifier, canonical_digest
from .formal import StudyView, StudyBudget
from .goals import GoalView, GoalControl, turns_in_window, goal_limit_reached
from .persistence import Conflict, encoded, now
from .timing import totals


class ProjectBudgetChange(BaseModel):
    model_config=ConfigDict(extra='forbid')
    expected_revision:int=Field(ge=0)
    max_turns:int=Field(ge=1,le=1000)
    max_wall_seconds:int=Field(ge=60,le=86400)


class GoalLimitChange(BaseModel):
    model_config=ConfigDict(extra='forbid')
    goal_id:Identifier
    expected_revision:int=Field(ge=0)
    max_turns:int|None=Field(default=None,ge=1,le=1000)
    turn_limit_mode:Literal['project','fixed']|None=None

    @model_validator(mode='after')
    def has_limit_change(self):
        if self.max_turns is None and self.turn_limit_mode is None:raise ValueError('goal_limit_change_required')
        return self


class BudgetResume(BaseModel):
    model_config=ConfigDict(extra='forbid')
    goal_id:Identifier
    expected_revision:int=Field(ge=1)


class BudgetSettingsUpdate(BaseModel):
    model_config=ConfigDict(extra='forbid')
    request_key:Identifier
    project:ProjectBudgetChange|None=None
    goal:GoalLimitChange|None=None
    resume:BudgetResume|None=None

    @model_validator(mode='after')
    def has_change(self):
        if self.project is None and self.goal is None:raise ValueError('budget_change_required')
        return self


class BudgetSettingsView(BaseModel):
    project:StudyView
    goal:GoalView|None=None
    history:list[dict]=Field(default_factory=list)
    exhausted:list[str]=Field(default_factory=list)
    resume_available:bool=False
    resume_blocker:str|None=None


class BudgetSettings:
    def __init__(self,service):
        self.s=service
        with service.store.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS budget_changes(project_id TEXT NOT NULL REFERENCES projects(id),request_key TEXT NOT NULL,input_digest TEXT NOT NULL,document TEXT NOT NULL,PRIMARY KEY(project_id,request_key))')

    def view(self,cid):
        conv=self.s.formal.mode(cid)
        with self.s.store.connect() as db:
            history=[json.loads(r[0]) for r in db.execute('SELECT document FROM budget_changes WHERE project_id=? ORDER BY rowid DESC LIMIT 10',(conv['project_id'],))]
        project=self.s.formal.view(conv['project_id']);goal=self.s.goals.view(cid)
        exhausted=[]
        if project.used_turns>=project.budget.max_turns:exhausted.append('project_turns')
        if project.used_budget_seconds>=project.budget.max_wall_seconds:exhausted.append('agent_time')
        if goal and goal_limit_reached(goal.model_dump()):exhausted.append('goal_turns')
        with self.s.store.connect() as db:
            blocker=self.resume_blocker(db,goal.model_dump() if goal else None)
        return BudgetSettingsView(project=project,goal=goal,history=history,exhausted=exhausted,
            resume_available=blocker is None,resume_blocker=blocker)

    def resume_blocker(self,db,goal):
        if not goal:return '尚无可接续的目标。'
        if goal.get('continued_in'):return '请在接续对话中操作。'
        if goal['state'] in ('completed','cancelled'):return '目标已结束。'
        if self.s.store.active():return '有回合正在执行，请结束后再继续。'
        if self.s.manuscripts.get(db,goal['project_id'])['pending']:return '请先处理稿件审核。'
        if self.s.goals.scope_recovery(db,goal):return '请先在任务卡核对执行范围。'
        if goal.get('blocker') or goal.get('wait_for'):return '请先在任务卡处理当前阻塞或等待中的作业。'
        if goal['state']=='paused' and goal.get('reason') in ('user_paused','user_revised','budget_updated','single_turn_selected'):return None
        if goal['state']=='budget_exhausted' and goal.get('reason') in ('goal_turn_limit','acceptance_budget_exhausted'):return None
        if goal['state']=='blocked' and goal.get('reason')=='turn_time_limit':return None
        return '请先在任务卡核对当前停止原因。'

    async def update(self,cid,body):
        async with self.s.lock:
            conv=self.s.store.conversation(cid,writable=True);pid=conv['project_id']
            digest=canonical_digest({'conversation_id':cid,**body.model_dump(mode='json')})
            with self.s.store.connect(True) as db:
                self.s.store.check_conversation(db,cid,writable=True)
                original=db.execute('SELECT document FROM formal_studies WHERE project_id=?',(pid,)).fetchone()
                if not original:raise Conflict('formal_study_required')
                prior=db.execute('SELECT input_digest FROM budget_changes WHERE project_id=? AND request_key=?',(pid,body.request_key)).fetchone()
                if prior:
                    if prior[0]!=digest:raise Conflict('idempotency_key_conflict')
                else:
                    latest=db.execute('SELECT revision,document FROM study_budget_revisions WHERE project_id=? ORDER BY revision DESC LIMIT 1',(pid,)).fetchone()
                    revision=latest['revision'] if latest else 0
                    budget=StudyBudget.model_validate(json.loads(latest['document'] if latest else original[0])['budget']).model_dump()
                    before=dict(budget)
                    rows=self.s.store.budget_rows(db,pid);usage=totals(rows)
                    if body.project:
                        if body.project.expected_revision!=revision:raise Conflict('budget_revision_conflict')
                        if body.project.max_turns<len(rows) or body.project.max_wall_seconds<usage['budget_seconds']:raise Conflict('budget_below_usage')
                        budget.update(max_turns=body.project.max_turns,max_wall_seconds=body.project.max_wall_seconds)
                    goal=self.s.goals._latest(db,cid)
                    goal_before=None
                    if body.resume:
                        if not goal or goal['id']!=body.resume.goal_id or goal['revision']!=body.resume.expected_revision:raise Conflict('goal_changed')
                        if self.resume_blocker(db,goal):raise Conflict('budget_resume_blocked')
                    if body.goal:
                        if not goal or goal['id']!=body.goal.goal_id or goal.get('limit_revision',0)!=body.goal.expected_revision:raise Conflict('goal_limit_revision_conflict')
                        if goal['state'] in ('completed','cancelled'):raise Conflict('goal_already_terminal')
                        next_mode=body.goal.turn_limit_mode or ('fixed' if body.goal.max_turns is not None else goal.get('turn_limit_mode','fixed'))
                        next_limit=body.goal.max_turns if body.goal.max_turns is not None else goal['max_turns']
                        if next_mode=='fixed' and next_limit<turns_in_window(goal):raise Conflict('goal_limit_below_usage')
                        goal_before={'turn_limit_mode':goal.get('turn_limit_mode','fixed'),'id':goal['id'],'max_turns':goal['max_turns'],'limit_revision':goal.get('limit_revision',0),'turns_used':goal['turns_used'],'turn_window':goal.get('turn_window')}
                        if goal['max_turns']!=next_limit or goal.get('turn_limit_mode','fixed')!=next_mode:
                            goal.update(max_turns=next_limit,turn_limit_mode=next_mode,limit_revision=goal.get('limit_revision',0)+1,updated_at=now())
                            # Execution revision/grants remain valid for the in-flight turn.
                            db.execute('UPDATE research_goals SET document=? WHERE id=?',(encoded(goal),goal['id']))
                            db.execute('INSERT INTO goal_events(goal_id,document) VALUES(?,?)',(goal['id'],encoded({'at':now(),'event':'user_budget_limit','revision':goal['revision'],'snapshot':goal})))
                    if budget!=before:
                        revision+=1
                        db.execute('INSERT INTO study_budget_revisions VALUES(?,?,?)',(pid,revision,encoded({'budget':budget,'at':now(),'conversation_id':cid})))
                    # Budget exhaustion can become resumable, but saving never dispatches.
                    if budget!=before or body.goal:
                        for row in db.execute('SELECT document FROM research_goals WHERE project_id=?',(pid,)).fetchall():
                            candidate=json.loads(row[0])
                            if candidate['state']=='budget_exhausted' and not goal_limit_reached(candidate) and len(rows)<budget['max_turns'] and usage['budget_seconds']<budget['max_wall_seconds']:
                                candidate.update(state='paused',reason='budget_updated')
                                self.s.goals._save(db,candidate,'budget_available')
                    if body.resume:
                        goal=self.s.goals._latest(db,cid)
                        if len(rows)>=budget['max_turns'] or usage['budget_seconds']>=budget['max_wall_seconds']:raise Conflict('acceptance_budget_exhausted')
                        if goal_limit_reached(goal):raise Conflict('goal_turn_limit')
                        if goal['state']=='budget_exhausted':goal.update(state='paused',reason='budget_updated')
                        self.s.goals.resume_in_transaction(db,goal,GoalControl(expected_revision=goal['revision'],action='resume'))
                        self.s.goals._save(db,goal,'budget_add_and_resume')
                    receipt={'resume_requested':body.resume.model_dump() if body.resume else None,'at':now(),'conversation_id':cid,'project_before':before,'project_after':budget,'budget_revision':revision,'used_turns':len(rows),'used_budget_seconds':usage['budget_seconds'],'goal_before':goal_before,'goal_after':({'turn_limit_mode':goal.get('turn_limit_mode','fixed'),'id':goal['id'],'max_turns':goal['max_turns'],'limit_revision':goal.get('limit_revision',0),'turn_window':goal.get('turn_window')} if body.goal else None)}
                    db.execute('INSERT INTO budget_changes VALUES(?,?,?,?)',(pid,body.request_key,digest,encoded(receipt)))
            if body.resume:self.s.goals.start()
            return self.view(cid)
