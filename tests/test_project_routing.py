"""Synthetic routing tests: never contact a model or grant research approval."""
import asyncio,json,time
import pytest
from test_p1_service import fixture,settled
from test_p5_entry import study,formal_runtime
from test_goals import accepted
from pathoreason.project_routing import ProjectRouting
from pathoreason.provider_config import initialize,effective_settings,private_directory,atomic_private,native_config,profile_key_env,PROVIDERS
from pathoreason.model_selection import ModelSelectionUpdate
from pathoreason.routing_contracts import PoolUpdate
from pathoreason.persistence import Conflict
from pathoreason.runtime import OpenCode

@pytest.fixture
def routed(fixture):
    s,_,request,r=fixture;formal_runtime(r)
    initialize(s.config,'fixture-official')
    s.config=effective_settings({**s.config,'provider_profiles_enabled':True,'project_routing_enabled':True})
    atomic_private(private_directory(s.config)/'dashscope-deepseek.env',b'DASHSCOPE_API_KEY=fixture-dash\n')
    s.routing=ProjectRouting(s);s.goals.start=lambda:None;r.hold=True;r.permissions=[];r.delivered=[];r.providers=[]
    original=r.prompt
    async def prompt(*args,provider_id=None,output_limit_tokens=None,**kwargs):
        r.providers.append(provider_id);await original(*args,**kwargs)
    r.prompt_formal=r.prompt=prompt
    async def health():return {'healthy':True,'provider_revision':s.config['provider_revision'],'project_routing_enabled':True}
    r.health=health
    async def call(method,path,directory=None,body=None):
        if path=='/permission':return r.permissions
        if path.startswith('/permission/') and method=='POST':
            rid=path.split('/')[2];r.delivered.append((rid,body['reply']));r.permissions=[p for p in r.permissions if p['id']!=rid];return True
        raise AssertionError(path)
    r.call=call
    def create(key):
        v=study(s,key,turns=10);cid=s.store.conversations(v.project_id)[0]['id'];return v.project_id,cid
    return s,r,request,create

def body(s,pid,request,key):
    v=s.routing.view(pid)
    return {**request,'request_key':key,'skill_id':None,'artifact_ids':[],'provider_id':v.provider_id,'selection_revision':v.revision,'model':v.model}

async def choose(s,pid,provider='dashscope-deepseek',model='deepseek-v4-pro',**patch):
    v=s.routing.view(pid)
    return await s.routing.update(pid,ModelSelectionUpdate(expected_revision=v.revision,provider_revision=v.provider_revision,provider_id=provider,model=model,**patch))

def frozen(s,tid):
    turn=json.loads(s.store.turn(tid)['document'])
    with s.store.connect() as db:return json.loads(db.execute('SELECT document FROM runtime_configs WHERE digest=?',(turn['config_digest'],)).fetchone()[0])

def permission(s,r,tid,rid='perm_fixture'):
    turn=s.store.turn(tid);conv=s.store.conversation(turn['conversation_id'])
    p={'id':rid,'sessionID':conv['native_session'],'permission':'bash','patterns':['echo fixture'],'always':[],'metadata':{'command':'echo fixture'}}
    r.permissions.append(p);s.routing.permissions_observed(tid,[p]);return p

def test_read_is_nonmutating_project_cas_and_key_isolation(routed):
    s,r,req,create=routed;a,ca=create('a');b,cb=create('b')
    before=(private_directory(s.config)/'profiles.json').read_bytes()
    first=s.routing.view(a);assert first.provider_id=='deepseek-direct'
    assert not s.routing.view(b).provider_profiles[-1].credential_present
    assert 'fixture-' not in first.model_dump_json()
    with s.store.connect() as db:assert db.execute('SELECT count(*) FROM project_model_selections').fetchone()[0]==0
    async def case():
        await choose(s,a,reasoning_effort='none',output_limit_tokens=65536)
        assert s.routing.view(b).provider_id=='deepseek-direct'
        await choose(s,a,'deepseek-direct');await choose(s,a)
        assert (s.routing.view(a).reasoning_effort,s.routing.view(a).output_limit_tokens)==('none',65536)
        with pytest.raises(Conflict):await s.routing.update(a,ModelSelectionUpdate(expected_revision=0,provider_revision=first.provider_revision,provider_id='deepseek-direct',model=first.model))
        with pytest.raises(ValueError,match='provider_key_missing'):await choose(s,b,'gzfxyl-unified','glm-5.3-flashx')
        await s.close()
    asyncio.run(case());assert before==(private_directory(s.config)/'profiles.json').read_bytes()

