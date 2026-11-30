"""Project navigation cannot create scientific state or cross a project boundary."""
import asyncio,json
import pytest
from test_p1_service import fixture
from test_innovation_loops import started
from pathoreason.research_map import build_map,project_map
from pathoreason.persistence import encoded,Missing


def test_associations_do_not_complete_stages_and_deleted_sources_are_not_links():
    conversations={'conv_a':{'id':'conv_a','project_id':'prj_a','title':'Archived source','status':'archived'},
                   'conv_foreign':{'id':'conv_foreign','project_id':'prj_b','title':'Other project'}}
    snapshot={'families':[{'stage_id':'innovation','basis':'材料字段关联','versions':[
        {'turn':{'id':'turn_a','conversation_id':'conv_a'},'artifacts':[{'id':'art_a','title':'Candidate'}]},
        {'turn':{'id':'turn_missing','conversation_id':'conv_deleted'},'artifacts':[{'id':'art_old','title':'Earlier candidate'}]},
        {'turn':{'id':'turn_foreign','conversation_id':'conv_foreign'},'artifacts':[]}]}]}
    result=build_map('prj_a',snapshot,conversations,None,[])
    stage=next(x for x in result.stages if x.id=='innovation')
    assert stage.state=='unknown' and not stage.current
    assert [c.id for c in stage.conversations]==['conv_a'] and stage.conversations[0].archived
    assert [m.id for m in stage.materials]==['art_a','art_old']
    assert all(x.state=='unknown' for x in result.stages)


def test_reopened_stage_overrides_former_handoff_without_claiming_future_completion():
    workflow={'project_id':'prj_a','stage_id':'baseline','status':'active','conversation_id':'conv_a','history':[
        {'kind':'stage_switched','stage_id':'baseline','conversation_id':'conv_a','handoff':{'agent_report':{'summary':'Earlier delivery'}}},
        {'kind':'revision_requested','stage_id':'baseline','conversation_id':'conv_a'}]}
    result=build_map('prj_a',{}, {'conv_a':{'project_id':'prj_a','title':'Source'}},workflow,[])
    baseline=result.stages[1]
    assert baseline.state=='active' and baseline.current and baseline.summary==''
    assert result.stages[0].state=='unknown' and result.stages[2].state=='unknown'
    assert result.execution_authority is False


def test_project_map_is_read_only_and_exact_loop_reads_do_not_silently_select_latest(fixture):
    async def case():
        s,_,_,cid,loop,_,_=await started(fixture,seconds=60.)
        with s.store.connect(True) as db:
            old=json.loads(db.execute('SELECT document FROM innovation_loops WHERE id=?',(loop.id,)).fetchone()[0])
            other={**old,'id':'loop_other','state':'time_exhausted'}
            db.execute('INSERT INTO innovation_loops VALUES(?,?,?,?)',(other['id'],other['project_id'],cid,encoded(other)))
        tables=('innovation_loops','research_workflows','research_goals','turns','training_experiments','training_attempts')
        with s.store.connect() as db:before={t:[tuple(r) for r in db.execute('SELECT * FROM '+t)] for t in tables}
        index=project_map(s,old['project_id'])
        assert [x.id for x in index.loops]==['loop_other',loop.id]
        assert all(x.created_at is None for x in index.loops)
        assert s.loops.graph.snapshot(cid,viewer=True,loop_id=loop.id).loop_id==loop.id
        assert s.loops.graph.snapshot(cid,viewer=True).loop_id=='loop_other'
        fresh=s.new_conversation(old['project_id'],'Unrelated conversation')['id']
        with pytest.raises(Missing):s.loops.graph.snapshot(fresh,viewer=True,loop_id=loop.id)
        with s.store.connect() as db:
            # Conversation creation above is intentional; all scientific ledgers
            # and turns remain byte-for-byte identical after browsing.
            assert {t:[tuple(r) for r in db.execute('SELECT * FROM '+t)] for t in tables}==before
    asyncio.run(case())


def test_project_navigation_api_requires_project_identity_and_does_not_infer_success(fixture,monkeypatch):
    from fastapi.testclient import TestClient
    import pathoreason.api as api
    s,c,_,_=fixture
    monkeypatch.setattr(api.app.state,'service',s,raising=False)
    client=TestClient(api.app,raise_server_exceptions=True)
    try:
        response=client.get('/api/v2/research-projects/'+c['project_id']+'/research-map')
        assert response.status_code==200 and response.headers['cache-control']=='no-store'
        value=response.json()
        assert len(value['stages'])==5 and value['loops']==[]
        assert value['execution_authority'] is False
        assert all(x['state']=='unknown' for x in value['stages'])
        assert client.get('/api/v2/research-projects/prj_missing/research-map').status_code==404
    finally:client.close()
