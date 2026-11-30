"""Stable proposal provenance, with live checks for actual experimental evidence."""
import json
from .contracts import canonical_digest
from .persistence import Conflict


def round_proposal(graph,db,loop,item):
    """A round identifies a registered proposal; its review is a separate record."""
    member=db.execute('SELECT round_id,document FROM innovation_loop_experiments WHERE experiment_id=? AND loop_id=?',
                      (item['experiment_id'],loop['id'])).fetchone()
    if not member or member[0]!=item['id']:raise Conflict('graph_round_experiment_binding_changed')
    experiment=graph.s.training.account.get(db,item['experiment_id'],loop['project_id'])
    from .innovation_loop_inputs import science_digest
    science=json.loads(member[1]).get('science_digest')
    if science!=science_digest(experiment['plan']):raise Conflict('graph_round_experiment_binding_changed')
    if experiment['status']=='completed' or item.get('result') is not None:
        from .innovation_loops import read_metrics,comparison_slot
        if experiment['status']!='completed' or (item.get('result') is not None and item.get('plan_digest')!=experiment['plan_digest']):
            raise Conflict('graph_round_metric_evidence_changed')
        actual=read_metrics(graph.s.training,experiment,item['comparison_unit_ids'],loop['metric'],
                            attempts=graph.s.training.account.attempts(db,experiment['id']))
        files={f['id']:f for f in experiment['plan']['inputs']}
        slots=sorted(comparison_slot(u,files) for u in experiment['plan']['units'] if u['id'] in item['comparison_unit_ids'])
        actual['comparable']=slots==loop['boundary']['comparison_slots']
        actual['confirmed']=item['confirmation'] and actual['comparable']
        if item.get('result') is not None and canonical_digest(item['result'])!=canonical_digest(actual):
            raise Conflict('graph_round_metric_evidence_changed')
    # New fields remain part of the binding by default. Only known bookkeeping
    # and separately sourced review outputs are excluded from proposal identity.
    value={k:v for k,v in item.items() if k not in
           ('state','conclusion','next_action','result','experiment_status','plan_digest')}
    if 'graph_binding' in value:
        value['graph_binding']={k:v for k,v in value['graph_binding'].items() if k not in ('review_id','review_revision')}
    return {'schema':'research-round-proposal/1','loop_id':loop['id'],'proposal':value,'science_digest':science}


def round_reference_value(graph,db,loop,item,sha256):
    proposal=round_proposal(graph,db,loop,item)
    # Historical full-document bindings retain their original strict behavior.
    # Never reinterpret an old, now invalid hash as approval of a new source.
    if sha256 and sha256==canonical_digest(item):return item
    return proposal


def source_reference(graph,db,loop,ref):
    """New source writes cite evidence, rather than mutable presentation counters."""
    verified=graph.verify_ref(db,loop,ref)
    if verified.kind=='node':
        node=graph.store.node(db,loop['id'],verified.id)
        if node['origin']=='host_projection' and node['type'] in ('baseline','experiment'):
            from .research_graph_contracts import GraphRef
            verified=graph.verify_ref(db,loop,GraphRef(kind='experiment',id=node['facts']['experiment_id']))
    return verified.model_dump(mode='json')
