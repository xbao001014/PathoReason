"""Loop-scoped graph service: factual projections plus versioned public Agent records."""
import json
import threading
import time
from collections import OrderedDict
from .contracts import canonical_digest
from .persistence import Conflict,Missing,encoded,now,uid
from .research_graph_contracts import GraphSnapshot,GraphChanges,GraphRef,Decision,Knowledge,Review,Candidate
from .research_graph_store import GraphStore,stable_id
from .research_graph_projection import project


class ResearchGraph:
    def __init__(self,service,loops):
        self.s=service;self.loops=loops;self.store=GraphStore(service.store)
        self._view_lock=threading.Lock()
        self._view_syncs=OrderedDict()

    def loop(self,db,cid,loop_id=None):
        conv=self.s.store.check_conversation(db,cid)
        from .research_planning import planning_graph_id,planning_context
        if loop_id==planning_graph_id(conv['project_id']):return planning_context(self.s,db,cid)
        if loop_id:
            row=db.execute('SELECT document FROM innovation_loops WHERE id=? AND project_id=? AND (conversation_id=? OR EXISTS (SELECT 1 FROM innovation_loop_aliases a WHERE a.loop_id=innovation_loops.id AND a.conversation_id=?))',(loop_id,conv['project_id'],cid,cid)).fetchone()
            loop=json.loads(row[0]) if row else None
        else:loop=self.loops.ledger.latest(db,cid)
        if not loop:raise Missing('innovation_loop_not_found')
        return loop

    def progress_hashes(self,db,tid,evidence):
        loop=self.loops.for_turn(db,tid)
        graph=loop and loop.get('research_strategy','legacy')=='graph'
        hashes={e['sha256'] for e in evidence if e['kind']!='task_check'
                and (not graph or e['kind'] in ('training_attempt','innovation_review','task_source_check'))}
        for item in evidence:
            if item['kind']!='task_check':continue
            row=db.execute('SELECT document FROM task_code_checks WHERE id=?',(item['id'],)).fetchone()
            if not row:continue
            check=json.loads(row[0]);files=check['code']['files']
            source={name:value['sha256'] for name,value in files.items() if name.endswith('.py') or name=='requirements.lock'}
            if source:hashes.add(canonical_digest({'kind':'checked_research_source','files':source}))
        return hashes

    def _metadata(self,db,loop):
        if loop.get('planning_only'):
            nodes=self.store.objects(db,loop['id'])
            latest=next((n['id'] for n in reversed(nodes) if n['origin']=='agent'),None)
            return dict(loop_id=loop['id'],project_id=loop['project_id'],loop_state='planning',strategy='planning',
                        baseline_node_id='',current_node_id=latest,scientific_approval=False)
        row=db.execute('''SELECT id FROM research_graph_nodes WHERE loop_id=?
            AND json_extract(document,'$.type')='experiment'
            AND json_extract(document,'$.execution_state') IN ('queued','running','waiting_resource')
            ORDER BY rowid DESC LIMIT 1''',(loop['id'],)).fetchone()
        current=row[0] if row else None
        best=loop.get('best_result') or {}
        best_id=stable_id('experiment',best['experiment_id']) if best.get('experiment_id') else None
        baseline=loop['baseline']['metric']['mean']
        if not best or (best['mean']<=baseline if loop['metric']['direction']=='maximize' else best['mean']>=baseline):
            best_id=stable_id('baseline',loop['id'])
        return dict(schema_version=GraphSnapshot.model_fields['schema_version'].default,loop_id=loop['id'],project_id=loop['project_id'],
            loop_state=loop['state'],loop_reason=loop.get('reason'),strategy=loop.get('research_strategy','legacy'),
            baseline_node_id=stable_id('baseline',loop['id']),current_node_id=current,best_node_id=best_id,scientific_approval=False)

    def _snapshot(self,db,loop):
        return GraphSnapshot(**self._metadata(db,loop),graph_revision=self.store.revision(db,loop['id']),
            nodes=self.store.objects(db,loop['id']),edges=self.store.objects(db,loop['id'],'edge'))

    def _prepare_view(self,cid,loop_id=None):
        """Coalesce viewer-only projection work; Agent reads and writes remain strict."""
        with self._view_lock:
            with self.s.store.connect() as db:
                loop=self.loop(db,cid,loop_id)
                token=(loop['revision'],self.store.revision(db,loop['id']))
            prior=self._view_syncs.get(loop['id'])
            if prior and prior[0]==token and time.monotonic()-prior[1]<2.:
                self._view_syncs.move_to_end(loop['id'])
                return
            with self.s.store.connect(True) as db:
                loop=self.loop(db,cid,loop_id);self.sync(db,loop)
                token=(loop['revision'],self.store.revision(db,loop['id']))
            self._view_syncs[loop['id']]=(token,time.monotonic())
            self._view_syncs.move_to_end(loop['id'])
            while len(self._view_syncs)>24:self._view_syncs.popitem(last=False)

    def snapshot(self,cid,*,viewer=False,loop_id=None):
        if viewer:self._prepare_view(cid,loop_id)
        with self.s.store.connect(not viewer) as db:
            if viewer:db.execute('BEGIN')
            loop=self.loop(db,cid,loop_id)
            if not viewer:self.sync(db,loop)
            return self._snapshot(db,loop)

    def changes(self,cid,after,limit=200,*,viewer=False,loop_id=None):
        if after<0 or not 1<=limit<=500:raise ValueError('graph_invalid_cursor')
        if viewer:self._prepare_view(cid,loop_id)
        with self.s.store.connect(not viewer) as db:
            if viewer:db.execute('BEGIN')
            loop=self.loop(db,cid,loop_id)
            if not viewer:self.sync(db,loop)
            revision=self.store.revision(db,loop['id'])
            rows=db.execute('SELECT document FROM research_graph_changes WHERE loop_id=? AND revision>? ORDER BY revision LIMIT ?',
                            (loop['id'],after,limit+1)).fetchall()
            changes=[json.loads(r[0]) for r in rows[:limit]]
            reset=after>revision or bool(changes and changes[0]['revision']!=after+1)
            return GraphChanges(loop_id=loop['id'],after=after,graph_revision=revision,changes=[] if reset else changes,
                                reset_required=reset,has_more=len(rows)>limit,
                                meta=self._metadata(db,loop))

    def detail(self,cid,nid,before=None,*,viewer=False,loop_id=None):
        if before is not None and before<1:raise ValueError('graph_invalid_version_cursor')
        with self.s.store.connect(not viewer) as db:
            if viewer:db.execute('BEGIN')
            loop=self.loop(db,cid,loop_id)
            if not viewer:self.sync(db,loop)
            node=self.store.node(db,loop['id'],nid)
            versions=[json.loads(r[0]) for r in db.execute('SELECT document FROM research_graph_versions WHERE loop_id=? AND kind=? AND id=? AND revision<? ORDER BY revision DESC LIMIT 51',
                                                         (loop['id'],'node',nid,before or node['revision']+1))]
            return {'node':node,'versions':versions[:50],'has_more':len(versions)>50,
                    'next_before':versions[49]['revision'] if len(versions)>50 else None,'graph_revision':self.store.revision(db,loop['id'])}

    def sync(self,db,loop):
        if loop.get('planning_only'):self.loops.planning.sync(db,loop)
        else:project(self,db,loop)
        for node in self.store.objects(db,loop['id']):
            if node['origin']!='agent':continue
            try:
                refs=list(node['source_refs']);content=node['content']
                for key in ('selected','supersedes'):
                    if content.get(key):refs.append(content[key])
                if content.get('parent_model'):refs.append(content['parent_model']['experiment'])
                for control in content.get('matched_controls',[]):refs.append(control['experiment'])
                for ref in refs:self.verify_ref(db,loop,GraphRef.model_validate(ref))
                state='verified'
            except (Conflict,Missing,ValueError,OSError):state='changed'
            if node['evidence_state']!=state:
                node['evidence_state']=state;self.store.put(db,loop['id'],'node',node)
        if loop.get('planning_only'):self.loops.planning.sync(db,loop)

    def verify_ref(self,db,loop,ref):
        lid=loop['id'];pid=loop['project_id'];value=None;revision=None
        if ref.kind=='node':
            value=self.store.node(db,lid,ref.id);revision=value['revision']
            if ref.revision is None:raise ValueError('graph_node_reference_revision_required')
            if value['evidence_state']=='changed':raise Conflict('graph_evidence_changed')
        elif ref.kind=='round':
            row=db.execute('SELECT document FROM innovation_loop_rounds WHERE id=? AND loop_id=?',(ref.id,lid)).fetchone()
            if row:
                from .research_graph_sources import round_reference_value
                value=round_reference_value(self,db,loop,json.loads(row[0]),ref.sha256)
        elif ref.kind in ('experiment','run','attempt'):
            if ref.kind=='attempt':
                row=db.execute('SELECT experiment_id,document FROM training_attempts WHERE id=?',(ref.id,)).fetchone()
                eid=row[0] if row else None;value=json.loads(row[1]) if row else None
            elif ref.kind=='run':
                row=db.execute("SELECT id,document FROM training_experiments WHERE json_extract(document,'$.run_id')=? AND project_id=?",(ref.id,pid)).fetchone()
                eid=row[0] if row else None;value={'run_id':ref.id,'experiment_id':eid,'plan_digest':json.loads(row[1])['plan_digest']} if row else None
                if row is None:
                    row=db.execute('''SELECT a.experiment_id,a.document FROM training_attempts a JOIN training_experiments t ON t.id=a.experiment_id
                        WHERE json_extract(a.document,'$.run_id')=? AND t.project_id=? ORDER BY a.rowid LIMIT 1''',(ref.id,pid)).fetchone()
                    eid=row[0] if row else None
                    value={'run_id':ref.id,'experiment_id':eid,'plan_digest':json.loads(row[1])['plan_digest']} if row else None
            else:eid=ref.id
            member=db.execute('SELECT 1 FROM innovation_loop_experiments WHERE experiment_id=? AND loop_id=?',(eid,lid)).fetchone()
            if not loop.get('planning_only') and not member and eid!=loop['baseline']['experiment_id']:raise Conflict('graph_reference_outside_loop')
            experiment=self.s.training.account.get(db,eid,pid)
            projected_id=stable_id('baseline',lid) if not loop.get('planning_only') and eid==loop['baseline']['experiment_id'] else stable_id('experiment',eid)
            try:projected=self.store.node(db,lid,projected_id)
            except Missing:projected=None
            if projected and projected['evidence_state']=='changed':raise Conflict('graph_evidence_changed')
            if ref.kind=='experiment':value=experiment;revision=experiment['revision']
            if ref.kind=='attempt':
                if value['plan_digest']!=experiment['plan_digest'] or value['scope_digest']!=experiment['scope_digest']:
                    from .training_files import digest
                    from .training_service import plan_scope
                    historical=False
                    for previous in db.execute('SELECT document FROM training_plan_revisions WHERE experiment_id=?',(eid,)):
                        plan=json.loads(previous[0])['plan']
                        if digest(plan)==value['plan_digest'] and plan_scope(plan)==value['scope_digest']:historical=True;break
                    if not historical:raise Conflict('graph_evidence_changed')
                # Runtime observations are mutable; bind immutable receipt identity and outputs.
                value={k:value.get(k) for k in ('id','run_id','unit_id','status','plan_digest','scope_digest','files','charged_seconds')}
        else:
            row=db.execute('SELECT document FROM artifacts WHERE id=? AND project_id=?',(ref.id,pid)).fetchone()
            value=json.loads(row[0]) if row else None
            # Historical publication has no loop identity; require an actual goal receipt binding.
            bound=bool(loop.get('planning_only'))
            for checkpoint in db.execute('SELECT checkpoint FROM goal_turns WHERE goal_id=? AND checkpoint IS NOT NULL',(loop.get('goal_id'),)):
                refs=json.loads(checkpoint[0]).get('verified_evidence',[])
                if any(e.get('kind')=='artifact' and e['id']==ref.id for e in refs):bound=True;break
            if value and not bound:
                bound=any(link.get('source_sha256')==value['sha256'] and link.get('relation') in ('describes','informs','adapted_from') and
                    any(r['kind']=='node' and r['loop_id']==lid and db.execute("SELECT 1 FROM research_graph_versions WHERE loop_id=? AND kind='node' AND id=? AND revision=?",(lid,r['id'],r['revision'])).fetchone() for r in link['sources'])
                    for link in value.get('research_links',[]))
            if not bound:raise Conflict('graph_artifact_loop_binding_required')
            if value:
                self.s.artifact_bytes(value)
                if ref.sha256 and ref.sha256!=value['sha256']:raise Conflict('graph_evidence_changed')
                return GraphRef(kind='artifact',id=ref.id,sha256=value['sha256'])
        if value is None:raise Missing('graph_reference_not_found')
        if ref.revision is not None and revision!=ref.revision:raise Conflict('graph_reference_revision_conflict')
        sha=canonical_digest(value)
        if ref.sha256 and ref.sha256!=sha:raise Conflict('graph_evidence_changed')
        return GraphRef(kind=ref.kind,id=ref.id,revision=revision,sha256=sha)

    def mutate(self,tid,key,body):
        payload=body.model_dump(mode='json');digest=canonical_digest(payload)
        with self.s.store.connect(True) as db:
            loop=self.loops.for_turn(db,tid)
            if not loop:raise Conflict('innovation_loop_delegation_required')
            lid=loop['id'];prior=db.execute('SELECT digest,document FROM research_graph_requests WHERE loop_id=? AND key=?',(lid,key)).fetchone()
            if prior:
                if prior[0]!=digest:raise Conflict('graph_idempotency_conflict')
                return json.loads(prior[1])
            self.loops.ledger.require_active(db,lid)
            self.s.store.check_conversation(db,loop['conversation_id'],writable=True)
            self.sync(db,loop)
            current=self.store.revision(db,lid)
            if body.expected_graph_revision!=current:
                changes=[json.loads(r[0]) for r in db.execute('SELECT document FROM research_graph_changes WHERE loop_id=? AND revision>? ORDER BY revision',
                                                              (lid,body.expected_graph_revision))]
                # Epoch/time receipts may advance while the model composes a note. Rebase
                # only host facts; author edits and exact source/node versions still fence writes.
                if body.expected_graph_revision>current or any(c['value']['origin']!='host_projection' for c in changes):
                    raise Conflict('graph_revision_conflict')
            if body.node:
                result=self.write_node(db,loop,tid,body.node)
                result={'node':result}
            else:result={'edge':self.write_edge(db,loop,body.edge,tid)}
            self.sync(db,loop)
            if body.node:result['node']=self.store.node(db,lid,result['node']['id'])
            result['graph_revision']=self.store.revision(db,lid)
            db.execute('INSERT INTO research_graph_requests VALUES(?,?,?,?)',(lid,key,digest,encoded(result)))
            return result

    def write_node(self,db,loop,tid,body):
        from .research_graph_sources import source_reference
        lid=loop['id'];proposals=[]
        old=self.store.node(db,lid,body.id) if body.id else None
        if old and (old['origin']!='agent' or old['revision']!=body.expected_revision):raise Conflict('graph_node_revision_conflict')
        inherited=[r['artifact_id'] for r in (old or {}).get('facts',{}).get('proposal_refs',[])]
        explicit=set(body.proposal_artifact_ids)|{r.id for r in body.source_refs if r.kind=='artifact'}
        artifact_ids=list(dict.fromkeys([*body.proposal_artifact_ids,*[r.id for r in body.source_refs if r.kind=='artifact'],*inherited])) if isinstance(body.content,Candidate) else []
        for aid in artifact_ids:
            row=db.execute('SELECT document FROM artifacts WHERE id=? AND project_id=?',(aid,loop['project_id'])).fetchone()
            if not row:raise Missing('graph_proposal_artifact_not_found')
            artifact=json.loads(row[0])
            try:raw=json.loads(self.s.artifact_bytes(artifact))
            except ValueError:
                if aid in body.proposal_artifact_ids:raise ValueError('graph_proposal_artifact_invalid')
                continue
            if (not isinstance(raw,dict) or raw.get('schema_version')!='pathoreason.innovation-proposal/1') and aid not in body.proposal_artifact_ids:continue
            from .research_workbench import InnovationProposal
            proposal=InnovationProposal.model_validate(raw)
            proposals.append((artifact,proposal))
        known={a['id']:a for a,p in proposals}
        refs=[]
        for r in body.source_refs:
            if r.kind=='artifact' and r.id in known:
                if r.sha256 and r.sha256!=known[r.id]['sha256']:raise Conflict('graph_evidence_changed')
                refs.append({'kind':'artifact','id':r.id,'sha256':known[r.id]['sha256'],'revision':None})
            else:refs.append(source_reference(self,db,loop,r))
        for artifact,proposal in proposals:
            aid=artifact['id']
            reference={'kind':'artifact','id':aid,'sha256':artifact['sha256'],'revision':None}
            if not any(r['kind']=='artifact' and r['id']==aid for r in refs):refs.append(reference)
        if old and old['type']!=body.content.kind:raise Conflict('graph_node_type_immutable')
        parent=self.verify_ref(db,loop,body.parent) if body.parent else None
        if parent and parent.kind!='node':raise ValueError('graph_parent_node_required')
        nid=body.id or uid('rgn');ancestor=parent.id if parent else None;seen={nid}
        if any(r.kind=='node' and r.id==nid for r in body.source_refs):raise Conflict('graph_self_evidence')
        while ancestor:
            if ancestor in seen:raise Conflict('graph_parent_cycle')
            seen.add(ancestor);ancestor=self.store.node(db,lid,ancestor)['parent_id']
        content=body.content.model_dump(mode='json')
        facts={}
        if parent:content['parent_ref']=parent.model_dump(mode='json')
        if isinstance(body.content,Candidate):
            model=body.content.parent_model;verified=self.verify_ref(db,loop,model.experiment)
            if verified.kind!='experiment':raise Conflict('graph_parent_model_experiment_required')
            experiment=self.s.training.account.get(db,verified.id,loop['project_id'])
            units=[u for u in experiment['plan']['units'] if u['id'] in model.unit_ids]
            if len(units)!=len(model.unit_ids) or any(u['phase']!='fit' for u in units):raise Conflict('graph_parent_model_units_invalid')
            variants={canonical_digest({k:v for k,v in u['parameters'].items() if k not in ('seed','fold','run')}) for u in units}
            if len(variants)!=1:raise Conflict('graph_parent_model_one_variant_required')
            from .innovation_loops import read_metrics
            if loop.get('planning_only'):
                from .innovation_baselines import discover_metric,metric_profiles
                attempts=self.s.training.account.attempts(db,experiment['id'])
                found=discover_metric(self.s.training,{**experiment,'attempts':attempts},units,metric_profiles(),read_metrics)
                if not found:raise Conflict('planning_parent_model_completed_metrics_required')
            else:read_metrics(self.s.training,experiment,model.unit_ids,loop['metric'],attempts=self.s.training.account.attempts(db,experiment['id']))
            content['parent_model']['experiment']=verified.model_dump(mode='json')
            facts['parent_model_parameters']=units[0]['parameters']
            if proposals:facts['proposal_refs']=[{'artifact_id':a['id'],'sha256':a['sha256'],'task_id':p.task_id,'proposal_id':p.proposal_id,'revision':p.revision} for a,p in proposals]
        if isinstance(body.content,Decision):
            selected=self.verify_ref(db,loop,body.content.selected)
            if selected.kind!='node' or self.store.node(db,lid,selected.id)['type']!='plan':raise ValueError('graph_decision_requires_plan')
            content['selected']=selected.model_dump(mode='json')
            for item in body.content.deferred:self.verify_ref(db,loop,item.node)
            from .innovation_loop_budget import remaining_seconds
            if not loop.get('planning_only') and body.content.expected_seconds>remaining_seconds(loop):raise Conflict('graph_decision_cost_exceeds_remaining')
        if isinstance(body.content,Knowledge) and body.content.supersedes:
            prior=self.verify_ref(db,loop,body.content.supersedes)
            if prior.kind!='node' or self.store.node(db,lid,prior.id)['type']!='knowledge':raise ValueError('graph_supersedes_requires_knowledge')
            if prior.id==nid:raise Conflict('graph_supersedes_self')
            content['supersedes']=prior.model_dump(mode='json')
        if isinstance(body.content,Review):self.validate_review_controls(db,loop,body,content)
        if loop.get('planning_only'):facts['planning_only']=True
        value=dict(id=nid,loop_id=lid,project_id=loop['project_id'],type=body.content.kind,title=body.title,
            public_summary=body.public_summary,parent_id=parent.id if parent else None,source_refs=refs,
            execution_state='draft' if body.content.kind in ('hypothesis','plan') else 'registered',evidence_state='verified',assessment=body.assessment,assessment_by=tid,
            limitations=body.limitations,disposition=body.disposition,content=content,
            facts=facts,
            created_by=old['created_by'] if old else {'kind':'agent','turn_id':tid},origin='agent')
        if old is None:
            keys=('type','parent_id','source_refs','content','assessment','limitations','disposition')
            identity=canonical_digest({k:value[k] for k in keys})
            for previous in self.store.objects(db,lid):
                if previous['origin']=='agent' and canonical_digest({k:previous[k] for k in keys})==identity:
                    return previous
        result=self.store.put(db,lid,'node',value)
        if proposals:
            from .research_links import append_artifact_link
            for artifact,proposal in proposals:
                append_artifact_link(self.s,db,loop['project_id'],artifact['id'],{
                    'relation':'informs','sources':[{'kind':'node','loop_id':lid,'id':result['id'],'revision':result['revision']}],
                    'reason':'研究 Agent 显式使用该方案文件版本作为来源。' if artifact['id'] in explicit else '延续该节点已有的方案来源；节点修订与原报告版本均保留。'},
                    {'kind':'agent' if artifact['id'] in explicit else 'host_revision','turn_id':tid})
        return result

    def validate_review_controls(self,db,loop,body,content):
        """Check necessary matched receipts, never the truth of a causal interpretation."""
        review=body.content
        needs_match=review.attribution!='none' or review.claim_scope!='configuration'
        if not needs_match and not review.matched_controls:return
        if not review.matched_controls:raise Conflict('graph_matched_controls_required')
        from .innovation_loops import comparison_slot,read_metrics
        candidates=[]
        for ref in body.source_refs:
            if ref.kind=='experiment':candidates.append(ref.id)
            if ref.kind=='node':
                n=self.store.node(db,loop['id'],ref.id)
                if n['type']=='experiment' and n['facts'].get('experiment_id'):candidates.append(n['facts']['experiment_id'])
        candidates=set(candidates)
        if len(candidates)>1:
            # An explicitly declared control may also appear in source_refs.
            # Keep paired experiments when their comparison units are disjoint.
            controls={}
            for control in review.matched_controls:
                controls.setdefault(control.experiment.id,set()).update(control.unit_ids)
            selected=set()
            for candidate_id in candidates:
                if candidate_id not in controls:
                    selected.add(candidate_id);continue
                row=db.execute('SELECT r.document FROM innovation_loop_rounds r JOIN innovation_loop_experiments e ON r.id=e.round_id WHERE e.experiment_id=? AND e.loop_id=?',
                               (candidate_id,loop['id'])).fetchone()
                if row:
                    item=json.loads(row[0])
                    if item['experiment_id']==candidate_id and not set(item['comparison_unit_ids'])&controls[candidate_id]:selected.add(candidate_id)
            candidates=selected
        if len(set(candidates))!=1:raise Conflict('graph_review_one_candidate_experiment_required')
        eid=next(iter(candidates))
        row=db.execute('SELECT r.document FROM innovation_loop_rounds r JOIN innovation_loop_experiments e ON r.id=e.round_id WHERE e.experiment_id=? AND e.loop_id=?',(eid,loop['id'])).fetchone()
        if not row:raise Conflict('graph_review_formal_candidate_required')
        item=json.loads(row[0]);experiment=self.s.training.account.get(db,eid,loop['project_id'])
        binding=item.get('graph_binding') or {};parent_parameters=None
        if binding.get('plan_id'):
            candidate=self.store.node(db,loop['id'],binding['plan_id'])
            parent_parameters=candidate['facts'].get('parent_model_parameters')
        units=item['comparison_unit_ids'];files={f['id']:f for f in experiment['plan']['inputs']}
        slots={comparison_slot(u,files) for u in experiment['plan']['units'] if u['id'] in units}
        read_metrics(self.s.training,experiment,units,loop['metric'],attempts=self.s.training.account.attempts(db,eid))
        matches=set()
        for index,control in enumerate(review.matched_controls):
            verified=self.verify_ref(db,loop,control.experiment)
            if verified.kind!='experiment':raise Conflict('graph_control_experiment_required')
            if verified.id==eid and set(control.unit_ids)&set(units):
                raise Conflict('graph_control_candidate_overlap')
            raw=self.s.training.account.get(db,verified.id,loop['project_id'])
            chosen=[u for u in raw['plan']['units'] if u['id'] in control.unit_ids]
            if len(chosen)!=len(control.unit_ids):raise Conflict('graph_control_units_invalid')
            if len({canonical_digest({k:v for k,v in u['parameters'].items() if k not in ('seed','fold','run')}) for u in chosen})!=1:
                raise Conflict('graph_control_one_model_required')
            if parent_parameters is not None:
                expected=parent_parameters.get('model_name',parent_parameters.get('model'))
                if expected is not None and any(u['parameters'].get('model_name',u['parameters'].get('model'))!=expected for u in chosen):
                    raise Conflict('graph_control_parent_model_mismatch')
            read_metrics(self.s.training,raw,control.unit_ids,loop['metric'],attempts=self.s.training.account.attempts(db,raw['id']))
            inputs={f['id']:f for f in raw['plan']['inputs']}
            matches.update(comparison_slot(u,inputs) for u in chosen)
            content['matched_controls'][index]['experiment']=verified.model_dump(mode='json')
        if needs_match and not slots.issubset(matches):raise Conflict('graph_matched_seed_split_controls_missing')
        content['matched_slots_verified']=slots.issubset(matches)

    def bind_proposal(self,db,loop,body):
        if loop.get('research_strategy','legacy')!='graph':return None
        if body.graph_plan is None or body.graph_decision is None:raise Conflict('graph_selected_plan_and_decision_required')
        self.sync(db,loop)
        plan=self.verify_ref(db,loop,body.graph_plan);decision=self.verify_ref(db,loop,body.graph_decision)
        if plan.kind!='node' or decision.kind!='node':raise Conflict('graph_proposal_nodes_required')
        candidate=self.store.node(db,loop['id'],plan.id);choice=self.store.node(db,loop['id'],decision.id)
        if candidate['type']!='plan' or choice['type']!='decision' or candidate['origin']!='agent' or choice['origin']!='agent':
            raise Conflict('graph_structured_candidate_required')
        if candidate['disposition']!='open' or choice['evidence_state']!='verified' or candidate['evidence_state']!='verified':
            raise Conflict('graph_selected_branch_not_ready')
        chosen=choice['content']['selected']
        if chosen['id']!=plan.id or chosen['revision']!=plan.revision:raise Conflict('graph_decision_plan_mismatch')
        from .innovation_loop_budget import remaining_seconds
        if choice['content']['expected_seconds']>remaining_seconds(loop):raise Conflict('graph_decision_cost_exceeds_remaining')
        from .research_links import proposal_references
        refs=proposal_references(self.s,db,loop['project_id'],loop['id'],plan.id,plan.revision)
        return {'plan_id':plan.id,'plan_revision':plan.revision,'decision_id':decision.id,'decision_revision':decision.revision,
                **({'proposal_refs':refs} if refs else {})}

    def bind_review(self,db,loop,item,body,experiment):
        if loop.get('research_strategy','legacy')!='graph':return
        if body.graph_review is None:raise Conflict('graph_structured_review_required')
        self.sync(db,loop)
        ref=self.verify_ref(db,loop,body.graph_review)
        if ref.kind!='node':raise Conflict('graph_review_node_required')
        node=self.store.node(db,loop['id'],ref.id)
        if node['type']!='review' or node['origin']!='agent':raise Conflict('graph_review_node_required')
        sources=node['source_refs']
        if not any((r['kind']=='experiment' and r['id']==experiment['id']) or
                   (r['kind']=='node' and self.store.node(db,loop['id'],r['id'])['facts'].get('experiment_id')==experiment['id']) for r in sources):
            raise Conflict('graph_review_experiment_mismatch')
        item.setdefault('graph_binding',{}).update(review_id=ref.id,review_revision=ref.revision)

    def validate_launch(self,db,loop,experiment):
        if loop.get('research_strategy','legacy')!='graph':return
        self.sync(db,loop)
        row=db.execute('SELECT r.document FROM innovation_loop_rounds r JOIN innovation_loop_experiments e ON r.id=e.round_id WHERE e.experiment_id=? AND e.loop_id=?',(experiment['id'],loop['id'])).fetchone()
        if not row:raise Conflict('graph_bound_proposal_required')
        binding=json.loads(row[0]).get('graph_binding') or {}
        for key in ('plan','decision'):
            node=self.store.node(db,loop['id'],binding.get(key+'_id',''))
            if node['revision']!=binding.get(key+'_revision') or node['evidence_state']!='verified' or node['disposition']!='open':
                raise Conflict('graph_registered_choice_changed')

    def write_edge(self,db,loop,body,tid):
        from .research_graph_sources import source_reference
        refs=[source_reference(self,db,loop,r) for r in body.source_refs]
        source=self.verify_ref(db,loop,body.source);target=self.verify_ref(db,loop,body.target)
        if source.kind!='node' or target.kind!='node':raise ValueError('graph_edge_nodes_required')
        return self.store.put(db,loop['id'],'edge',dict(id=stable_id('edge',[source.id,source.revision,target.id,target.revision,body.relation]),
            loop_id=loop['id'],source_id=source.id,source_revision=source.revision,target_id=target.id,target_revision=target.revision,
            relation=body.relation,public_summary=body.public_summary,source_refs=refs,origin='agent',created_by={'kind':'agent','turn_id':tid}))

    def prompt(self,tid):
        with self.s.store.connect() as db:loop=self.loops.for_turn(db,tid)
        if not loop:return ''
        snapshot=self.snapshot(loop['conversation_id'])
        nodes=snapshot.nodes
        # Bounded summaries never replace the full records or their limitations.
        relevant=[n for n in nodes if n.type in ('baseline','decision','knowledge') or n.execution_state in ('running','queued')]
        relevant=[*relevant[-18:],*[n for n in nodes[-12:] if n not in relevant[-18:]]]
        return '\nHOST RESEARCH GRAPH SUMMARY: '+encoded({'loop_id':loop['id'],'graph_revision':snapshot.graph_revision,
            'strategy':snapshot.strategy,'node_count':len(nodes),'truncated':len(relevant)<len(nodes),
            'nodes':[{**{k:n.model_dump()[k] for k in ('id','revision','type','title','parent_id','evidence_state','assessment','disposition')},
                'public_summary':n.public_summary[:500],'limitations':n.limitations,
                'applicability':n.content.get('applicability'),'source_refs':[r.model_dump() for r in n.source_refs]} for n in relevant]})+'''
Use innovation graph_inspect for the complete graph before choosing the next branch. Graph edits are public
records, not proof of scientific progress. Preserve source versions, counterexamples and uncertainty.
For strategy=graph, save typed graph_update records before propose: a hypothesis with competing explanations,
candidate plan(s) with controls/readouts/differences/cost/stopping conditions, and a decision selecting a plan
with its exact node revision, baseline relevance, information value and deferred alternatives. Use graph_plan
and graph_decision node references in propose. Do not request another user approval for an in-scope direction.
After training save a typed review referencing the actual experiment, then pass graph_review in review.
Round references bind registered proposal identity, not mutable workflow status or review prose. Use the
actual experiment/run/attempt for quantitative evidence. Legacy full-document round hashes stay strict;
an invalid old reference needs an explicit, evidence-checked Agent revision, never silent rebinding.
Engineering/measurement failure is indeterminate, not a mechanism rejection. Attribution to seed noise,
method effect or mechanism requires actual matched_controls experiment references and unit_ids covering the
candidate seeds/splits. Paired controls may share an experiment but must use units disjoint from the candidate
comparison units; without matched receipts use attribution=none and preserve missing controls and uncertainty.
Maintain experiment/branch/cumulative knowledge with applicability, limitations and original evidence refs;
supersedes records revisions without deleting earlier entries. All branches deferred never ends a time-only loop.
graph_revision is independent of loop/experiment revisions. On a graph_revision_conflict inspect the current
graph and retry only the intended record. Graph node editing or repeated summaries cannot satisfy progress.
'''
