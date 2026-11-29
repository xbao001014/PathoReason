"""Historical projections and public records never rewrite scientific ledgers."""
import asyncio,json
from pathlib import Path
import pytest
from pydantic import ValidationError
from test_p1_service import fixture
from test_innovation_loops import started,review_round,experiment,tool
from test_goals import checkpoint,finish,accepted
from pathoreason.research_graph import ResearchGraph
from pathoreason.research_graph_contracts import GraphMutation,NodeWrite,GraphRef
from pathoreason.persistence import Conflict,Missing


def ref(node):return {'kind':'node','id':node.id,'revision':node.revision}


def hypothesis(base,**edits):
    return dict(title='Synthetic hypothesis',public_summary='Public rationale, no private reasoning',source_refs=[ref(base)],parent=ref(base),
        content=dict(kind='hypothesis',observation='Observed concentration',explanation='Sparse morphology may matter',
                     competing_explanations=['Optimization noise'],discriminating_question='Does the matched control differ?'),**edits)


def save(s,cid,tid,**node):
    snap=s.loops.graph.snapshot(cid)
    return s.loops.graph.mutate(tid,'save_'+str(snap.graph_revision),GraphMutation(expected_graph_revision=snap.graph_revision,node=node))


def test_historical_projection_stable_negative_results_and_ledgers_unchanged(fixture):
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture,seconds=120.)
        raw,_,_=review_round(s,tid,v,cid,'negative',.60)
        tables=('innovation_loops','innovation_loop_rounds','training_experiments','training_attempts','goal_turns')
        with s.store.connect() as db:before={t:[tuple(x) for x in db.execute('SELECT * FROM '+t)] for t in tables}
        graph=s.loops.graph.snapshot(cid);again=s.loops.graph.snapshot(cid)
        assert graph==again
        assert len(graph.nodes)==5 and len(graph.edges)==3
        exp=next(n for n in graph.nodes if n.type=='experiment')
        review=next(n for n in graph.nodes if n.type=='review')
        assert exp.execution_state=='completed' and exp.facts['delta']==pytest.approx(-.05)
        assert review.assessment=='not_assessed'
        assert next(n for n in graph.nodes if n.type=='hypothesis').parent_known is False
        restored=ResearchGraph(s,s.loops)
        assert restored.snapshot(cid)==graph
        assert not restored.changes(cid,graph.graph_revision).changes
        assert restored.changes(cid,graph.graph_revision+1).reset_required
        changes=restored.changes(cid,0,2)
        assert changes.has_more and len(changes.changes)==2
        with s.store.connect() as db:assert before=={t:[tuple(x) for x in db.execute('SELECT * FROM '+t)] for t in tables}
        await s.close()
    asyncio.run(case())


def test_versioned_public_nodes_idempotency_stale_revision_cycles_and_host_ownership(fixture):
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture,seconds=120.)
        graph=s.loops.graph;initial=graph.snapshot(cid);base=initial.nodes[0]
        body=GraphMutation(expected_graph_revision=initial.graph_revision,node=hypothesis(base))
        first=graph.mutate(tid,'same-request',body)
        assert graph.mutate(tid,'same-request',body)==first
        with pytest.raises(Conflict,match='revision_conflict'):graph.mutate(tid,'stale',body)
        node=first['node']
        update=hypothesis(base);update.update(id=node['id'],expected_revision=1,title='Revised question')
        result=save(s,cid,tid,**update)
        assert result['node']['revision']==2 and len(graph.detail(cid,node['id'])['versions'])==2
        assert graph.detail(cid,node['id'],before=2)['versions'][0]['revision']==1
        with pytest.raises(Conflict,match='node_revision'):save(s,cid,tid,**update)
        update.update(expected_revision=2,parent={'kind':'node','id':node['id'],'revision':2})
        with pytest.raises(Conflict,match='cycle'):save(s,cid,tid,**update)
        update.update(id=base.id,expected_revision=base.revision,parent=None)
        with pytest.raises(Conflict,match='node_revision'):save(s,cid,tid,**update)
        with pytest.raises(ValidationError):NodeWrite(**{**hypothesis(base),'execution_state':'completed'})
        assert s.loops.view(cid).revision==loop.revision
        await s.close()
    asyncio.run(case())


