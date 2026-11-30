"""Research provenance survives workflow bookkeeping; real evidence stays fenced."""
import asyncio,json,copy
import pytest
from pathoreason.contracts import canonical_digest
from pathoreason.persistence import Conflict
from pathoreason.training_files import digest,file_digest
from pathoreason.training_service import plan_scope
from test_p1_service import fixture
from test_innovation_loops import started,experiment,tool
from test_research_graph_strategy import select,write,node_ref,complete,review_content
from test_research_graph import hypothesis


def paired(s,pid,cid,fault):
    raw=experiment(s,pid,cid,'paired',status='draft',parameters={'seed':42,'fold':0,'model_name':'variant'})
    control=copy.deepcopy(raw['plan']['units'][0]);control['id']='unit_control';control['parameters']['model_name']='synthetic'
    if fault=='seed':control['parameters']['seed']=43
    if fault=='split_slot':control['parameters']['fold']=1
    if fault=='parent_model':control['parameters']['model_name']='unrelated'
    raw['plan']['units'].append(control);raw.update(plan_digest=digest(raw['plan']),scope_digest=plan_scope(raw['plan']))
    with s.training.account.db() as db:s.training.account.save(db,raw)
    return raw


def complete_control(s,raw,fault):
    complete(s,raw['project_id'],raw)
    output=s.data/'paired-control';output.mkdir();path=output/'metrics.json';path.write_text('{"best_val_macro_auc":0.55}')
    with s.training.account.db() as db:
        a=dict(id='attempt_control',experiment_id=raw['id'],unit_id='unit_control',run_id=raw['run_id'],status='completed',phase='fit',plan_digest=raw['plan_digest'],scope_digest=raw['scope_digest'],charged_seconds=1.,gpu=False,output=str(output),files={'metrics.json':file_digest(path)})
        if fault!='missing_receipt':db.execute('INSERT INTO training_attempts VALUES(?,?,?,?)',(a['id'],raw['id'],a['unit_id'],json.dumps(a)))
    if fault=='changed_metric':path.write_text('{"best_val_macro_auc":0.99}')


@pytest.mark.parametrize('fault,code',[
    ('valid',None),('self','candidate_overlap'),('overlap','candidate_overlap'),
    ('seed','matched_seed_split'),('split_slot','matched_seed_split'),('parent_model','parent_model_mismatch'),
    ('missing_receipt','complete_metric_evidence_required'),('changed_metric','metric_evidence_changed')])
def test_same_experiment_controls_are_distinct_units_with_real_matched_receipts(fixture,fault,code):
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture,seconds=200.,research_strategy='graph');plan,decision=select(s,cid,tid)
        raw=paired(s,v.project_id,cid,fault)
        s.loops.call(tool(s,tid,'propose',raw,hypothesis='Synthetic paired intervention',rationale='Disjoint control units',comparison_unit_ids=['unit_paired'],graph_plan=node_ref(plan),graph_decision=node_ref(decision)))
        complete_control(s,raw,fault);before=copy.deepcopy(raw['plan'])
        ids=['unit_paired'] if fault=='self' else ['unit_control','unit_paired'] if fault=='overlap' else ['unit_control']
        content=review_content(claim_scope='method_effect',attribution='method_effect',matched_controls=[{'experiment':{'kind':'experiment','id':raw['id']},'unit_ids':ids}])
        if code:
            with pytest.raises((Conflict,ValueError),match=code):write(s,cid,tid,content,sources=[{'kind':'experiment','id':raw['id']}],assessment='indeterminate',limitations=['Synthetic contract test'])
        else:
            node=write(s,cid,tid,content,sources=[{'kind':'experiment','id':raw['id']}],assessment='indeterminate',limitations=['Matching receipts do not establish causality'])
            assert node['content']['matched_slots_verified'] and node['evidence_state']=='verified'
            assert s.training.account.view(raw['id'])['plan']==before
        await s.close()
    asyncio.run(case())


async def round_review(fixture,legacy=False,projected=False):
    s,r,v,cid,loop,tid,_=await started(fixture,seconds=200.,research_strategy='graph');plan,decision=select(s,cid,tid)
    raw=experiment(s,v.project_id,cid,'round_source',status='draft')
    proposal=s.loops.call(tool(s,tid,'propose',raw,hypothesis='Synthetic intervention',rationale='Stable provenance',graph_plan=node_ref(plan),graph_decision=node_ref(decision)));complete(s,v.project_id,raw)
    source={'kind':'round','id':proposal['round_id']}
    if legacy:
        with s.store.connect() as db:source['sha256']=canonical_digest(json.loads(db.execute('SELECT document FROM innovation_loop_rounds WHERE id=?',(proposal['round_id'],)).fetchone()[0]))
    evidence={'kind':'experiment','id':raw['id']}
    if projected:
        graph=s.loops.graph.snapshot(cid);evidence=node_ref(next(n.model_dump() for n in graph.nodes if n.type=='experiment' and n.facts.get('experiment_id')==raw['id']))
    node=write(s,cid,tid,review_content(),sources=[evidence,source],assessment='indeterminate',limitations=['Only synthetic receipts'])
    s.loops.call(tool(s,tid,'review',raw,conclusion='Synthetic negative result',next_action='Use actual receipts',graph_review=node_ref(node)))
    return s,r,v,cid,loop,tid,raw,proposal,node


