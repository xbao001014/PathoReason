import asyncio
import json
import httpx
import pytest
from fastapi.testclient import TestClient
from test_p1_service import fixture, settled
from test_p5_entry import study, formal_runtime
from test_goals import start
from pathoreason.runtime import permission_requests, RuntimePermissionsUnavailable


@pytest.mark.parametrize('result', [None, {}, [{'id':'p'}], [{'id':'p','sessionID':'s','permission':'websearch','metadata':None}]])
def test_malformed_permission_list_is_not_an_empty_success(result):
    class Runtime:
        async def call(self,*args):return result
    with pytest.raises(RuntimePermissionsUnavailable):asyncio.run(permission_requests(Runtime(),'/fixture'))


def test_native_permission_error_returns_safe_structured_503(fixture,monkeypatch):
    import pathoreason.api as api
    s,_,request,r=fixture;formal_runtime(r);v=study(s);cid=s.store.conversations(v.project_id)[0]['id']
    async def case():
        result=await s.submit(cid,{**request,'skill_id':None,'artifact_ids':[]})
        await settled(s,result['turn']['id'])
    asyncio.run(case())
    async def broken(*args):
        response=httpx.Response(400,text='sensitive upstream body',request=httpx.Request('GET','http://localhost/permission'))
        response.raise_for_status()
    r.call=broken
    monkeypatch.setattr(api,'Service',lambda:s)
    config=api.settings()
    monkeypatch.setattr(api,'settings',lambda:{**config,'data_root':str(s.data)})
    with TestClient(api.app) as client:
        response=client.get('/api/v2/conversations/'+cid+'/permissions')
        assert response.status_code==503
        assert response.json()['detail']=='runtime_permissions_unavailable'
        assert 'sensitive' not in response.text
        assert '审批服务异常' in response.json()['message']


@pytest.mark.parametrize('interrupt',[False,True])
def test_busy_engine_with_broken_permissions_blocks_and_reconciles_without_replay(fixture,monkeypatch,interrupt):
    monkeypatch.setattr('pathoreason.service.PERMISSION_POLL_SECONDS',0)
    async def case():
        s,r,v,cid,tid,_=await start(fixture)
        reads=[]
        async def broken(method,path,directory=None,body=None):
            reads.append((method,path));raise ConnectionError('permission endpoint failed')
        r.call=broken
        for _ in range(80):
            if s.store.turn(tid)['status']=='recovery_required':break
            await asyncio.sleep(.05)
        assert s.store.turn(tid)['status']=='recovery_required'
        assert json.loads(s.store.turn(tid)['document'])['error_code']=='runtime_permissions_unavailable'
        goal=s.goals.view(cid)
        assert goal.state=='blocked' and goal.reason=='runtime_permissions_unavailable'
        assert reads==[('GET','/permission')]*3
        assert len(r.calls)==1 and not r.abort_called
        before=s.formal.record(v.project_id)
        # A completed watcher must not silently redispatch during reconciliation.
        await asyncio.sleep(.01)
        if interrupt:
            await s.interrupt(tid);await settled(s,tid);s.goals.process(tid)
            assert s.store.turn(tid)['status']=='interrupted'
            assert s.goals.view(cid).state=='paused'
        else:
            async def healthy(*args):return []
            r.call=healthy
            s.schedule(tid)
            for _ in range(50):
                if s.store.turn(tid)['status']=='running':break
                await asyncio.sleep(.02)
            s.goals.process(tid)
            assert s.goals.view(cid).state=='active'
            r.hold=False;await settled(s,tid);s.goals.process(tid)
            assert s.store.turn(tid)['status']=='completed'
        assert len(r.calls)==1 and s.goals.view(cid).turns_used==goal.turns_used
        assert s.formal.record(v.project_id)==before
        await s.close()
    asyncio.run(case())


def test_transient_permission_failure_does_not_block(fixture,monkeypatch):
    monkeypatch.setattr('pathoreason.service.PERMISSION_POLL_SECONDS',0)
    async def case():
        s,r,v,cid,tid,_=await start(fixture);reads=[]
        async def transient(*args):
            reads.append(1)
            if len(reads)==1:raise TimeoutError('temporary')
            r.hold=False;return []
        r.call=transient
        await settled(s,tid)
        assert s.store.turn(tid)['status']=='completed'
        assert not r.abort_called and len(r.calls)==1
        await s.close()
    asyncio.run(case())
