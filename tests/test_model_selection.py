import asyncio,json
import pytest
from pathoreason.model_selection import ModelSelection,ModelSelectionUpdate
from pathoreason.provider_config import private_directory,state
from pathoreason.provider_settings import ProviderSettingsUpdate
from pathoreason.persistence import Conflict
from pathoreason.goals import GoalControl
from test_provider_profiles import managed,update
from test_unified_provider import switch
from test_p1_service import fixture
from test_goals import start


def change(s,**patch):
    manager=ModelSelection(s);v=manager.view()
    return asyncio.run(manager.update(ModelSelectionUpdate(expected_revision=v.revision,provider_revision=v.provider_revision,provider_id=v.provider_id,model=patch.pop('model',v.model),**patch)))


def test_read_is_nonmutating_and_defaults_maximum(managed):
    s,_,manager,_=managed;path=private_directory(s.config)/'profiles.json';before=path.read_bytes()
    v=ModelSelection(s).view();assert (v.model,v.reasoning_effort,v.output_limit_tokens,v.revision)==('deepseek-v4-pro','high',65536,0)
    assert before==path.read_bytes() and 'fixture-key' not in v.model_dump_json()


@pytest.mark.parametrize('alternative',['glm-5.3-flashx','qwen3.8-flash'])
def test_both_pages_share_selection_with_per_model_preferences_no_reload(managed,alternative):
    s,_,manager,restarts=managed;switch(manager);restarts.clear();revision=state(s.config)['revision']
    change(s,reasoning_effort='none',output_limit_tokens=65536)
    glm=change(s,model=alternative);assert (glm.reasoning_effort,glm.output_limit_tokens)==('high',65536)
    assert manager.view().profiles[-1].model==glm.model==s.config['provider']['model']
    change(s,reasoning_effort='low',output_limit_tokens=8192)
    ds=change(s,model='deepseek-v4.1-flash-1017');assert (ds.reasoning_effort,ds.output_limit_tokens)==('none',65536)
    glm=change(s,model=alternative);assert (glm.reasoning_effort,glm.output_limit_tokens)==('low',8192)
    assert not restarts and state(s.config)['revision']==revision
    assert (private_directory(s.config)/'profiles.json').stat().st_mode&0o077==0


def test_stale_tab_cannot_overwrite_selection_or_connection(managed):
    s,_,manager,_=managed;v=ModelSelection(s).view()
    change(s,model='deepseek-flash');before=(private_directory(s.config)/'profiles.json').read_bytes()
    with pytest.raises(Conflict,match='provider_settings_stale'):
        asyncio.run(ModelSelection(s).update(ModelSelectionUpdate(expected_revision=v.revision,provider_revision=v.provider_revision,provider_id=v.provider_id,model=v.model)))
    with pytest.raises(Conflict,match='provider_settings_stale'):update(manager,expected_selection_revision=0)
    with pytest.raises(Conflict,match='provider_settings_stale'):update(manager,expected_selection_revision=None)
    assert before==(private_directory(s.config)/'profiles.json').read_bytes()


@pytest.mark.parametrize('patch,code', [({'model':'unknown'},'model_not_configured'),({'reasoning_effort':'none'},'reasoning_effort_not_supported'),({'output_limit_tokens':1234},'output_limit_not_supported')])
def test_glm_invalid_values_do_not_mutate(managed,patch,code):
    s,_,manager,_=managed;switch(manager,'glm-5.3-flashx');before=(private_directory(s.config)/'profiles.json').read_bytes()
    with pytest.raises(ValueError,match=code):change(s,**patch)
    assert before==(private_directory(s.config)/'profiles.json').read_bytes()