def test_multiple_projects_provider_fifo_project_serial_and_frozen_route(routed):
    s,r,req,create=routed;a,ca=create('a');b,cb=create('b');c,cc=create('c')
    async def case():
        await choose(s,b)
        one=await s.submit(ca,body(s,a,req,'a'));ta=one['turn']['id'];await accepted(s,ta)
        two=await s.submit(cb,body(s,b,req,'b'));tb=two['turn']['id'];await accepted(s,tb)
        three=await s.submit(cc,body(s,c,req,'c'));tc=three['turn']['id'];await asyncio.sleep(.04)
        assert r.providers==['deepseek-direct','dashscope-deepseek']
        assert s.store.turn(tc)['dispatch_state']=='pending'
        v=s.routing.dispatch_view(cc);assert v.state=='queued' and v.position==1 and v.blockers[0]['project_id']==a
        other=s.new_conversation(a,'Same project')
        with pytest.raises(Conflict,match='runtime_busy'):await s.submit(other['id'],body(s,a,req,'other'))
        old=frozen(s,ta);await choose(s,a)
        assert frozen(s,ta)==old and old['routing']['provider_id']=='deepseek-direct'
        assert list(old['opencode']['provider'])==['deepseek-direct']
        stale={**body(s,a,req,'stale'),'selection_revision':0}
        with pytest.raises(Conflict,match='project_model_selection_changed'):await s.submit(other['id'],stale)
        s.state(ta,'completed');await accepted(s,tc)
        assert r.providers[-1]=='deepseek-direct'
        await s.close()
    asyncio.run(case())

def test_capacity_cas_reduction_drains_and_waiting_is_not_agent_time(routed):
    s,r,req,create=routed;items=[create(str(i)) for i in range(3)]
    async def case():
        turns=[]
        for i,(pid,cid) in enumerate(items):turns.append((await s.submit(cid,body(s,pid,req,'r'+str(i))))['turn']['id'])
        await accepted(s,turns[0]);await asyncio.sleep(.06)
        t=s.store.timing(turns[1]);assert t.queue_seconds>0 and t.budget_seconds<.04
        p=s.routing.pool('deepseek-direct');s.routing.update_pool(p.provider_id,PoolUpdate(expected_revision=p.revision,max_concurrent_turns=2))
        await accepted(s,turns[1]);assert s.store.turn(turns[2])['dispatch_state']=='pending'
        with pytest.raises(Conflict):s.routing.update_pool(p.provider_id,PoolUpdate(expected_revision=p.revision,max_concurrent_turns=8))
        s.routing.update_pool(p.provider_id,PoolUpdate(expected_revision=1,max_concurrent_turns=1))
        s.state(turns[0],'completed');await asyncio.sleep(.3);assert s.store.turn(turns[2])['dispatch_state']=='pending'
        s.state(turns[1],'completed');await accepted(s,turns[2]);await s.close()
    asyncio.run(case())

def test_permission_wait_frees_capacity_saved_decision_reacquires_after_other_project(routed):
    s,r,req,create=routed;a,ca=create('a');b,cb=create('b')
    async def case():
        ta=(await s.submit(ca,body(s,a,req,'a')))['turn']['id'];await accepted(s,ta)
        permission(s,r,ta)
        assert s.routing.pool('deepseek-direct').in_use==0
        tb=(await s.submit(cb,body(s,b,req,'b')))['turn']['id'];await accepted(s,tb)
        assert await s.formal.reply(ca,'perm_fixture','once')=={'status':'queued'}
        assert s.routing.dispatch_view(ca).state=='queued' and not r.delivered
        assert (await s.formal.pending(ca))[0].decision_state=='waiting_dispatch'
        assert await s.formal.reply(ca,'perm_fixture','once')=={'status':'queued'}
        s.state(tb,'completed');await s.routing.pump()
        assert r.delivered==[('perm_fixture','once')]
        await s.routing.pump();assert len(r.delivered)==1
        assert s.routing.pool('deepseek-direct').in_use==1
        await s.close()
    asyncio.run(case())

