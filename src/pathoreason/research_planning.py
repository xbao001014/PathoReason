"""Project planning records. No loop resumption, execution approval or budget allocation."""
import copy,json,time
from .contracts import canonical_digest
from .persistence import Conflict,Missing,encoded,uid
from .research_graph_contracts import GraphRef
from .research_graph_store import stable_id


def planning_graph_id(pid):
    return 'rpg_'+pid


def planning_context(service,db,cid):
    conv=service.store.check_conversation(db,cid)
    return dict(id=planning_graph_id(conv['project_id']),project_id=conv['project_id'],conversation_id=cid,
                state='planning',research_strategy='planning',planning_only=True,goal_id=None,
                revision=service.loops.graph.store.revision(db,planning_graph_id(conv['project_id'])))


class ProjectPlanning:
    def __init__(self,service,graph):self.s=service;self.graph=graph

    def inspect(self,row):
        cid=row['conversation_id'];pid=row['project_id']
        graph=self.graph.snapshot(cid,loop_id=planning_graph_id(pid))
        selected=set(json.loads(row['artifact_ids']))
        with self.s.store.connect() as db:
            artifacts=[json.loads(r[0]) for r in db.execute('SELECT document FROM artifacts WHERE project_id=? ORDER BY rowid DESC',(pid,))]
            historical=[{'id':r[0],'state':json.loads(r[1])['state']} for r in db.execute('SELECT id,document FROM innovation_loops WHERE project_id=?',(pid,))]
        sources=[{k:a[k] for k in ('id','title','sha256','media_type')} for a in artifacts if a['id'] in selected]
        parents=[]
        for baseline in self.s.loops.baselines(cid):
            experiment=self.s.training.account.view(baseline.experiment_id,pid)
            unit=next(u for u in experiment['plan']['units'] if u['id'] in baseline.unit_ids)
            parents.append(dict(experiment_id=baseline.experiment_id,title=baseline.title,task_id=experiment['plan']['task_id'],
                unit_ids=baseline.unit_ids,parameters={k:v for k,v in unit['parameters'].items() if k not in ('seed','fold','run')},
                metric=baseline.metric.model_dump(mode='json'),mean=baseline.mean))
        return {'scope':'project_planning','graph':graph.model_dump(mode='json'),'sources':sources,'parent_models':parents,
                'historical_loops':historical,'execution_authority':False,
                'next_steps':'Publish a versioned innovation-proposal/1 with research_context. Use graph_update with graph_scope=project to record its plan and proposal_artifact_ids. Call planning_draft with that graph_plan and an idempotency_key to register an unapproved design draft. Publish the existing-result analysis with analyses references. No executable plan, training, loop resumption or new environment is needed for these planning records.'}

    def mutate(self,row,key,body):
        if not key or body is None:raise ValueError('graph_mutation_identity_required')
        if body.node and body.node.content.kind not in ('hypothesis','plan','decision'):
            raise ValueError('planning_node_requires_hypothesis_plan_or_decision: publish existing-result analysis as a referenced artifact')
        digest=canonical_digest(body.model_dump(mode='json'));tid=row['id']
        with self.s.store.connect(True) as db:
            self.s.store.check_conversation(db,row['conversation_id'],writable=True)
            self.s.training._actor_running(db,{'kind':'agent','turn_id':tid})
            context=planning_context(self.s,db,row['conversation_id']);lid=context['id'];request='planning:'+key
            prior=db.execute('SELECT digest,document FROM research_graph_requests WHERE loop_id=? AND key=?',(lid,request)).fetchone()
            if prior:
                if prior[0]!=digest:raise Conflict('graph_idempotency_conflict')
                return json.loads(prior[1])
            if body.expected_graph_revision!=self.graph.store.revision(db,lid):raise Conflict('graph_revision_conflict')
            result={'node':self.graph.write_node(db,context,tid,body.node)} if body.node else {'edge':self.graph.write_edge(db,context,body.edge,tid)}
            self.graph.sync(db,context)
            result.update(graph_revision=self.graph.store.revision(db,lid),scope='project_planning',execution_authority=False)
            db.execute('INSERT INTO research_graph_requests VALUES(?,?,?,?)',(lid,request,digest,encoded(result)))
            return result

    def draft(self,row,body):
        if not body.idempotency_key or body.graph_plan is None:raise ValueError('planning_draft_plan_and_identity_required')
        tid=row['id'];pid=row['project_id'];actor={'kind':'agent','turn_id':tid}
        signature=canonical_digest({'graph_plan':body.graph_plan.model_dump(mode='json'),
                                    'graph_decision':body.graph_decision.model_dump(mode='json') if body.graph_decision else None})
        with self.s.store.connect(True) as db:
            self.s.store.check_conversation(db,row['conversation_id'],writable=True)
            self.s.training._actor_running(db,actor)
            context=planning_context(self.s,db,row['conversation_id']);lid=context['id'];key='draft:'+body.idempotency_key
            prior=db.execute('SELECT digest,document FROM research_graph_requests WHERE loop_id=? AND key=?',(lid,key)).fetchone()
            if prior:
                if prior[0]!=signature:raise Conflict('graph_idempotency_conflict')
                return json.loads(prior[1])
            self.graph.sync(db,context)
            ref=self.graph.verify_ref(db,context,body.graph_plan)
            if ref.kind!='node':raise ValueError('planning_draft_requires_plan_node')
            node=self.graph.store.node(db,lid,ref.id)
            if node['type']!='plan' or node['disposition']!='open' or node['evidence_state']!='verified':raise Conflict('planning_draft_plan_not_ready')
            parent=node['content']['parent_model'];source=self.s.training.account.get(db,parent['experiment']['id'],pid)
            # Copy an execution TEMPLATE, not a claimed implementation of the new method.
            # It cannot be approved or launched until a normal prepare validates its implementation.
            plan=copy.deepcopy(source['plan']);units=[u for u in plan['units'] if u['id'] in parent['unit_ids']]
            if len(units)!=len(parent['unit_ids']) or any(u['phase']!='fit' for u in units):raise Conflict('planning_parent_units_changed')
            if any(u['depends_on'] for u in units):raise Conflict('planning_template_dependencies_require_explicit_plan')
            inputs={i for u in units for i in u['input_ids']}
            plan.update(title=node['title'][:145]+'（规划草案）',units=units,inputs=[f for f in plan['inputs'] if f['id'] in inputs],
                        evaluation='development_only',purpose='formal',gpu_pilot=None,execution_profiles=None,proposed_budget=None)
            plan['protocol']=plan['protocol'][:3600]+'\n规划草案：当前执行配置为所引父模型的模板，创新差异需实现并重新 prepare；此登记不授权运行。'
            from .training_contracts import TrainingPlan
            from .training_files import digest
            from .training_service import plan_scope
            plan=TrainingPlan.model_validate(plan).model_dump(mode='json')
            from .research_links import proposal_references,append_artifact_link
            proposals=proposal_references(self.s,db,pid,lid,ref.id,ref.revision)
            binding={'scope':'project_planning','loop_id':lid,'plan_id':ref.id,'plan_revision':ref.revision,'plan_sha256':ref.sha256,'proposal_refs':proposals}
            if body.graph_decision:
                decision=self.graph.verify_ref(db,context,body.graph_decision);choice=self.graph.store.node(db,lid,decision.id)
                if choice['type']!='decision' or choice['content']['selected']['id']!=ref.id or choice['content']['selected']['revision']!=ref.revision:raise Conflict('graph_decision_plan_mismatch')
                binding.update(decision_id=decision.id,decision_revision=decision.revision)
            eid=uid('exp');planning={'execution_preparation_required':True,'design':node['content'],
                'template_experiment_id':source['id'],'template_plan_digest':source['plan_digest'],'template_unit_ids':parent['unit_ids']}
            raw=dict(id=eid,project_id=pid,conversation_id=row['conversation_id'],revision=1,plan=plan,plan_digest=digest(plan),
                     scope_digest=plan_scope(plan),status='draft',authorized=False,budget=None,run_id=None,error=None,
                     created_at=time.time(),prepared_turn_id=tid,planning=planning,research_binding=binding)
            db.execute('INSERT INTO training_experiments VALUES(?,?,?)',(eid,pid,encoded(raw)))
            db.execute('INSERT INTO training_plan_revisions VALUES(?,?,?)',(eid,1,encoded({'plan':plan,'actor':actor,'at':time.time()})))
            self.s.training.account.event(db,eid,'planning_draft_registered',actor=actor,research_binding=binding)
            for proposal in proposals:
                append_artifact_link(self.s,db,pid,proposal['artifact_id'],{'relation':'references','sources':[{'kind':'experiment','id':eid}],
                    'reason':'该候选对应的新规划草案；未准备执行实现，也未授权训练。'},actor)
            result=dict(experiment_id=eid,revision=1,status='draft',authorized=False,budget=None,
                        research_binding=binding,planning=planning,execution_authority=False)
            db.execute('INSERT INTO research_graph_requests VALUES(?,?,?,?)',(lid,key,signature,encoded(result)))
            self.sync(db,context)
            return result

    def sync(self,db,context):
        lid=context['id'];pid=context['project_id']
        for row in db.execute("SELECT document FROM training_experiments WHERE project_id=? AND json_extract(document,'$.research_binding.scope')='project_planning'",(pid,)):
            raw=json.loads(row[0]);binding=raw['research_binding']
            if binding['loop_id']!=lid:continue
            parent=self.graph.store.node(db,lid,binding['plan_id'])
            verified=parent['revision']==binding['plan_revision'] and parent['evidence_state']=='verified'
            self.graph.store.put(db,lid,'node',dict(id=stable_id('experiment',raw['id']),loop_id=lid,project_id=pid,type='experiment',
                title=raw['plan']['title'],public_summary='设计已登记，执行实现待准备；训练需单独授权。' if raw.get('planning',{}).get('execution_preparation_required') else '已准备执行配置；授权与执行以实验记录为准。',
                parent_id=parent['id'],source_refs=[{'kind':'node','id':parent['id'],'revision':binding['plan_revision'],'sha256':binding['plan_sha256']}],
                execution_state=raw['status'] if raw['status']!='ready' else 'registered',evidence_state='verified' if verified else 'changed',
                facts={'experiment_id':raw['id'],'plan_digest':raw['plan_digest'],'research_binding':binding,'planning':raw.get('planning'),
                       'authorized':raw['authorized'],'budget':raw['budget']},origin='host_projection',created_by={'kind':'host_projection'}))
        for child in self.graph.store.objects(db,lid):
            if not child.get('parent_id'):continue
            parent=self.graph.store.node(db,lid,child['parent_id'])
            self.graph.store.put(db,lid,'edge',dict(id=stable_id('edge',[parent['id'],child['id'],'derives']),loop_id=lid,
                source_id=parent['id'],source_revision=parent['revision'],target_id=child['id'],target_revision=child['revision'],
                relation='derives',public_summary='已记录的派生关系',source_refs=child['source_refs'],origin='host_projection',created_by={'kind':'host_projection'}))