@pytest.mark.parametrize('projected',[False,True])
def test_review_round_bookkeeping_preserves_sources_and_next_hypothesis(fixture,projected):
    async def case():
        s,r,v,cid,loop,tid,raw,proposal,node=await round_review(fixture,projected=projected)
        assert node['source_refs'][0]['kind']=='experiment'
        snapshot=s.loops.graph.snapshot(cid);current=next(n for n in snapshot.nodes if n.id==node['id'])
        assert current.evidence_state=='verified' and current.revision==node['revision']
        h=hypothesis(snapshot.nodes[0])['content']
        follow=write(s,cid,tid,h,sources=[node_ref(node)])
        assert follow['evidence_state']=='verified'
        # Procedural edits do not mutate the registered proposal or metric evidence.
        with s.store.connect(True) as db:
            item=json.loads(db.execute('SELECT document FROM innovation_loop_rounds WHERE id=?',(proposal['round_id'],)).fetchone()[0]);item['next_action']='More bounded analysis';db.execute('UPDATE innovation_loop_rounds SET document=? WHERE id=?',(json.dumps(item),item['id']))
        assert next(n for n in s.loops.graph.snapshot(cid).nodes if n.id==node['id']).evidence_state=='verified'
        await s.close()
    asyncio.run(case())


@pytest.mark.parametrize('ambiguous',[False,True])
def test_explicit_control_sources_do_not_become_extra_candidates(fixture,ambiguous):
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture,seconds=200.,research_strategy='graph');plan,decision=select(s,cid,tid)
        raw=paired(s,v.project_id,cid,'valid')
        s.loops.call(tool(s,tid,'propose',raw,hypothesis='Synthetic paired intervention',rationale='Declared controls',comparison_unit_ids=['unit_paired'],graph_plan=node_ref(plan),graph_decision=node_ref(decision)))
        complete_control(s,raw,'valid');sources=[{'kind':'experiment','id':raw['id']},{'kind':'experiment','id':loop.baseline['experiment_id']}]
        if ambiguous:
            other=experiment(s,v.project_id,cid,'ambiguous',status='draft')
            s.loops.call(tool(s,tid,'propose',other,hypothesis='A second candidate',rationale='Ambiguity must stay rejected',graph_plan=node_ref(plan),graph_decision=node_ref(decision)))
            complete(s,v.project_id,other);sources.append({'kind':'experiment','id':other['id']})
        content=review_content(attribution='method_effect',matched_controls=[{'experiment':{'kind':'experiment','id':loop.baseline['experiment_id']},'unit_ids':['unit_base']}])
        if ambiguous:
            with pytest.raises(Conflict,match='one_candidate_experiment_required'):write(s,cid,tid,content,sources=sources)
        else:
            node=write(s,cid,tid,content,sources=sources)
            assert node['content']['matched_slots_verified']
        await s.close()
    asyncio.run(case())


@pytest.mark.parametrize('fault',['proposal','plan_binding','metric_file','stored_score','stored_comparable','stored_confirmation'])
def test_stable_round_sources_still_reject_real_evidence_changes(fixture,fault):
    async def case():
        s,r,v,cid,loop,tid,raw,proposal,node=await round_review(fixture)
        with s.store.connect(True) as db:
            item=json.loads(db.execute('SELECT document FROM innovation_loop_rounds WHERE id=?',(proposal['round_id'],)).fetchone()[0])
            if fault=='proposal':item['hypothesis']='Changed scientific claim'
            if fault=='plan_binding':item['graph_binding']['plan_revision']+=1
            if fault=='stored_score':item['result']['mean']=.99
            if fault=='stored_comparable':item['result']['comparable']=not item['result']['comparable']
            if fault=='stored_confirmation':item['result']['confirmed']=not item['result']['confirmed']
            db.execute('UPDATE innovation_loop_rounds SET document=? WHERE id=?',(json.dumps(item),item['id']))
        if fault=='metric_file':(s.data/'graph-test-receipts'/raw['id']/'metrics.json').write_text('{"best_val_macro_auc":0.99}')
        assert next(n for n in s.loops.graph.snapshot(cid).nodes if n.id==node['id']).evidence_state=='changed'
        await s.close()
    asyncio.run(case())


def test_legacy_full_round_hash_is_not_silently_rebound_or_promoted(fixture):
    async def case():
        s,r,v,cid,loop,tid,raw,proposal,node=await round_review(fixture,legacy=True)
        assert next(n for n in s.loops.graph.snapshot(cid).nodes if n.id==node['id']).evidence_state=='changed'
        await s.close()
    asyncio.run(case())


def test_projected_source_normalization_still_requires_exact_original_revision(fixture):
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture,seconds=200.,research_strategy='graph');plan,decision=select(s,cid,tid)
        raw=experiment(s,v.project_id,cid,'projected_stale',status='draft')
        s.loops.call(tool(s,tid,'propose',raw,hypothesis='Synthetic transition',rationale='Do not skip original reference checks',graph_plan=node_ref(plan),graph_decision=node_ref(decision)))
        graph=s.loops.graph.snapshot(cid);before=next(n for n in graph.nodes if n.type=='experiment')
        complete(s,v.project_id,raw);s.loops.graph.snapshot(cid)
        with pytest.raises(Conflict,match='reference_revision_conflict'):
            write(s,cid,tid,review_content(),sources=[node_ref(before.model_dump())])
        await s.close()
    asyncio.run(case())