def test_permission_unknown_ack_holds_slot_and_never_replays(routed):
    s,r,req,create=routed;a,ca=create('a')
    async def case():
        ta=(await s.submit(ca,body(s,a,req,'a')))['turn']['id'];await accepted(s,ta);permission(s,r,ta)
        old=r.call
        async def fail(method,path,*args,**kw):
            if method=='POST':r.delivered.append(path);raise TimeoutError('lost acknowledgement')
            return await old(method,path,*args,**kw)
        r.call=fail
        with pytest.raises(TimeoutError):await s.formal.reply(ca,'perm_fixture','once')
        await s.routing.pump();assert len(r.delivered)==1 and s.routing.pool('deepseek-direct').in_use==1
        with pytest.raises(Conflict):await s.formal.reply(ca,'perm_fixture','once')
        await s.close()
    asyncio.run(case())

def test_restart_preserves_accepted_receipts_and_queue_cancellation_never_dispatches(routed):
    s,r,req,create=routed;a,ca=create('a');b,cb=create('b')
    async def case():
        ta=(await s.submit(ca,body(s,a,req,'a')))['turn']['id'];await accepted(s,ta)
        tb=(await s.submit(cb,body(s,b,req,'b')))['turn']['id'];await s.interrupt(tb)
        await settled(s,tb);assert s.store.turn(tb)['status']=='interrupted' and len(r.calls)==1 and not r.abort_called
        await s.close();s.stopping=False;s.routing=ProjectRouting(s)
        await s.recover();await asyncio.sleep(.1)
        assert len(r.calls)==1 and s.routing.pool('deepseek-direct').in_use==1
        await s.close()
    asyncio.run(case())

def test_same_raw_model_has_explicit_native_provider_and_separate_key_references(routed):
    s,_,_,_=routed;native=native_config(s.config);runtime=OpenCode(s.data,1,s.config)
    assert set(native['provider'])==set(PROVIDERS)
    for pid in PROVIDERS:assert native['provider'][pid]['options']['apiKey']=='{env:'+profile_key_env(pid)+'}'
    assert 'fixture-' not in json.dumps(native)
    with pytest.raises(ValueError,match='ambiguous_model_provider'):runtime.provider('deepseek-v4-pro')
    for pid in ('deepseek-direct','dashscope-deepseek'):assert runtime.provider('deepseek-v4-pro',pid)==pid
    calls=[]
    async def call(method,path,directory=None,body=None):calls.append(body)
    runtime.call=call
    asyncio.run(runtime.prompt_formal('session','/fixture','msg','deepseek-v4-pro','hello',provider_id='dashscope-deepseek'))
    assert calls==[{'messageID':'msg','model':{'providerID':'dashscope-deepseek','modelID':'deepseek-v4-pro'},'agent':'pathoreason-formal','parts':[{'type':'text','text':'hello'}]}]


def test_routing_http_contracts_and_cross_origin_rejected(routed,monkeypatch):
    from fastapi.testclient import TestClient
    from pathoreason.api import app
    s,_,_,create=routed;a,ca=create('a');monkeypatch.setattr(app.state,'service',s,raising=False);client=TestClient(app)
    v=client.get('/api/v2/research-projects/'+a+'/model-selection').json()
    request=dict(expected_revision=v['revision'],provider_revision=v['provider_revision'],provider_id='dashscope-deepseek',model='deepseek-v4-pro')
    assert client.put('/api/v2/research-projects/'+a+'/model-selection',json=request).status_code==200
    assert client.put('/api/v2/research-projects/'+a+'/model-selection',json=request).status_code==409
    endpoint='/api/v2/settings/provider-pools/deepseek-direct';pool=dict(expected_revision=0,max_concurrent_turns=2)
    assert client.put(endpoint,json=pool,headers={'Origin':'https://untrusted.invalid'}).status_code==403
    assert client.put(endpoint,json=pool).status_code==200
    assert client.get('/api/v2/conversations/'+ca+'/dispatch').json()['state']=='idle'
    assert 'fixture-' not in client.get('/api/v2/research-projects/'+a+'/model-selection').text


