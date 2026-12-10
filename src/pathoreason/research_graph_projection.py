"""Only explicit historical relations and host receipts become projected facts."""
import json
from .contracts import canonical_digest
from .persistence import Conflict,Missing
from .research_graph_store import stable_id


def project(graph,db,loop):
    from .innovation_loops import read_metrics,comparison_slot,RUNNING
    s=graph.s;lid=loop['id'];pid=loop['project_id'];base_id=stable_id('baseline',lid)
    common=dict(loop_id=lid,project_id=pid,created_by={'kind':'host_projection'},origin='host_projection')

    def node(kind,identity,title,summary,parent=None,refs=(),**fields):
        value={**common,'id':stable_id(kind,identity),'type':kind,'title':title,'public_summary':summary,
               'parent_id':parent,'source_refs':list(refs),**fields}
        return graph.store.put(db,lid,'node',value)

    base=loop['baseline'];base_experiment=s.training.account.get(db,base['experiment_id'],pid)
    score=base['metric'];evidence='verified'
    try:
        read_metrics(s.training,base_experiment,base['unit_ids'],loop['metric'],attempts=s.training.account.attempts(db,base['experiment_id']))
    except (Conflict,ValueError,OSError,KeyError):evidence='changed'
    selected=[u for u in base_experiment['plan']['units'] if u['id'] in base['unit_ids']]
    model=str(selected[0]['parameters'].get('model_name',selected[0]['parameters'].get('model',selected[0]['label'])))
    node('baseline',lid,'用户选定基线 · '+model,base.get('title','原始基线'),refs=[{'kind':'experiment','id':base['experiment_id']}],
         execution_state='completed',evidence_state=evidence,
         facts={'experiment_id':base['experiment_id'],'model':model,'unit_ids':base['unit_ids'],'metric':score,'protocol':base.get('protocol','')})
    rounds=[json.loads(r[0]) for r in db.execute('SELECT document FROM innovation_loop_rounds WHERE loop_id=? ORDER BY rowid',(lid,))]
    for item in rounds:
        rid=item['id'];round_ref={'kind':'round','id':rid}
        parent=stable_id('review',item['parent_round_id']) if item.get('parent_round_id') else None
        if parent:
            try:graph.store.node(db,lid,parent)
            except Missing:parent=None
        binding=item.get('graph_binding')
        if binding:
            plan_id=stable_id('plan',rid)
            node('plan',rid,'已冻结实验方案',item.get('rationale',''),binding['plan_id'],refs=[round_ref],execution_state='registered',
                 facts={'graph_binding':{k:v for k,v in binding.items() if k not in ('review_id','review_revision')}})
        else:
            hypothesis=node('hypothesis',rid,item.get('hypothesis','历史假设'),item.get('rationale',''),parent,
                refs=[round_ref],parent_known=bool(parent),execution_state='registered',
                limitations=['历史记录未保存结构化竞争解释；原文不等于已核验结论。'])
            plan_id=stable_id('plan',rid)
            node('plan',rid,'历史实验方案',item.get('rationale',''),hypothesis['id'],refs=[round_ref],execution_state='registered')
        members=db.execute('''SELECT t.document FROM training_experiments t JOIN innovation_loop_experiments e
            ON e.experiment_id=t.id WHERE e.round_id=? AND e.loop_id=? ORDER BY t.rowid''',(rid,lid)).fetchall()
        formal=None
        for row in members:
            experiment=json.loads(row[0]);eid=experiment['id'];attempts=s.training.account.attempts(db,eid)
            files={f['id']:f for f in experiment['plan']['inputs']}
            selected=item['comparison_unit_ids']
            formal=experiment if eid==item['experiment_id'] else formal
            metric=None;metric_error=None;state='unverified';comparable=False
            if experiment['status']=='completed' and eid==item['experiment_id']:
                try:
                    metric=read_metrics(s.training,experiment,selected,loop['metric'],attempts=attempts)
                    slots=sorted(comparison_slot(u,files) for u in experiment['plan']['units'] if u['id'] in selected)
                    comparable=slots==loop['boundary']['comparison_slots']
                    state='verified' if comparable else 'comparison_mismatch'
                except (Conflict,ValueError,OSError,KeyError) as exc:
                    metric_error=str(exc);state='changed' if 'changed' in str(exc) else 'missing'
            terminal=[a for a in attempts if a.get('charged_seconds') is not None]
            charged=sum(a['charged_seconds'] for a in terminal)+experiment.get('input_preparation_wall_seconds',0.)
            actual=charged+sum(max(0,a.get('observed_seconds',0.)) for a in attempts if a.get('charged_seconds') is None)
            refs=[{'kind':'experiment','id':eid},{'kind':'round','id':rid}]
            if experiment.get('run_id'):refs.append({'kind':'run','id':experiment['run_id']})
            facts=dict(experiment_id=eid,round_id=rid,run_id=experiment.get('run_id'),purpose=experiment['plan'].get('purpose','formal'),
                metric=metric,comparable=comparable,delta=(metric['mean']-score['mean']) if metric and comparable and evidence=='verified' else None,
                metric_error=metric_error,actual_seconds=actual,charged_seconds=charged,estimated_seconds=(experiment['plan'].get('proposed_budget') or {}).get('max_wall_seconds'),
                unit_count=len(experiment['plan']['units']),completed_units=len({a['unit_id'] for a in terminal if a['status']=='completed' and a['scope_digest']==experiment['scope_digest']}),
                attempts=[{k:a.get(k) for k in ('id','run_id','unit_id','status','error','charged_seconds','plan_digest','scope_digest')} for a in attempts],
                plan_digest=experiment['plan_digest'],scope_digest=experiment['scope_digest'],needs_review=eid==item['experiment_id'] and item['state']!='reviewed' and experiment['status'] in ('completed','failed','stopped','budget_exhausted','cancelled') and bool(experiment.get('run_id')),
                budget=experiment.get('budget'),error=experiment.get('error'))
            if binding:facts['research_binding']=binding
            running=next((a for a in reversed(attempts) if a['status']=='running'),None)
            if running:
                from .training_progress import telemetry
                try:
                    tele=telemetry(s,pid,eid,running['id'],record=(experiment,attempts,[]),include_log=False)
                    facts['current']={'unit_id':running['unit_id'],'last_epoch':tele.last_epoch,'metrics':tele.points[-1]['metrics'] if tele.points else {}}
                except (ValueError,OSError,Missing):pass
            execution=experiment['status'] if experiment['status'] in ('queued','running','waiting_resource','stopping','completed','failed','stopped','paused','cancelled','budget_exhausted','needs_reconciliation') else 'registered'
            node('experiment',eid,experiment['plan']['title'],('待复盘：' if facts['needs_review'] else '')+item.get('hypothesis',''),plan_id,refs=refs,
                execution_state=execution,evidence_state=state,facts=facts)
        if item['state']=='reviewed' and formal:
            experiment_node=graph.store.node(db,lid,stable_id('experiment',formal['id']))
            structured=None
            if binding and binding.get('review_id'):
                try:structured=graph.store.node(db,lid,binding['review_id'])
                except Missing:pass
            node('review',rid,'实验复盘',item.get('conclusion',''),experiment_node['id'],refs=[round_ref],
                execution_state='completed',evidence_state=experiment_node['evidence_state'],
                content={**(structured['content'] if structured else {}),'conclusion':item.get('conclusion',''),'next_action':item.get('next_action','')},
                assessment=structured['assessment'] if structured else 'not_assessed',assessment_by=structured['assessment_by'] if structured else None,
                limitations=structured['limitations'] if structured else ['历史复盘为研究 Agent 原始判断，未作新的独立科学核验。'])
    # Parent relations are factual provenance; renderers never invent missing ancestry.
    for child in graph.store.objects(db,lid):
        if not child.get('parent_id'):continue
        try:parent=graph.store.node(db,lid,child['parent_id'])
        except Missing:continue
        edge=dict(id=stable_id('edge',[parent['id'],child['id'],'derives']),loop_id=lid,
            source_id=parent['id'],source_revision=parent['revision'],target_id=child['id'],target_revision=child['revision'],
            relation='derives',public_summary='已记录的派生关系',source_refs=child['source_refs'],origin='host_projection',created_by={'kind':'host_projection'})
        graph.store.put(db,lid,'edge',edge)
    return base_id
