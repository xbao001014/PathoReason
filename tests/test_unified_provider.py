import asyncio,json
import pytest
from pathoreason.provider_config import UNIFIED_PROVIDER,UNIFIED_MODELS,state,native_config,key_for,private_directory,validate_endpoint,unified_variants
from pathoreason.reasoning import configured_options as reasoning
from pathoreason.output_settings import configured_options as outputs,validate_output
from pathoreason.provider_settings import ProviderSettingsUpdate
from pathoreason.persistence import Conflict
from test_provider_profiles import managed,update
from test_p1_service import fixture,settled


def switch(manager,model='deepseek-v4.1-flash-1017',**kw):
    return update(manager,provider_id=UNIFIED_PROVIDER,base_url='https://ai-api.gzfxyl.cn/v1',model=model,**kw)


def test_legacy_catalog_expands_without_rewriting_active_profile_revision_or_keys(managed):
    s,_,manager,restarts=managed;path=private_directory(s.config)/'profiles.json'
    old=json.loads(path.read_text());old['profiles'].pop(UNIFIED_PROVIDER);path.write_text(json.dumps(old,indent=3));before=path.read_bytes()
    v=manager.view();p=next(p for p in v.profiles if p.id==UNIFIED_PROVIDER)
    assert not p.credential_present and p.base_url=='https://ai-api.gzfxyl.cn/v1' and p.models==list(UNIFIED_MODELS)
    assert v.active=='deepseek-direct' and v.revision==old['revision']
    assert path.read_bytes()==before and not restarts and key_for(s.config,'deepseek-direct')=='official-fixture-key'
    assert list(native_config(s.config)['provider'])==['deepseek-direct']


def test_unified_key_is_write_only_separate_and_retained_between_models(managed):
    s,_,manager,restarts=managed
    switch(manager,api_key='unified-private-fixture')
    result=switch(manager,'glm-5.3-flashx',api_key=None)
    assert result.active==UNIFIED_PROVIDER and s.config['provider']['model']=='glm-5.3-flashx'
    assert key_for(s.config,UNIFIED_PROVIDER)=='unified-private-fixture'
    assert key_for(s.config,'deepseek-direct')=='official-fixture-key' and not key_for(s.config,'dashscope-deepseek')
    assert 'unified-private-fixture' not in result.model_dump_json()+json.dumps(native_config(s.config))+(private_directory(s.config)/'audit.jsonl').read_text()
    assert (private_directory(s.config)/(UNIFIED_PROVIDER+'.env')).stat().st_mode & 0o077==0
    assert restarts==[UNIFIED_PROVIDER,UNIFIED_PROVIDER]


@pytest.mark.parametrize('endpoint',['http://ai-api.gzfxyl.cn/v1','https://ai-api.gzfxyl.cn.attacker.invalid/v1','https://ai-api.gzfxyl.cn/v1?secret=x','https://user@ai-api.gzfxyl.cn/v1','https://ai-api.gzfxyl.cn/v1/chat/completions','https://127.0.0.1/v1'])
def test_endpoint_is_exact_authorized_platform(endpoint):
    with pytest.raises(ValueError,match='provider_endpoint_invalid'):validate_endpoint(UNIFIED_PROVIDER,endpoint)


def test_model_capabilities_output_aliases_and_reasoning_are_per_model(managed):
    s,_,manager,_=managed;switch(manager)
    cfg=native_config(s.config);p=cfg['provider'][UNIFIED_PROVIDER]
    assert cfg['enabled_providers']==[UNIFIED_PROVIDER]
    assert p['options']=={'baseURL':'https://ai-api.gzfxyl.cn/v1','apiKey':'{env:PATHOREASON_PROVIDER_API_KEY}'}
    assert {o['model']:o['efforts'] for o in reasoning(cfg)}=={m:spec['efforts'] for m,spec in UNIFIED_MODELS.items()}
    for option in outputs(s.config):
        assert option.default==65536 and option.choices==[8192,32768,65536]
        for limit in option.choices:
            name=validate_output(option.model,limit,s.config);item=p['models'][name]
            assert item.get('id',name)==option.model and item['limit']['output']==limit
            assert item['variants']==unified_variants(option.model)
    assert set(m['model'] for m in s.models())==set(UNIFIED_MODELS)
    assert 'none' not in p['models']['glm-5.3-flashx']['variants']


