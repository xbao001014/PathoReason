"""Read-only experiment labels from recorded workflow lineage, never titles."""
from datetime import datetime,timezone
import json
from typing import Literal
from pydantic import BaseModel

LABELS={'data':'数据准备','baseline':'基线实验','innovation':'创新实验','analysis':'结果分析','manuscript':'稿件'}


class ExperimentPresentation(BaseModel):
    kind:Literal['formal','gpu_pilot','unknown']
    stage_id:str|None=None
    stage_label:str='阶段待核对'
    supplement_number:int|None=None
    stage_source:Literal['workflow_at_creation','conversation_history','pilot_parent','planning_record','unknown']='unknown'
    parent_experiment_id:str|None=None
    pilot_experiment_id:str|None=None


def timestamp(value):
    if isinstance(value,(int,float)):return value
    if isinstance(value,str):
        try:
            parsed=datetime.fromisoformat(value.replace('Z','+00:00'))
            return (parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)).timestamp()
        except ValueError:pass
    return None


def project_presentations(db,pid):
    tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'training_experiments' not in tables:return {}
    # Read only identity/type/lineage fields; frozen input manifests can be large.
    rows=db.execute("""SELECT id,json_extract(document,'$.conversation_id'),json_extract(document,'$.created_at'),
        CASE WHEN json_type(document,'$.plan.purpose') IS NULL THEN 'formal' ELSE json_extract(document,'$.plan.purpose') END,
        json_extract(document,'$.plan.gpu_pilot.parent_experiment_id'),json_extract(document,'$.gpu_pilot_requirement.pilot_experiment_id'),json_extract(document,'$.research_binding.scope')
        FROM training_experiments WHERE project_id=?""",(pid,))
    docs={eid:{'id':eid,'conversation_id':cid,'created_at':at,'plan':{'purpose':purpose,'gpu_pilot':{'parent_experiment_id':parent}},'gpu_pilot_requirement':{'pilot_experiment_id':pilot},'planning_scope':scope} for eid,cid,at,purpose,parent,pilot,scope in rows}
    snapshots=[];history=[]
    if 'research_stage_events' in tables:
        for raw, in db.execute('SELECT document FROM research_stage_events WHERE project_id=? ORDER BY id',(pid,)):
            event=json.loads(raw);w=event.get('workflow') or {};snapshots.append((timestamp(event.get('at')),w));history.extend(w.get('history') or [])
    if 'research_workflows' in tables:
        row=db.execute('SELECT document FROM research_workflows WHERE project_id=?',(pid,)).fetchone()
        if row:history.extend(json.loads(row[0]).get('history') or [])

    def origin(doc):
        if doc.get('planning_scope')=='project_planning':return dict(stage_id='innovation',stage_label='创新方案草案',stage_source='planning_record')
        cid=doc.get('conversation_id');created=timestamp(doc.get('created_at'))
        if created is not None:
            for at,w in reversed(snapshots):
                if at is None or at>created:continue
                b=w.get('supplement') or {}
                if b.get('status') in ('active','ready') and cid in b.get('conversation_ids',[b.get('conversation_id')]):
                    return dict(stage_id='innovation',stage_label=f"补充实验 · 第 {b['number']} 批",supplement_number=b['number'],stage_source='workflow_at_creation')
                if w.get('conversation_id')==cid and w.get('stage_id') in LABELS:
                    return dict(stage_id=w['stage_id'],stage_label=LABELS[w['stage_id']],stage_source='workflow_at_creation')
        # Old explicit conversation-stage history is usable only when unambiguous.
        matches={h['stage_id'] for h in history if h.get('conversation_id')==cid and h.get('stage_id') in LABELS}
        supplemental=any(h.get('destination')==cid and h.get('kind')=='supplement_requested' for h in history)
        if len(matches)==1 and not supplemental:
            sid=next(iter(matches));return dict(stage_id=sid,stage_label=LABELS[sid],stage_source='conversation_history')
        return {}

    result={eid:ExperimentPresentation(kind=d['plan'].get('purpose','formal') if d['plan'].get('purpose','formal') in ('formal','gpu_pilot') else 'unknown',**origin(d)) for eid,d in docs.items()}
    for eid,d in docs.items():
        if result[eid].kind!='gpu_pilot':continue
        parent=(d['plan'].get('gpu_pilot') or {}).get('parent_experiment_id')
        if parent in result and result[parent].kind=='formal':
            p=result[parent];result[eid]=result[eid].model_copy(update=dict(stage_id=p.stage_id,stage_label=p.stage_label,supplement_number=p.supplement_number,stage_source='pilot_parent' if p.stage_id else 'unknown',parent_experiment_id=parent))
            if (docs[parent].get('gpu_pilot_requirement') or {}).get('pilot_experiment_id')==eid:
                result[parent].pilot_experiment_id=eid
    return result
