"""Project navigation from persisted workflow and material associations, never approval.

No workflow initialization, training reconciliation or model calls happen here.
"""
import json
from typing import Literal
from pydantic import BaseModel, Field
from .stages import STAGES
from .research_tasks import profile_stages
from .research_workbench import project_snapshot
from .innovation_loop_budget import used_seconds, remaining_seconds


class MapConversation(BaseModel):
    id: str
    title: str
    archived: bool = False
    turn_id: str | None = None


class MapMaterial(BaseModel):
    id: str
    title: str
    basis: str


class MapStage(BaseModel):
    id: str
    title: str
    state: str = 'unknown'
    current: bool = False
    summary: str = ''
    conversations: list[MapConversation] = Field(default_factory=list)
    materials: list[MapMaterial] = Field(default_factory=list)


class MapLoop(BaseModel):
    id: str
    conversation_id: str
    title: str
    state: str
    reason: str | None = None
    created_at: str | None = None
    used_seconds: float
    remaining_seconds: float
    baseline_mean: float


class PlanningGraphView(BaseModel):
    id: str
    conversation_id: str
    title: str = '项目方案树'


class ResearchMapView(BaseModel):
    schema_version: Literal['pathoreason.research-map/1'] = 'pathoreason.research-map/1'
    project_id: str
    stages: list[MapStage]
    loops: list[MapLoop]
    planning_graph: PlanningGraphView | None = Field(default=None,exclude_if=lambda value:value is None)
    notices: list[str] = Field(default_factory=list)
    execution_authority: Literal[False] = False


GROUP = {'data':'data', 'plan':'baseline', 'readiness':'baseline', 'baseline':'baseline',
         'innovation':'innovation', 'innovation_runs':'innovation', 'analysis':'analysis', 'delivery':'manuscript'}


def project_map(service, pid):
    # Reuse the existing evidence-qualified association projection. A file in a
    # stage is a navigation link; it cannot mark that stage complete.
    snapshot = project_snapshot(service, pid)
    with service.store.connect() as db:
        db.execute('BEGIN')
        service.store.check_project(db, pid)
        conversations = {r[0]: json.loads(r[1]) for r in db.execute('''SELECT c.id,c.document
            FROM conversations c WHERE c.project_id=? AND NOT EXISTS
            (SELECT 1 FROM conversation_deletions d WHERE d.conversation_id=c.id)''', (pid,))}
        row = db.execute('SELECT document FROM research_workflows WHERE project_id=?', (pid,)).fetchone()
        workflow = json.loads(row[0]) if row else None
        loops = [json.loads(r[0]) for r in db.execute(
            'SELECT document FROM innovation_loops WHERE project_id=? ORDER BY rowid DESC', (pid,))]
    result=build_map(pid, snapshot, conversations, workflow, loops)
    from .research_planning import planning_graph_id
    with service.store.connect() as db:
        row=db.execute('SELECT 1 FROM research_graph_nodes WHERE loop_id=? LIMIT 1',(planning_graph_id(pid),)).fetchone()
        if row and conversations:
            # A viewer conversation grants access, never ownership or execution authority.
            creators=[r[0] for r in db.execute("SELECT t.conversation_id FROM research_graph_nodes n JOIN turns t ON t.id=json_extract(n.document,'$.created_by.turn_id') WHERE n.loop_id=? ORDER BY n.rowid DESC",(planning_graph_id(pid),))]
            cid=next((c for c in creators if c in conversations),next(iter(conversations)))
            result.planning_graph=PlanningGraphView(id=planning_graph_id(pid),conversation_id=cid)
    paper=service.paper.view(pid)
    if paper and not workflow:
        current=next((p for p in paper.packages if p['current']),None)
        result.stages=[MapStage(id='paper_source',title='参考论文与原设计',
            state='source_changed' if any(d['integrity']=='changed' for d in paper.documents) else 'received' if paper.documents else 'source_needed',current=not bool(current),
            summary='外部来源，尚不是本项目的执行结果。',
            conversations=[MapConversation(id=c['id'],title=c['title'],archived=c.get('status')=='archived') for c in conversations.values()]),
            MapStage(id='paper_adaptation',title='对象适配与方案采纳',state=paper.phase,current=bool(current),
                summary=paper.next_action,materials=[MapMaterial(id=a,title='论文拆解' if k=='pattern' else '对象适配方案',basis='版本化准备材料')
                    for k,a in (current['artifacts'].items() if current else [])])]
    return result


def build_map(pid, snapshot, conversations, workflow, loops):
    stages = {sid: MapStage(id=sid, title=title) for sid, title in profile_stages(workflow,STAGES)}
    def conversation(stage, cid, turn_id=None):
        c = conversations.get(cid)
        if not c or c.get('project_id') != pid: return
        if any(x.id == cid for x in stage.conversations): return
        stage.conversations.append(MapConversation(id=cid, title=c['title'], archived=c.get('status')=='archived', turn_id=turn_id))
    if workflow and workflow.get('project_id') == pid:
        for event in workflow.get('history', []):
            stage = stages.get(event.get('stage_id'))
            if not stage: continue
            conversation(stage, event.get('conversation_id'))
            if event.get('kind') in ('stage_switched','supplement_requested') and event.get('handoff'):
                stage.state = 'completed'
                stage.summary = (event['handoff'].get('agent_report') or event['handoff'].get('host_report', {})).get('summary', '')
        current = stages.get(workflow.get('stage_id'))
        if current:
            current.current = True
            b=workflow.get('supplement') or {}
            if workflow.get('stage_id')=='innovation' and b.get('status') in ('active','ready'):current.title=f"补充实验 · 第 {b['number']} 批"
            current.state = workflow.get('status', 'unknown')
            conversation(current, workflow.get('conversation_id'))
            package = workflow.get('handoff') or {}
            current.summary = (package.get('agent_report') or package.get('host_report', {})).get('summary', '')
    for family in snapshot.get('families', []):
        stage = stages.get(GROUP.get(family.get('stage_id')))
        if not stage: continue
        # Keep all versions reachable, without silently picking a filename as
        # the effective scientific or author-approved version.
        known = {x.id for x in stage.materials}
        for version in family.get('versions', []):
            turn = version.get('turn') or {}
            conversation(stage, turn.get('conversation_id'), turn.get('id'))
            for a in version.get('artifacts', []):
                if a['id'] in known: continue
                stage.materials.append(MapMaterial(id=a['id'], title=a['title'], basis=family.get('stage_basis') or family.get('basis', '材料关联')))
                known.add(a['id'])
    entries = []
    for loop in loops:
        cid = loop['conversation_id']
        if loop.get('project_id') != pid or cid not in conversations: continue
        entries.append(MapLoop(id=loop['id'], conversation_id=cid, title=conversations[cid]['title'],
            state=loop['state'], reason=loop.get('reason'), created_at=loop.get('created_at'),
            used_seconds=used_seconds(loop), remaining_seconds=remaining_seconds(loop), baseline_mean=loop['baseline']['metric']['mean']))
        if 'innovation' in stages:conversation(stages['innovation'], cid)
    return ResearchMapView(project_id=pid, stages=list(stages.values()), loops=entries, notices=snapshot.get('notices', []))