def test_failed_switch_restores_legacy_profile_bytes_and_key(managed,monkeypatch):
    s,_,manager,_=managed;path=private_directory(s.config)/'profiles.json';v=json.loads(path.read_text());v['profiles'].pop(UNIFIED_PROVIDER);path.write_text(json.dumps(v,indent=3));before=path.read_bytes();calls=[]
    async def restart():
        calls.append(state(s.config)['active'])
        if len(calls)==1:raise RuntimeError('fixture')
    monkeypatch.setattr(manager,'restart',restart)
    with pytest.raises(RuntimeError,match='provider_switch_failed'):switch(manager,api_key='private-key')
    assert path.read_bytes()==before and not key_for(s.config,UNIFIED_PROVIDER)
    assert calls==[UNIFIED_PROVIDER,'deepseek-direct']


@pytest.mark.parametrize('status',['waiting_input','budget_exhausted'])
def test_idle_waiting_goal_can_switch_without_resuming_or_rewriting_goal(managed,status):
    s,c,manager,_=managed;doc=json.dumps({'state':status,'request_template':{'model':'deepseek-v4-pro'},'used_turns':22})
    with s.store.connect(True) as db:db.execute('INSERT INTO research_goals VALUES(?,?,?,?)',('goal_probe',c['id'],c['project_id'],doc))
    switch(manager)
    with s.store.connect() as db:assert db.execute('select document from research_goals where id=?',('goal_probe',)).fetchone()[0]==doc
    assert not s.store.active()


def test_glm_cannot_dispatch_with_disabled_thinking(managed):
    s,c,manager,_=managed;switch(manager,'glm-5.3-flashx')
    request={'request_key':'unsupported_thinking','text':'fixture','model':'glm-5.3-flashx','reasoning_effort':'none','artifact_ids':[]}
    async def health():return {'healthy':True,'credential_loaded':True,'provider_revision':s.config['provider_revision']}
    s.runtime.health=health
    async def run():
        with pytest.raises(ValueError,match='reasoning_effort_not_supported'):await s.submit(c['id'],request)
        assert not s.store.turns(c['id']) and not s.runtime.calls
    asyncio.run(run())


@pytest.mark.parametrize('model',list(UNIFIED_MODELS))
def test_platform_turn_uses_selected_model_default_effort_and_output(managed,model):
    s,c,manager,_=managed;switch(manager,model)
    async def health():return {'healthy':True,'credential_loaded':True,'provider_revision':s.config['provider_revision']}
    s.runtime.health=health;original=s.runtime.prompt;limits=[]
    async def prompt(*args,output_limit_tokens=None,**kwargs):
        limits.append(output_limit_tokens);await original(*args,**kwargs)
    s.runtime.prompt=prompt
    async def run():
        t=await s.submit(c['id'],{'request_key':'unified_turn','text':'解释已有证据','model':model,'output_limit_tokens':32768,'artifact_ids':['art_test']})
        await settled(s,t['turn']['id']);row=s.store.turn(t['turn']['id']);assert row['status']=='completed'
        doc=json.loads(row['document']);assert doc['model']['provider']==UNIFIED_PROVIDER and doc['model']['model']==model
        with s.store.connect() as db:cfg=json.loads(db.execute('select document from runtime_configs where digest=?',(doc['config_digest'],)).fetchone()[0])
        assert cfg['reasoning_effort']=='high' and cfg['output_limit_tokens']==32768
        assert limits==[32768] and s.runtime.last_effort=='high'
        await s.close()
    asyncio.run(run())


def test_frontend_provider_api_accepts_new_profile_without_echoing_key(managed,monkeypatch):
    from fastapi.testclient import TestClient
    from pathoreason.api import app
    s,_,manager,_=managed;monkeypatch.setattr(app.state,'service',s,raising=False);monkeypatch.setattr('pathoreason.api.ProviderSettings',lambda service:manager)
    client=TestClient(app)
    response=client.put('/api/v1/settings/providers',json={'expected_revision':1,'provider_id':UNIFIED_PROVIDER,'base_url':'https://ai-api.gzfxyl.cn/v1','model':'glm-5.3-flashx','api_key':'PRIVATE_UNIFIED_KEY'})
    assert response.status_code==200 and response.json()['active']==UNIFIED_PROVIDER
    assert 'PRIVATE_UNIFIED_KEY' not in response.text+client.get('/api/v1/settings/providers').text