def test_provider_save_preserves_preferences_and_rollback_exact_bytes(managed,monkeypatch):
    s,_,manager,_=managed;switch(manager);change(s,reasoning_effort='none',output_limit_tokens=65536)
    update(manager,provider_id='deepseek-direct',base_url='https://api.deepseek.com/v1',api_key=None)
    switch(manager,api_key=None);assert ModelSelection(s).view().output_limit_tokens==65536
    before=(private_directory(s.config)/'profiles.json').read_bytes();calls=[]
    async def restart():
        calls.append(1)
        if len(calls)==1:raise RuntimeError('fixture')
    monkeypatch.setattr(manager,'restart',restart)
    with pytest.raises(RuntimeError,match='provider_switch_failed'):switch(manager,'glm-5.3-flashx')
    assert before==(private_directory(s.config)/'profiles.json').read_bytes()


def test_resume_binds_current_model_without_rewriting_failed_turn_or_budget(fixture):
    async def case():
        s,r,v,cid,tid,body=await start(fixture)
        s.state(tid,'failed','runtime_output_limit');s.goals.process(tid)
        before=s.store.turn(tid)['document'];goal=s.goals.view(cid);budget=s.formal.view(v.project_id).used_turns
        await s.goals.control(cid,GoalControl(expected_revision=goal.revision,action='resume',model='deepseek-flash',reasoning_effort='low',output_limit_tokens=32768))
        with s.store.connect() as db:g=json.loads(db.execute('SELECT document FROM research_goals WHERE id=?',(goal.id,)).fetchone()[0])
        assert g['request_template']['model']=='deepseek-flash' and g['request_template']['reasoning_effort']=='low'
        assert s.store.turn(tid)['document']==before and s.formal.view(v.project_id).used_turns==budget
        assert g['max_turns']==goal.max_turns
        await s.close()
    asyncio.run(case())


def test_legacy_resume_including_budget_action_uses_current_glm_selection(fixture):
    from pathoreason.provider_config import initialize,effective_settings
    from pathoreason.provider_settings import ProviderSettings
    async def case():
        s,r,v,cid,tid,body=await start(fixture)
        s.state(tid,'failed','runtime_output_limit');s.goals.process(tid)
        initialize(s.config,'fixture-key');s.config=effective_settings({**s.config,'provider_profiles_enabled':True})
        manager=ProviderSettings(s)
        async def idle():pass
        manager.idle=idle;manager.restart=idle
        await manager.update(ProviderSettingsUpdate(expected_revision=1,provider_id='gzfxyl-unified',base_url='https://ai-api.gzfxyl.cn/v1',model='glm-5.3-flashx',api_key='fixture-key'))
        goal=s.goals.view(cid);before=s.store.turn(tid)['document'];used=s.formal.view(v.project_id).used_turns
        with pytest.raises(ValueError,match='reasoning_effort_not_supported'):
            await s.goals.control(cid,GoalControl(expected_revision=goal.revision,action='resume',reasoning_effort='none'))
        assert s.goals.view(cid).revision==goal.revision
        await s.goals.control(cid,GoalControl(expected_revision=goal.revision,action='resume'))
        with s.store.connect() as db:g=json.loads(db.execute('select document from research_goals where id=?',(goal.id,)).fetchone()[0])
        assert g['request_template']['model']=='glm-5.3-flashx' and g['request_template']['reasoning_effort']=='high' and g['request_template']['output_limit_tokens']==65536
        assert s.store.turn(tid)['document']==before and s.formal.view(v.project_id).used_turns==used
        await s.close()
    asyncio.run(case())


def test_selection_http_api_and_stale_revision(managed,monkeypatch):
    from fastapi.testclient import TestClient
    from pathoreason.api import app
    s,_,_,_=managed;monkeypatch.setattr(app.state,'service',s,raising=False);client=TestClient(app)
    v=client.get('/api/v1/settings/model').json()
    body=dict(expected_revision=v['revision'],provider_revision=v['provider_revision'],provider_id=v['provider_id'],model='deepseek-flash',reasoning_effort='low',output_limit_tokens=65536)
    response=client.put('/api/v1/settings/model',json=body);assert response.status_code==200
    assert response.json()['model']=='deepseek-flash' and response.json()['output_limit_tokens']==65536
    assert client.get('/api/v1/settings/providers').json()['profiles'][0]['model']=='deepseek-flash'
    assert client.put('/api/v1/settings/model',json=body).status_code==409