def test_changed_metric_and_cross_loop_evidence_are_visible_or_rejected(fixture):
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture,seconds=120.)
        raw,_,_=review_round(s,tid,v,cid,'bound',.66)
        graph=s.loops.graph.snapshot(cid);base=graph.nodes[0]
        foreign=experiment(s,v.project_id,cid,'unbound',score=.99)
        node=hypothesis(base);node['source_refs']=[{'kind':'experiment','id':foreign['id']}]
        with pytest.raises(Conflict,match='outside_loop'):save(s,cid,tid,**node)
        (s.data/'synthetic-receipts/bound/metrics.json').write_text('{"best_val_macro_auc":0.99}')
        changed=s.loops.graph.snapshot(cid)
        assert next(n for n in changed.nodes if n.type=='experiment').evidence_state=='changed'
        assert next(n for n in changed.nodes if n.type=='review').evidence_state=='changed'
        assert s.training.account.view(raw['id'])['status']=='completed'
        await s.close()
    asyncio.run(case())


def test_graph_rewording_or_new_nodes_do_not_bypass_no_progress_detection(fixture):
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture,seconds=120.)
        for i in range(2):
            base=s.loops.graph.snapshot(cid).nodes[0]
            save(s,cid,tid,**hypothesis(base))
            checkpoint(s,cid,tid);await finish(s,r,tid)
            if i==0:
                await s.goals.tick();tid=s.store.turns(cid)[-1]['id'];await accepted(s,tid)
        assert s.goals.view(cid).reason=='goal_no_progress'
        await s.close()
    asyncio.run(case())


def test_measurement_failure_requires_uncertainty_and_retains_limits():
    with pytest.raises(ValidationError,match='requires_uncertainty'):
        NodeWrite(title='Invalid mechanism rejection',public_summary='Synthetic',source_refs=[{'kind':'round','id':'round_fixture'}],
            assessment='not_supported',limitations=['Broken reader'],content={'kind':'review','observations':['Gate collapse'],
                'evidence_validity':'measurement_failure','hypothesis_change':'Cannot judge mechanism','next_questions':['Repair measurement']})


def test_graph_summary_files_cannot_mint_progress(fixture):
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture,seconds=120.,research_strategy='graph')
        for i in range(2):
            base=s.loops.graph.snapshot(cid).nodes[0];save(s,cid,tid,**hypothesis(base))
            path=Path(v.workspace)/'outputs'/f'graph-summary-{i}.md';path.write_text('Reworded public graph summary '+str(i))
            checkpoint(s,cid,tid,evidence={'files':[f'outputs/graph-summary-{i}.md']});await finish(s,r,tid)
            if i==0:
                await s.goals.tick();tid=s.store.turns(cid)[-1]['id'];await accepted(s,tid)
        assert s.goals.view(cid).reason=='goal_no_progress'
        await s.close()
    asyncio.run(case())


def test_graph_http_reads_are_isolated_and_tool_writes_require_bridge_auth(fixture,monkeypatch):
    from fastapi.testclient import TestClient
    import pathoreason.api as api
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture,seconds=120.)
        monkeypatch.setattr(api.app.state,'service',s,raising=False)
        client=TestClient(api.app)  # No lifespan or deployment configuration is involved.
        async def request(method,path,**kwargs):return await asyncio.to_thread(getattr(client,method),path,**kwargs)
        path='/api/v2/conversations/'+cid+'/innovation-loop/graph'
        response=await request('get',path);assert response.status_code==200
        snapshot=response.json();assert snapshot['loop_id']==loop.id
        assert (await request('get',path+'/changes?after='+str(snapshot['graph_revision']))).json()['changes']==[]
        assert (await request('get',path+'/nodes/'+snapshot['nodes'][0]['id'])).status_code==200
        assert (await request('get',path+'/changes?after=-1')).status_code==422
        body=dict(turn_id=tid,grant=s.guidance.grant(tid),operation='graph_inspect')
        assert (await request('post','/internal/innovation-loop',json=body)).status_code==403
        assert len(r.calls)==1 and s.loops.view(cid).revision==loop.revision
        client.close();await s.close()
    asyncio.run(case())