def test_context_slot_busy_does_not_spend_compaction_allowance_and_is_project_scoped(routed):
    s,r,req,create=routed;a,ca=create('a');b,cb=create('b')
    async def case():
        ta=(await s.submit(ca,body(s,a,req,'a')))['turn']['id'];await accepted(s,ta)
        # A prior conversation with a native context, no active turn in project B.
        conv=s.store.conversation(cb)
        with s.store.connect(True) as db:db.execute('UPDATE conversations SET native_session=? WHERE id=?',('context_fixture',cb))
        before=s.context.view(cb).compaction_remaining
        with pytest.raises(Conflict,match='provider_pool_busy'):await s.context.compact(cb,'compact_busy','deepseek-v4-pro')
        assert s.context.view(cb).compaction_remaining==before
        await choose(s,b)
        started=asyncio.Event();finish=asyncio.Event()
        async def compact(*args,provider_id=None):
            assert provider_id=='dashscope-deepseek';started.set();await finish.wait();return {'observed':True}
        r.compact=compact
        task=asyncio.create_task(s.context.compact(cb,'compact_ok','deepseek-v4-pro'));await asyncio.wait_for(started.wait(),2)
        assert s.routing.pool('dashscope-deepseek').in_use==1
        c,cc=create('c');await choose(s,c)
        tc=(await s.submit(cc,body(s,c,req,'c')))['turn']['id']
        assert s.store.turn(tc)['dispatch_state']=='pending'
        with pytest.raises(Conflict):await s.context.ensure_other_operations_idle(b)
        finish.set();assert (await task)['status']=='completed';await accepted(s,tc)
        await s.close()
    asyncio.run(case())


def test_queue_and_tool_intervals_union_without_rebilling_legacy():
    from pathoreason.timing import seconds,observe
    from test_timing import row,messages,tool
    doc={'spans':{'tool':[1020,1060]},'host_waits':{'q':[1000,1040]}}
    v=seconds(row(),doc);assert (v.budget_seconds,v.tool_seconds,v.queue_seconds)==(40,40,20)
    doc=observe(doc,messages([tool('tool',1020,1060,'completed')]),'user',1000,1100)
    assert doc['host_waits']=={'q':[1000,1040]}
    assert seconds(row(),doc).budget_seconds==40
    assert seconds(row(),None).budget_seconds==100


def test_goal_continues_on_project_selection_while_other_project_runs(routed):
    from test_goals import checkpoint,finish
    s,r,req,create=routed;a,ca=create('a');b,cb=create('b')
    async def case():
        initial=await s.submit(ca,{**body(s,a,req,'goal_start'),'goal_mode':'continuous'})
        ta=initial['turn']['id'];await accepted(s,ta)
        path=s.data/'projects'/a/'outputs'/'evidence.txt';path.write_text('Synthetic fixture evidence')
        checkpoint(s,ca,ta,evidence={'files':['outputs/evidence.txt']})
        await finish(s,r,ta);old=frozen(s,ta)
        tb=(await s.submit(cb,body(s,b,req,'other')))['turn']['id'];await accepted(s,tb)
        await choose(s,a)
        await s.goals.tick()
        turns=s.store.turns(ca);assert len(turns)==2
        await accepted(s,turns[-1]['id'])
        assert frozen(s,turns[-1]['id'])['routing']['provider_id']=='dashscope-deepseek'
        assert frozen(s,ta)==old
        assert s.store.turn(tb)['status']=='running'
        await s.close()
    asyncio.run(case())


def test_connection_loss_keeps_provider_capacity_and_reconciliation_label(routed):
    s,r,req,create=routed;a,ca=create('a')
    async def case():
        ta=(await s.submit(ca,body(s,a,req,'a')))['turn']['id'];await accepted(s,ta)
        s.state(ta,'recovery_required','runtime_connection_lost')
        assert s.routing.dispatch_view(ca).state=='recovery_required'
        assert s.routing.pool('deepseek-direct').in_use==1
        await s.close()
    asyncio.run(case())


def test_legacy_loop_payload_keeps_its_original_idempotency_digest():
    from pathoreason.innovation_loop_store import request_payload
    from pathoreason.innovation_loop_contracts import LoopControl
    body=LoopControl(request_key='legacy_resume',expected_revision=1,action='resume')
    raw=request_payload(body)
    assert 'provider_id' not in raw and 'selection_revision' not in raw
    body=body.model_copy(update={'provider_id':'dashscope-deepseek','selection_revision':0})
    assert request_payload(body)['selection_revision']==0


def test_maximum_default_and_explicit_output_choice_survive_switching(routed):
    s,r,request,create=routed;pid,cid=create('output-default')
    first=s.routing.view(pid)
    assert first.output_limit_tokens==max(next(o for o in first.output_options if o.model==first.model).choices)==65536
    async def case():
        await choose(s,pid,'deepseek-direct',output_limit_tokens=32768)
        await choose(s,pid,'deepseek-direct','deepseek-flash')
        assert s.routing.view(pid).output_limit_tokens==65536
        await choose(s,pid,'deepseek-direct')
        assert s.routing.view(pid).output_limit_tokens==32768
        await s.close()
    asyncio.run(case())