def test_real_source_check_is_progress_but_rechecking_unchanged_code_is_not(fixture):
    import hashlib
    from pathoreason.task_workspaces import TaskWorkspaces
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture,seconds=120.,research_strategy='graph')
        directory=s.data/'graph-test-templates'/'example'/'1';directory.mkdir(parents=True)
        files={'runner.py':'print("synthetic checked source")\n','requirements.lock':'# stdlib-only\n'}
        manifest={'template_id':'example','version':'1','entrypoints':['runner.py'],'files':[]}
        for name,value in files.items():
            (directory/name).write_text(value);manifest['files'].append({'source':name,'destination':name,'sha256':hashlib.sha256(value.encode()).hexdigest()})
        (directory/'manifest.json').write_text(json.dumps(manifest))
        s.task_code.workspaces=TaskWorkspaces(s.store,s.data,s.data/'graph-test-templates')
        ws=s.task_code.workspaces
        task=ws.act(v.project_id,{'operation':'create','idempotency_key':'source-task','template':'example/1','objective':'Synthetic preparation'},
                    {'kind':'agent','turn_id':tid})
        for i in range(3):
            ws.act(v.project_id,{'operation':'check','idempotency_key':'source-check-'+str(i),'task_id':task['id'],'expected_revision':task['revision']},
                   {'kind':'agent','turn_id':tid})
            checkpoint(s,cid,tid);await finish(s,r,tid)
            if i==0:
                assert s.goals.view(cid).state=='active'
                assert any(e['kind']=='task_source_check' for e in s.goals.view(cid).evidence)
            if i<2:
                await s.goals.tick();tid=s.store.turns(cid)[-1]['id'];await accepted(s,tid)
        assert s.goals.view(cid).reason=='goal_no_progress'
        await s.close()
    asyncio.run(case())


def test_host_telemetry_can_rebase_independent_note_without_losing_author_conflicts(fixture):
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture,seconds=120.)
        raw=experiment(s,v.project_id,cid,'telemetry',status='draft')
        s.loops.call(tool(s,tid,'propose',raw,hypothesis='Synthetic receipt',rationale='Observe running work'))
        with s.training.account.db() as db:
            raw.update(status='running',run_id='train_telemetry');s.training.account.save(db,raw)
            attempt=dict(id='attempt_telemetry',unit_id='unit_telemetry',run_id=raw['run_id'],experiment_id=raw['id'],
                status='running',charged_seconds=None,observed_seconds=1.,scope_digest=raw['scope_digest'],plan_digest=raw['plan_digest'])
            db.execute('INSERT INTO training_attempts VALUES(?,?,?,?)',(attempt['id'],raw['id'],attempt['unit_id'],json.dumps(attempt)))
        initial=s.loops.graph.snapshot(cid)
        with s.training.account.db() as db:
            attempt['observed_seconds']=20.
            db.execute('UPDATE training_attempts SET document=? WHERE id=?',(json.dumps(attempt),attempt['id']))
        body=GraphMutation(expected_graph_revision=initial.graph_revision,node=hypothesis(initial.nodes[0]))
        saved=s.loops.graph.mutate(tid,'independent-note',body)
        assert saved['node']['type']=='hypothesis'
        assert next(n for n in s.loops.graph.snapshot(cid).nodes if n.type=='experiment').facts['actual_seconds']==20.
        with pytest.raises(Conflict,match='revision_conflict'):s.loops.graph.mutate(tid,'concurrent-author',body)
        await s.close()
    asyncio.run(case())


def test_semantic_edges_preserve_versions_and_do_not_change_execution_or_ancestry(fixture):
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture,seconds=120.)
        graph=s.loops.graph;initial=graph.snapshot(cid);base=initial.nodes[0]
        a=save(s,cid,tid,**hypothesis(base))['node']
        other=hypothesis(base);other['content']['explanation']='Alternative mechanism'
        b=save(s,cid,tid,**other)['node']
        snap=graph.snapshot(cid)
        body=GraphMutation(expected_graph_revision=snap.graph_revision,edge={
            'source':{'kind':'node','id':b['id'],'revision':b['revision']},'target':{'kind':'node','id':a['id'],'revision':a['revision']},
            'relation':'questions','public_summary':'Competing public explanation','source_refs':[ref(base)]})
        saved=graph.mutate(tid,'semantic-edge',body)
        assert graph.mutate(tid,'semantic-edge',body)==saved
        edge=saved['edge'];assert edge['created_by']['turn_id']==tid and edge['created_at']
        current=graph.snapshot(cid);assert len([e for e in current.edges if e.relation=='questions'])==1
        assert all(n.parent_id==base.id and n.execution_state=='draft' for n in current.nodes if n.origin=='agent')
        assert s.loops.view(cid).revision==loop.revision
        await s.close()
    asyncio.run(case())
